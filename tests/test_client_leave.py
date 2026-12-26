import gc
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from client.game_scene import GameScene
from client.lobby_scene import LobbyScene
from common.constants import MsgType
from common.packet import Packet
from server.server_app import CaroServer
from tests.test_server_w2 import FakeClient


class FakeApp:
    def __init__(self, username="Nha"):
        self.screen = pygame.display.get_surface()
        self.network = SimpleNamespace(send=Mock())
        self.current_scene = SimpleNamespace(
            username=username, players=[], active_rooms=[]
        )

    def change_scene(self, scene):
        self.current_scene = scene


class ClientLeaveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((900, 650))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_player_surrenders_once_and_returns_to_lobby(self):
        app = FakeApp()
        scene = GameScene(app, {"room_id": "R1", "player_x": "Nha", "player_o": "Ban"})
        app.change_scene(scene)
        scene.draw(app.screen)
        click = pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": scene._leave_button().center}
        )

        scene.handle_event(click)
        scene.handle_event(click)
        self.assertEqual(app.network.send.call_count, 1)
        self.assertEqual(app.network.send.call_args.args[0].type, MsgType.LEAVE_ROOM)
        self.assertIs(app.current_scene, scene)

        scene.handle_packet(Packet(MsgType.GAME_OVER, {"winner": "Ban", "reason": "SURRENDER"}))
        self.assertIsInstance(app.current_scene, LobbyScene)
        self.assertEqual(app.current_scene.username, "Nha")
        self.assertTrue(app.current_scene.is_logged_in)

    def test_spectator_joins_and_leaves_without_surrender(self):
        app = FakeApp("Khach")
        lobby = LobbyScene(app)
        lobby.username = "Khach"
        lobby.is_logged_in = True
        app.change_scene(lobby)
        lobby.handle_packet(Packet(MsgType.ROOM_LIST, {
            "rooms": [{"room_id": "R1", "player_x": "Nha", "player_o": "Ban"}]
        }))
        lobby.active_tab = "ROOMS"
        lobby.draw(app.screen)
        watch = lobby.spectate_buttons[0][0]
        lobby.handle_event(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": watch.center}
        ))
        self.assertEqual(app.network.send.call_args.args[0].type, MsgType.SPECTATE_JOIN)

        board = [["" for _ in range(30)] for _ in range(30)]
        board[0][0] = "X"
        lobby.handle_packet(Packet(MsgType.FULL_STATE_SYNC, {
            "room_id": "R1", "board": board, "current_turn": "O", "is_spectator": True
        }))
        scene = app.current_scene
        self.assertIsInstance(scene, GameScene)
        self.assertTrue(scene.is_spectator)
        self.assertEqual(scene.grid[0][0], "X")
        scene.draw(app.screen)

        scene.handle_event(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": scene._leave_button().center}
        ))
        self.assertEqual(app.network.send.call_args.args[0].type, MsgType.SPECTATE_LEAVE)
        self.assertIsInstance(app.current_scene, LobbyScene)
        self.assertEqual(app.current_scene.username, "Khach")
        self.assertTrue(app.current_scene.is_logged_in)


class SpectatorLeaveServerTest(unittest.TestCase):
    def test_spectator_leaves_and_players_keep_playing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            server = CaroServer(
                host="127.0.0.1", port=0,
                db_path=str(Path(tmpdir) / "matches.db"),
            )
            thread = threading.Thread(target=server.start, daemon=True)
            thread.start()
            deadline = time.monotonic() + 2
            while not server.running and time.monotonic() < deadline:
                time.sleep(0.01)

            clients = []
            try:
                a = FakeClient("127.0.0.1", server.port, "Nha")
                b = FakeClient("127.0.0.1", server.port, "Ban")
                clients.extend((a, b))
                a.login()
                b.login()
                a.send(MsgType.CHALLENGE_REQ, {"to_user": "Ban"})
                b.recv_until(MsgType.CHALLENGE_REQ)
                b.send(MsgType.CHALLENGE_RES, {"from_user": "Nha", "accepted": True})
                room_id = a.recv_until(MsgType.GAME_START).data["room_id"]
                b.recv_until(MsgType.GAME_START)

                viewer = FakeClient("127.0.0.1", server.port, "Khach")
                clients.append(viewer)
                viewer.login()
                viewer.send(MsgType.SPECTATE_JOIN, {"room_id": room_id})
                sync = viewer.recv_until(MsgType.FULL_STATE_SYNC)
                self.assertEqual(sync.data["room_id"], room_id)

                viewer.send(MsgType.SPECTATE_LEAVE)
                viewer.send(MsgType.MOVE, {"row": 0, "col": 0})
                error = viewer.recv_until(MsgType.ERROR)
                self.assertIn("khong o trong phong", error.data["msg"])

                a.send(MsgType.MOVE, {"row": 0, "col": 0})
                self.assertEqual(a.recv_until(MsgType.BOARD_UPDATE).data["symbol"], "X")
                self.assertEqual(b.recv_until(MsgType.BOARD_UPDATE).data["symbol"], "X")
                self.assertTrue(server.rooms[room_id].is_active)
                self.assertEqual(server.rooms[room_id].spectators, [])
            finally:
                for client in clients:
                    client.close()
                server.stop()
                thread.join(timeout=2)
                gc.collect()


if __name__ == "__main__":
    unittest.main()
