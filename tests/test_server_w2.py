import gc
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from common.constants import MsgType, PlayerRole
from common.packet import Packet, SocketChannel
from server.server_app import CaroServer
import server.server_app as server_app_mod


class FakeClient:
    def __init__(self, host: str, port: int, name: str):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3.0)
        sock.connect((host, port))
        self.channel = SocketChannel(sock)
        self.name = name

    def send(self, msg_type: MsgType, data: dict | None = None) -> None:
        self.channel.send_packet(Packet(msg_type, data or {}))

    def recv_until(self, target_type: MsgType, timeout: float = 3.0) -> Packet:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self.channel.sock.settimeout(remaining)
            try:
                pkt = self.channel.recv_packet()
            except TimeoutError as exc:
                raise TimeoutError(f"[{self.name}] Khong nhan duoc {target_type.value}") from exc
            if pkt.type == target_type:
                return pkt
        raise TimeoutError(f"[{self.name}] Khong nhan duoc {target_type.value}")

    def login(self) -> Packet:
        self.send(MsgType.LOGIN, {"username": self.name})
        return self.recv_until(MsgType.LOGIN_OK)

    def close(self) -> None:
        self.channel.close()


class ServerWeek2Test(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_caro.db")
        self.server = CaroServer(host="127.0.0.1", port=0, db_path=self.db_path)
        self.thread = threading.Thread(target=self.server.start, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 2.0
        while not self.server.running and time.monotonic() < deadline:
            time.sleep(0.01)
        self.clients: list[FakeClient] = []
        self.assertTrue(self.server.running, "Server khong khoi dong duoc")
        self.port = self.server.port

    def tearDown(self):
        with self.server.lock:
            active_rooms = list(self.server.rooms.values())
        for r in active_rooms:
            r.is_active = False
        for c in self.clients:
            c.close()
        self.server.stop()
        self.thread.join(timeout=2.0)
        gc.collect()
        self._tmpdir.cleanup()

    def make_client(self, name: str) -> FakeClient:
        c = FakeClient("127.0.0.1", self.port, name)
        self.clients.append(c)
        return c

    def test_login_and_duplicate_rejected(self):
        a1 = self.make_client("An")
        self.assertEqual(a1.login().data["username"], "An")

        a2 = self.make_client("An")
        a2.send(MsgType.LOGIN, {"username": "An"})
        err = a2.recv_until(MsgType.ERROR)
        self.assertIn("da co nguoi su dung", err.data["msg"])

        bad = self.make_client("")
        bad.send(MsgType.LOGIN, {"username": " "})
        self.assertEqual(bad.recv_until(MsgType.ERROR).type, MsgType.ERROR)

    def test_forged_challenge_res_blocked(self):
        a, b = self.make_client("A"), self.make_client("B")
        a.login()
        b.login()
        b.send(MsgType.CHALLENGE_RES, {"from_user": "A", "accepted": True})
        err = b.recv_until(MsgType.ERROR)
        self.assertIn("khong co loi moi", err.data["msg"].lower())
        self.assertEqual(len(self.server.rooms), 0)

    def test_challenge_declined(self):
        a, b = self.make_client("A"), self.make_client("B")
        a.login()
        b.login()
        a.send(MsgType.CHALLENGE_REQ, {"to_user": "B"})
        req = b.recv_until(MsgType.CHALLENGE_REQ)
        self.assertEqual(req.data["from_user"], "A")

        b.send(MsgType.CHALLENGE_RES, {"from_user": "A", "accepted": False})
        res = a.recv_until(MsgType.CHALLENGE_RES)
        self.assertFalse(res.data["accepted"])
        self.assertEqual(len(self.server.rooms), 0)

    def test_two_parallel_rooms_malformed_move_and_leave(self):
        a, b = self.make_client("A"), self.make_client("B")
        c, d = self.make_client("C"), self.make_client("D")
        e = self.make_client("E")
        for x in (a, b, c, d, e):
            x.login()

        # Tao phong 1: A vs B
        a.send(MsgType.CHALLENGE_REQ, {"to_user": "B"})
        b.recv_until(MsgType.CHALLENGE_REQ)
        b.send(MsgType.CHALLENGE_RES, {"from_user": "A", "accepted": True})
        gs1_a = a.recv_until(MsgType.GAME_START)
        gs1_b = b.recv_until(MsgType.GAME_START)
        room1_id = gs1_a.data["room_id"]
        self.assertEqual(room1_id, gs1_b.data["room_id"])

        # Tao phong 2: C vs D
        c.send(MsgType.CHALLENGE_REQ, {"to_user": "D"})
        d.recv_until(MsgType.CHALLENGE_REQ)
        d.send(MsgType.CHALLENGE_RES, {"from_user": "C", "accepted": True})
        gs2_c = c.recv_until(MsgType.GAME_START)
        gs2_d = d.recv_until(MsgType.GAME_START)
        room2_id = gs2_c.data["room_id"]
        self.assertNotEqual(room1_id, room2_id)
        self.assertEqual(len(self.server.rooms), 2)

        # E khong duoc thach dau nguoi dang ban
        e.send(MsgType.CHALLENGE_REQ, {"to_user": "A"})
        self.assertEqual(e.recv_until(MsgType.ERROR).type, MsgType.ERROR)

        # MOVE sai dinh dang khong lam rot ket noi cua A
        for bad_data in [{"row": "abc", "col": 1}, {"row": True, "col": 0}, {"row": 1.5, "col": 0}]:
            a.send(MsgType.MOVE, bad_data)
            self.assertEqual(a.recv_until(MsgType.ERROR).type, MsgType.ERROR)

        # Gia lap A la khan gia: bi chan MOVE ngay tai router
        with self.server.lock:
            saved_role = self.server.players["A"].role
            self.server.players["A"].role = PlayerRole.SPECTATOR
        a.send(MsgType.MOVE, {"row": 0, "col": 0})
        err_spec = a.recv_until(MsgType.ERROR)
        self.assertIn("Khan gia", err_spec.data["msg"])
        with self.server.lock:
            self.server.players["A"].role = saved_role

        # A roi phong 1 -> B thang SURRENDER, phong 2 van hoat dong binh thuong
        a.send(MsgType.LEAVE_ROOM)
        over_a = a.recv_until(MsgType.GAME_OVER)
        over_b = b.recv_until(MsgType.GAME_OVER)
        self.assertEqual(over_a.data, {"winner": "B", "reason": "SURRENDER"})
        self.assertEqual(over_b.data, {"winner": "B", "reason": "SURRENDER"})

        time.sleep(0.05)
        self.assertNotIn(room1_id, self.server.rooms)
        self.assertIn(room2_id, self.server.rooms)
        matches = self.server.repo.get_recent_matches()
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["room_id"], room1_id)
        self.assertEqual(matches[0]["winner"], "B")
        self.assertEqual(matches[0]["win_reason"], "SURRENDER")

    def test_finish_callback_idempotent(self):
        a, b = self.make_client("A"), self.make_client("B")
        a.login()
        b.login()
        a.send(MsgType.CHALLENGE_REQ, {"to_user": "B"})
        b.recv_until(MsgType.CHALLENGE_REQ)
        b.send(MsgType.CHALLENGE_RES, {"from_user": "A", "accepted": True})
        room_id = a.recv_until(MsgType.GAME_START).data["room_id"]
        room = self.server.rooms[room_id]

        # Gia lap 2 luong goi _on_room_finished cung luc (win + timeout)
        t1 = threading.Thread(target=self.server._on_room_finished, args=(room, "A", "5_IN_A_ROW"))
        t2 = threading.Thread(target=self.server._on_room_finished, args=(room, "B", "TIMEOUT"))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        matches = self.server.repo.get_recent_matches()
        self.assertEqual(len(matches), 1)
        self.assertIsNone(self.server.players["A"].room_id)
        self.assertIsNone(self.server.players["B"].room_id)

    def test_reconnect_stale_socket_ignored(self):
        a, b = self.make_client("A"), self.make_client("B")
        a.login()
        b.login()
        a.send(MsgType.CHALLENGE_REQ, {"to_user": "B"})
        b.recv_until(MsgType.CHALLENGE_REQ)
        b.send(MsgType.CHALLENGE_RES, {"from_user": "A", "accepted": True})
        a.recv_until(MsgType.GAME_START)

        player_a = self.server.players["A"]
        old_channel = player_a.channel
        try:
            # Gia lap A da reconnect voi channel moi
            player_a.channel = object()
            player_a.is_connected = True
            self.server._handle_disconnect(player_a, old_channel)
            self.assertTrue(player_a.is_connected)
        finally:
            # Tra lai channel that de tearDown dong sach
            player_a.channel = old_channel

    def test_two_rooms_real_moves_with_room_mock(self):
        # Test end-to-end MOVE -> BOARD_UPDATE -> GAME_OVER doc lap giua 2 phong
        orig_cls = server_app_mod.GameRoom

        class WorkingMockRoom(orig_cls):
            def handle_move(self, player, row, col):
                win_payload = None
                update_payload = None
                with self.lock:
                    if not self.is_active or player.role != self.current_turn:
                        return
                    if not self.board.place_stone(row, col, player.role.value):
                        return
                    if self.board.check_win(row, col, player.role.value):
                        self.is_active = False
                        win_payload = {"winner": player.username, "reason": "5_IN_A_ROW"}
                    else:
                        self.current_turn = (
                            PlayerRole.PLAYER_O
                            if self.current_turn == PlayerRole.PLAYER_X
                            else PlayerRole.PLAYER_X
                        )
                        update_payload = {
                            "room_id": self.room_id,
                            "current_turn": self.current_turn.value,
                            "last_move": [row, col, player.role.value],
                        }

                # Nha room.lock truoc khi broadcast va goi callback de tranh deadlock
                if win_payload is not None:
                    self.broadcast(Packet(MsgType.GAME_OVER, win_payload))
                    self.on_finish_callback(self, player.username, "5_IN_A_ROW")
                elif update_payload is not None:
                    self.broadcast(Packet(MsgType.BOARD_UPDATE, update_payload))

        server_app_mod.GameRoom = WorkingMockRoom
        try:
            a, b = self.make_client("P1"), self.make_client("P2")
            c, d = self.make_client("P3"), self.make_client("P4")
            for x in (a, b, c, d):
                x.login()

            a.send(MsgType.CHALLENGE_REQ, {"to_user": "P2"})
            b.recv_until(MsgType.CHALLENGE_REQ)
            b.send(MsgType.CHALLENGE_RES, {"from_user": "P1", "accepted": True})
            r1 = a.recv_until(MsgType.GAME_START).data["room_id"]
            b.recv_until(MsgType.GAME_START)

            c.send(MsgType.CHALLENGE_REQ, {"to_user": "P4"})
            d.recv_until(MsgType.CHALLENGE_REQ)
            d.send(MsgType.CHALLENGE_RES, {"from_user": "P3", "accepted": True})
            r2 = c.recv_until(MsgType.GAME_START).data["room_id"]
            d.recv_until(MsgType.GAME_START)

            # Danh xen ke o ca 2 phong va doc het BOARD_UPDATE o ca 2 dau
            for i in range(4):
                a.send(MsgType.MOVE, {"row": 5, "col": i})
                self.assertEqual(a.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r1)
                self.assertEqual(b.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r1)

                c.send(MsgType.MOVE, {"row": 10, "col": i})
                self.assertEqual(c.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r2)
                self.assertEqual(d.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r2)

                b.send(MsgType.MOVE, {"row": 6, "col": i})
                self.assertEqual(a.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r1)
                self.assertEqual(b.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r1)

                d.send(MsgType.MOVE, {"row": 11, "col": i})
                self.assertEqual(c.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r2)
                self.assertEqual(d.recv_until(MsgType.BOARD_UPDATE).data["room_id"], r2)

            a.send(MsgType.MOVE, {"row": 5, "col": 4})
            over_a = a.recv_until(MsgType.GAME_OVER)
            over_b = b.recv_until(MsgType.GAME_OVER)
            self.assertEqual(over_a.data, {"winner": "P1", "reason": "5_IN_A_ROW"})
            self.assertEqual(over_b.data, {"winner": "P1", "reason": "5_IN_A_ROW"})

            time.sleep(0.05)
            self.assertNotIn(r1, self.server.rooms)
            self.assertIn(r2, self.server.rooms)
            matches = self.server.repo.get_recent_matches()
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["winner"], "P1")
            self.assertEqual(matches[0]["win_reason"], "5_IN_A_ROW")
        finally:
            server_app_mod.GameRoom = orig_cls


if __name__ == "__main__":
    unittest.main()