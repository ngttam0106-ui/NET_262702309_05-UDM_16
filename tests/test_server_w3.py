import gc
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import server.room as room_mod
import server.server_app as server_app_mod
from common.constants import MsgType, PlayerRole
from common.packet import Packet, SocketChannel
from server.database import MatchRepository
from server.server_app import CaroServer


def _recv_until(ch: SocketChannel, target: MsgType, max_reads: int = 20) -> Packet:
    for _ in range(max_reads):
        pkt = ch.recv_packet()
        if pkt.type == target:
            return pkt
    raise AssertionError(f"Khong nhan duoc goi {target}")


class ServerWeek3Test(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "test_w3.db")
        self.srv = CaroServer(host="127.0.0.1", port=0)
        self.srv.repo = MatchRepository(self.db_path)
        self.thread = threading.Thread(target=self.srv.start, daemon=True)
        self.thread.start()
        deadline = time.time() + 2.0
        while self.srv.port == 0 and time.time() < deadline:
            time.sleep(0.02)
        self.channels: list[SocketChannel] = []

    def tearDown(self) -> None:
        for ch in self.channels:
            ch.close()
        self.srv.stop()
        self.thread.join(timeout=2.0)
        gc.collect()
        self.tmpdir.cleanup()

    def _connect(self) -> SocketChannel:
        ch = SocketChannel(
            socket.create_connection(("127.0.0.1", self.srv.port), timeout=5.0)
        )
        self.channels.append(ch)
        return ch

    def _login(self, name: str) -> SocketChannel:
        ch = self._connect()
        ch.send_packet(Packet(MsgType.LOGIN, {"username": name}))
        _recv_until(ch, MsgType.LOGIN_OK)
        return ch

    def _start_match(self, name_x: str, name_o: str):
        x = self._login(name_x)
        o = self._login(name_o)
        x.send_packet(Packet(MsgType.CHALLENGE_REQ, {"to_user": name_o}))
        _recv_until(o, MsgType.CHALLENGE_REQ)
        o.send_packet(Packet(MsgType.CHALLENGE_RES, {"from_user": name_x, "accepted": True}))
        start_x = _recv_until(x, MsgType.GAME_START)
        _recv_until(o, MsgType.GAME_START)
        return x, o, start_x.data["room_id"]

    def test_history_req_handles_bad_and_large_limit(self) -> None:
        a = self._login("HistA")
        sample = [
            {
                "room_id": "R1",
                "player_x": "A",
                "player_o": "B",
                "winner": "A",
                "win_reason": "5_IN_A_ROW",
            }
        ]
        with patch.object(self.srv.repo, "get_recent_matches", return_value=sample) as mock_fn:
            a.send_packet(Packet(MsgType.HISTORY_REQ, {"limit": "khong_hop_le"}))
            res = _recv_until(a, MsgType.HISTORY_RES)
            self.assertEqual(res.data["matches"], sample)
            mock_fn.assert_called_with(limit=20)

            a.send_packet(Packet(MsgType.HISTORY_REQ, {"limit": 999}))
            _recv_until(a, MsgType.HISTORY_RES)
            mock_fn.assert_called_with(limit=100)

    def test_history_req_db_error_keeps_client_connected(self) -> None:
        a = self._login("HistErr")
        with patch.object(self.srv.repo, "get_recent_matches", side_effect=RuntimeError("DB loi")):
            a.send_packet(Packet(MsgType.HISTORY_REQ, {}))
            err = _recv_until(a, MsgType.ERROR)
            self.assertIn("lich su", err.data["msg"].lower())
        self.assertIn("HistErr", self.srv.players)
        self.assertTrue(self.srv.players["HistErr"].is_connected)

    def test_reconnect_via_reconnect_and_login_packets(self) -> None:
        a, b, room_id = self._start_match("RecA", "RecB")

        a.close()
        time.sleep(0.15)
        a2 = self._connect()
        a2.send_packet(Packet(MsgType.RECONNECT, {"username": "RecA"}))
        ok = _recv_until(a2, MsgType.LOGIN_OK)
        self.assertTrue(ok.data.get("reconnected"))
        sync = _recv_until(a2, MsgType.FULL_STATE_SYNC)
        self.assertEqual(sync.data.get("room_id"), room_id)
        if "role" in sync.data:
            self.assertEqual(sync.data["role"], PlayerRole.PLAYER_X.value)
        if "is_spectator" in sync.data:
            self.assertFalse(sync.data["is_spectator"])

        a2.close()
        time.sleep(0.15)
        a3 = self._connect()
        a3.send_packet(Packet(MsgType.LOGIN, {"username": "RecA"}))
        ok2 = _recv_until(a3, MsgType.LOGIN_OK)
        self.assertTrue(ok2.data.get("reconnected"))
        _recv_until(a3, MsgType.FULL_STATE_SYNC)

    def test_reconnect_unknown_user_returns_error(self) -> None:
        c = self._connect()
        c.send_packet(Packet(MsgType.RECONNECT, {"username": "KhongTonTai"}))
        err = _recv_until(c, MsgType.ERROR)
        self.assertTrue(err.data.get("msg"))
        self.assertNotIn("KhongTonTai", self.srv.players)

    def test_spectate_join_leave_and_abrupt_disconnect(self) -> None:
        a, b, room_id = self._start_match("SpX", "SpO")
        s = self._login("SpView")
        s.send_packet(Packet(MsgType.SPECTATE_JOIN, {"room_id": room_id}))
        sync = _recv_until(s, MsgType.FULL_STATE_SYNC)
        self.assertEqual(sync.data.get("room_id"), room_id)
        self.assertTrue(
            sync.data.get("is_spectator") is True
            or sync.data.get("role") == PlayerRole.SPECTATOR.value
        )

        s.send_packet(Packet(MsgType.SPECTATE_LEAVE, {}))
        time.sleep(0.15)
        self.assertIn(room_id, self.srv.rooms)
        self.assertIsNone(self.srv.players["SpView"].room_id)

        s.send_packet(Packet(MsgType.SPECTATE_JOIN, {"room_id": room_id}))
        _recv_until(s, MsgType.FULL_STATE_SYNC)
        s.close()
        time.sleep(0.15)
        self.assertNotIn("SpView", self.srv.players)
        self.assertIn(room_id, self.srv.rooms)

    def test_spectate_invalid_room_returns_error(self) -> None:
        s = self._login("SpBad")
        s.send_packet(Packet(MsgType.SPECTATE_JOIN, {"room_id": "KHONG_TON_TAI"}))
        err = _recv_until(s, MsgType.ERROR)
        self.assertTrue(err.data.get("msg"))

    def test_forged_challenge_and_malformed_move_blocked(self) -> None:
        a = self._login("ForA")
        b = self._login("ForB")
        b.send_packet(Packet(MsgType.CHALLENGE_RES, {"from_user": "ForA", "accepted": True}))
        err = _recv_until(b, MsgType.ERROR)
        self.assertTrue(err.data.get("msg"))
        self.assertEqual(len(self.srv.rooms), 0)

        a.send_packet(Packet(MsgType.CHALLENGE_REQ, {"to_user": "ForB"}))
        _recv_until(b, MsgType.CHALLENGE_REQ)
        b.send_packet(Packet(MsgType.CHALLENGE_RES, {"from_user": "ForA", "accepted": True}))
        _recv_until(a, MsgType.GAME_START)
        _recv_until(b, MsgType.GAME_START)
        a.send_packet(Packet(MsgType.MOVE, {"row": "abc", "col": 0}))
        move_err = _recv_until(a, MsgType.ERROR)
        self.assertTrue(move_err.data.get("msg"))
        self.assertTrue(self.srv.players["ForA"].is_connected)

    def test_disconnect_timeout_ends_match_and_saves_history(self) -> None:
        with patch.object(server_app_mod, "RECONNECT_TIMEOUT", 1), patch.object(
            room_mod, "RECONNECT_TIMEOUT", 1
        ):
            a, b, room_id = self._start_match("ToA", "ToB")
            a.close()
            over = _recv_until(b, MsgType.GAME_OVER)
            self.assertEqual(over.data["winner"], "ToB")
            self.assertEqual(over.data["reason"], "DISCONNECT_TIMEOUT")
            deadline = time.monotonic() + 2.0
            matches = []
            while time.monotonic() < deadline:
                matches = self.srv.repo.get_recent_matches(limit=5)
                if matches:
                    break
                time.sleep(0.05)
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["room_id"], room_id)
            self.assertEqual(matches[0]["win_reason"], "DISCONNECT_TIMEOUT")

    def test_leave_room_fallback_single_game_over(self) -> None:
        a, b, room_id = self._start_match("LvA", "LvB")
        t1 = threading.Thread(target=lambda: a.send_packet(Packet(MsgType.LEAVE_ROOM, {})))
        t2 = threading.Thread(target=lambda: b.send_packet(Packet(MsgType.LEAVE_ROOM, {})))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        over = _recv_until(a, MsgType.GAME_OVER)
        self.assertEqual(over.data["reason"], "SURRENDER")
        time.sleep(0.2)
        self.assertNotIn(room_id, self.srv.rooms)
        self.assertEqual(len(self.srv.repo.get_recent_matches(limit=5)), 1)


if __name__ == "__main__":
    unittest.main()