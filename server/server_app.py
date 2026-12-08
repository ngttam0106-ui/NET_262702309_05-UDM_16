import socket
import threading
from common.constants import MsgType
from common.packet import Packet, SocketChannel
from server.database import MatchRepository
from server.player import Player
from server.room import GameRoom


class CaroServer:
    def __init__(self, host: str = "0.0.0.0", port: int = 5555):
        self.host = host
        self.port = port
        self.players: dict[str, Player] = {}
        self.rooms: dict[str, GameRoom] = {}
        self.repo = MatchRepository()
        self.lock = threading.Lock()

    def start(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(50)
        print(f"[SERVER] Dang lang nghe tai {self.host}:{self.port}")
        while True:
            conn, addr = srv.accept()
            channel = SocketChannel(conn)
            t = threading.Thread(target=self._client_worker, args=(channel, addr), daemon=True)
            t.start()

    def _client_worker(self, channel: SocketChannel, addr) -> None:
        player: Player | None = None
        try:
            while True:
                packet = channel.recv_packet()
                if packet.type == MsgType.LOGIN:
                    player = self._handle_login(channel, packet.data)
                elif player is not None:
                    self._route_packet(player, packet)
        except (ConnectionError, OSError):
            pass
        finally:
            if player:
                self._handle_disconnect(player)
            channel.close()

    def _handle_login(self, channel: SocketChannel, data: dict) -> Player | None:
        username = data.get("username", "").strip()
        if not username:
            return None
        with self.lock:
            if username in self.players:
                channel.send_packet(Packet(MsgType.ERROR, {"msg": "Ten da ton tai"}))
                return None
            player = Player(username, channel)
            self.players[username] = player
        player.send(Packet(MsgType.LOGIN_OK, {"username": username}))
        return player

    def _route_packet(self, player: Player, packet: Packet) -> None:
        pass

    def _handle_disconnect(self, player: Player) -> None:
        with self.lock:
            self.players.pop(player.username, None)