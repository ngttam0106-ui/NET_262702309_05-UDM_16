import threading
from common.constants import MsgType PlayerRole, TURN_TIME_LIMIT, RECONNECT_TIMEOUT
from common.packet import Packet
from server.board import CaroBoard
from server.player import Player


class GameRoom:
    def __init__(self, room_id: str, player_x: Player, player_o: Player):
        self.room_id = room_id
        self.player_x = player_x
        self.player_o = player_o
        self.spectators: list[Player] = []
        self.board = CaroBoard()
        self.current_turn: PlayerRole = PlayerRole.PLAYER_X
        self.remaining_time: int = TURN_TIME_LIMIT
        self.lock = threading.Lock()
        self.is_active: bool = True

    def start(self) -> None:
        """Gan vai tro X/O cho 2 nguoi choi va gui GAME_START de chuyen sang GameScene."""
        with self.lock:
            self.player_x.room_id = self.room_id
            self.player_x.role = PlayerRole.PLAYER_X
            self.player_o.room_id = self.room_id
            self.player_o.role = PlayerRole.PLAYER_O

            base = {
                "room_id": self.room_id,
                "player_x": self.player_x.username,
                "player_o": self.player_o.username,
                "turn": self.current_turn.value,
                "is_spectator": False,
            }
            pkt_x = Packet(
                MsgType.GAME_START, {**base, "symbol": PlayerRole.PLAYER_X.value}
            )
            pkt_o = Packet(
                MsgType.GAME_START, {**base, "symbol": PlayerRole.PLAYER_O.value}
            )

        self.player_x.send(pkt_x)
        self.player_o.send(pkt_o)

    def broadcast(self, packet: Packet) -> None:
        self.player_x.send(packet)
        self.player_o.send(packet)
        for spec in list(self.spectators):
            spec.send(packet)

    def handle_move(self, player: Player, row: int, col: int) -> None:
        with self.lock:
           
            pass

    def add_spectator(self, spectator: Player) -> None:
        with self.lock:
        
            pass

    def remove_spectator(self, spectator: Player) -> None:
        with self.lock:
            if spectator in self.spectators:
                self.spectators.remove(spectator)

    def handle_disconnect(self, player: Player) -> None:
        
        pass
