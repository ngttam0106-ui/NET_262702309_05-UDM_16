import threading
from common.constants import MsgType, PlayerRole, TURN_TIME_LIMIT, RECONNECT_TIMEOUT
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

    def broadcast(self, packet: Packet) -> None:
        self.player_x.send(packet)
        self.player_o.send(packet)
        for spec in list(self.spectators):
            spec.send(packet)

    def handle_move(self, player: Player, row: int, col: int) -> None:
        winner = None
        reason = None
        with self.lock:
            if not self.is_active: return
            if player is self.player_x:
                symbol = "X"
            elif player is self.player_o:
                symbol = "O"
            else:
                player.send(Packet(MsgType.ERROR, {"msg": "Khán giả không được đánh cờ"}))
                return
            if symbol != self.current_turn.value:
                player.send(Packet(MsgType.ERROR, {"msg": "Chưa tới lượt của bạn"}))
                return
            if not self.board.place_stone(row, col, symbol):
                player.send(Packet(MsgType.ERROR, {"msg": "Nước đi không hợp lệ"}))
                return
            next_turn = "O" if symbol == "X" else "X"
            self.broadcast(Packet(MsgType.BOARD_UPDATE, {
                "row" : row, "col" : col, "symbol" : symbol, "next_turn" : next_turn,
            }))
            if self.board.check_win(row, col, symbol):
                winner = player.username
                reason = "WIN"
            elif self.board.is_full():
                reason = "DRAW"
            else:
                self.current_turn = PlayerRole(next_turn)
                self.remaining_time = TURN_TIME_LIMIT
            if reason is not None:
                self.is_active = False
        if reason is not None:
            self.broadcast(Packet(MsgType.GAME_OVER, {
                "winner" : winner, "reason" : reason
            }))
            self.on_finish_callback(self, winner, reason)
    def add_spectator(self, spectator: Player) -> None:
        with self.lock:
        
            pass

    def remove_spectator(self, spectator: Player) -> None:
        with self.lock:
            if spectator in self.spectators:
                self.spectators.remove(spectator)

    def handle_disconnect(self, player: Player) -> None:
        
        pass