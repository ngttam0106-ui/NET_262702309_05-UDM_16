import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from common.constants import MsgType, PlayerRole, RECONNECT_TIMEOUT
from common.packet import Packet
from server import server_app as server_app_mod
from server.player import Player
from server.server_app import CaroServer


def _make_fake_room(
    room_id: str,
    player_x: Player,
    player_o: Player,
    spectators: list[Player] | None = None,
    is_active: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        room_id=room_id,
        player_x=player_x,
        player_o=player_o,
        spectators=list(spectators or []),
        lock=threading.Lock(),
        is_active=is_active,
        on_finish_callback=None,
        start=MagicMock(),
    )


def _sent_packets(player: Player) -> list[Packet]:
    return [call.args[0] for call in player.channel.send_packet.call_args_list]


class PlayerWeek3Test(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        db_path = str(Path(self.tmpdir.name) / "player_w3.db")
        self.srv = CaroServer(host="127.0.0.1", port=0, db_path=db_path)

    def _add_player(
        self,
        username: str,
        room_id: str | None = None,
        role: PlayerRole = PlayerRole.NONE,
        is_connected: bool = True,
    ) -> Player:
        p = Player(username, MagicMock())
        p.room_id = room_id
        p.role = role
        p.is_connected = is_connected
        self.srv.players[username] = p
        return p

    def test_player_status_and_to_dict_all_roles(self) -> None:
        p = Player("Nhi", MagicMock())
        self.assertEqual(p.status, "Rảnh")
        self.assertEqual(p.to_dict(), {"username": "Nhi", "status": "Rảnh"})

        p.room_id = "ROOM_1"
        p.role = PlayerRole.PLAYER_X
        self.assertEqual(p.status, "Đang đấu")
        self.assertEqual(p.to_dict(), {"username": "Nhi", "status": "Đang đấu"})

        p.role = PlayerRole.PLAYER_O
        self.assertEqual(p.status, "Đang đấu")

        p.role = PlayerRole.SPECTATOR
        self.assertEqual(p.status, "Đang xem")
        self.assertEqual(p.to_dict(), {"username": "Nhi", "status": "Đang xem"})

        p.room_id = None
        p.role = PlayerRole.NONE
        self.assertEqual(p.status, "Rảnh")

    def test_player_send_marks_disconnected_on_oserror(self) -> None:
        p = Player("Nhi", MagicMock())
        pkt = Packet(MsgType.ERROR, {"msg": "ok"})
        self.assertTrue(p.send(pkt))
        self.assertTrue(p.is_connected)

        p.channel.send_packet.side_effect = OSError("broken pipe")
        self.assertFalse(p.send(pkt))
        self.assertFalse(p.is_connected)
        self.assertEqual(p.channel.send_packet.call_count, 2)

        # Da ngat ket noi thi khong goi lai send_packet
        self.assertFalse(p.send(pkt))
        self.assertEqual(p.channel.send_packet.call_count, 2)

    def test_disconnected_player_keeps_playing_status_for_reconnect(self) -> None:
        p = self._add_player("Nhi", room_id="ROOM_9", role=PlayerRole.PLAYER_X)
        p.is_connected = False
        self.assertEqual(p.room_id, "ROOM_9")
        self.assertEqual(p.role, PlayerRole.PLAYER_X)
        self.assertEqual(p.status, "Đang đấu")
        self.assertIsInstance(RECONNECT_TIMEOUT, int)
        self.assertGreater(RECONNECT_TIMEOUT, 0)
        self.assertEqual(server_app_mod.RECONNECT_TIMEOUT, RECONNECT_TIMEOUT)

    def test_broadcast_online_list_syncs_status_and_skips_offline(self) -> None:
        idle = self._add_player("Idle")
        playing = self._add_player("Playing", room_id="ROOM_1", role=PlayerRole.PLAYER_X)
        spec = self._add_player("Spec", room_id="ROOM_1", role=PlayerRole.SPECTATOR)
        offline = self._add_player("Offline", room_id="ROOM_1", role=PlayerRole.PLAYER_O, is_connected=False)

        self.srv.broadcast_online_list()

        expected = [
            {"username": "Idle", "status": "Rảnh"},
            {"username": "Playing", "status": "Đang đấu"},
            {"username": "Spec", "status": "Đang xem"},
        ]
        for p in (idle, playing, spec):
            pkts = _sent_packets(p)
            self.assertEqual(len(pkts), 1)
            self.assertEqual(pkts[0].type, MsgType.ONLINE_LIST)
            self.assertEqual(pkts[0].data["users"], expected)
        self.assertEqual(_sent_packets(offline), [])

    def test_broadcast_room_list_updates_spectators_and_skips_inactive(self) -> None:
        px = self._add_player("An", room_id="ROOM_1", role=PlayerRole.PLAYER_X)
        po = self._add_player("Binh", room_id="ROOM_1", role=PlayerRole.PLAYER_O)
        spec1 = self._add_player("Khach1", room_id="ROOM_1", role=PlayerRole.SPECTATOR)
        idle = self._add_player("Idle")
        offline = self._add_player("Offline", is_connected=False)

        active = _make_fake_room("ROOM_1", px, po, spectators=[spec1], is_active=True)
        done = _make_fake_room("ROOM_2", px, po, spectators=[], is_active=False)
        self.srv.rooms["ROOM_1"] = active
        self.srv.rooms["ROOM_2"] = done

        self.srv.broadcast_room_list()
        pkts = _sent_packets(idle)
        self.assertEqual(pkts[-1].type, MsgType.ROOM_LIST)
        self.assertEqual(
            pkts[-1].data["rooms"],
            [{"room_id": "ROOM_1", "player_x": "An", "player_o": "Binh", "spectators": 1}],
        )
        self.assertEqual(_sent_packets(offline), [])

        active.spectators.append(self._add_player("Khach2", room_id="ROOM_1", role=PlayerRole.SPECTATOR))
        self.srv.broadcast_room_list()
        self.assertEqual(_sent_packets(idle)[-1].data["rooms"][0]["spectators"], 2)

        active.is_active = False
        self.srv.broadcast_room_list()
        self.assertEqual(_sent_packets(idle)[-1].data["rooms"], [])

    def test_challenge_req_blocks_busy_offline_self_and_duplicate(self) -> None:
        sender = self._add_player("Sender")
        target = self._add_player("Target")
        playing = self._add_player("Playing", room_id="ROOM_1", role=PlayerRole.PLAYER_X)
        self._add_player("Spec", room_id="ROOM_1", role=PlayerRole.SPECTATOR)
        self._add_player("Offline", room_id="ROOM_1", role=PlayerRole.PLAYER_O, is_connected=False)

        for busy in ("Playing", "Spec", "Offline"):
            self.srv._handle_challenge_req(sender, {"to_user": busy})
            self.assertEqual(_sent_packets(sender)[-1].type, MsgType.ERROR)
        self.assertEqual(self.srv.pending_challenges, set())

        # Nguoi dang trong phong khong duoc gui thach dau
        self.srv._handle_challenge_req(playing, {"to_user": "Target"})
        self.assertEqual(_sent_packets(playing)[-1].type, MsgType.ERROR)
        self.assertEqual(self.srv.pending_challenges, set())

        # Khong tu thach dau chinh minh
        self.srv._handle_challenge_req(sender, {"to_user": "Sender"})
        self.assertEqual(self.srv.pending_challenges, set())

        # Hop le lan dau
        self.srv._handle_challenge_req(sender, {"to_user": "Target"})
        self.assertIn(("Sender", "Target"), self.srv.pending_challenges)
        self.assertEqual(len(_sent_packets(target)), 1)
        self.assertEqual(_sent_packets(target)[0].type, MsgType.CHALLENGE_REQ)

        # Trung loi moi lan hai bi chan, khong ban trung goi cho Target
        self.srv._handle_challenge_req(sender, {"to_user": "Target"})
        self.assertEqual(_sent_packets(sender)[-1].type, MsgType.ERROR)
        self.assertEqual(len(_sent_packets(target)), 1)

    def test_challenge_res_accept_clears_pending_and_broadcasts_lists(self) -> None:
        a = self._add_player("A")
        b = self._add_player("B")
        c = self._add_player("C")
        self.srv.pending_challenges = {("A", "B"), ("C", "A"), ("C", "B")}

        with patch.object(server_app_mod, "GameRoom", side_effect=_make_fake_room):
            self.srv._handle_challenge_res(b, {"from_user": "A", "accepted": True})

        self.assertIsNotNone(a.room_id)
        self.assertEqual(a.room_id, b.room_id)
        self.assertEqual(a.role, PlayerRole.PLAYER_X)
        self.assertEqual(b.role, PlayerRole.PLAYER_O)
        self.assertEqual(a.status, "Đang đấu")
        self.assertEqual(b.status, "Đang đấu")
        self.assertEqual(c.status, "Rảnh")
        self.assertEqual(self.srv.pending_challenges, set())
        self.srv.rooms[a.room_id].start.assert_called_once()

        c_types = [pkt.type for pkt in _sent_packets(c)]
        self.assertIn(MsgType.ONLINE_LIST, c_types)
        self.assertIn(MsgType.ROOM_LIST, c_types)

    def test_challenge_res_rejects_when_challenger_entered_room(self) -> None:
        a = self._add_player("A")
        b = self._add_player("B")
        self.srv.pending_challenges.add(("A", "B"))
        a.room_id = "ROOM_X"
        a.role = PlayerRole.SPECTATOR

        self.srv._handle_challenge_res(b, {"from_user": "A", "accepted": True})

        self.assertEqual(_sent_packets(b)[-1].type, MsgType.ERROR)
        self.assertNotIn(("A", "B"), self.srv.pending_challenges)
        self.assertEqual(self.srv.rooms, {})

    def test_clear_challenges_for_removes_only_matching_pairs(self) -> None:
        self.srv.pending_challenges = {("A", "B"), ("B", "C"), ("C", "D")}
        self.srv._clear_challenges_for("B")
        self.assertEqual(self.srv.pending_challenges, {("C", "D")})


if __name__ == "__main__":
    unittest.main()