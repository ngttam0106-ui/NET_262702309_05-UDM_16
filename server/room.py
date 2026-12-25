import threading
import time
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
        self.disconnect: Player | None = None
        self.reconnect_left: int = 0

    def broadcast(self, packet: Packet) -> None:
        self.player_x.send(packet)
        self.player_o.send(packet)
        for spec in list(self.spectators):
            spec.send(packet)

    def start(self) -> None:
        self.broadcast(Packet(MsgType.GAME_START, {
            "room_id": self.room_id,
            "player_x": self.player_x.username,
            "player_o": self.player_o.username,
            "current_turn": self.current_turn,
            "time_left": self.remaining_time,
            "board": self.board.grid,
        }))
        threading.Thread(target= self._timer_loop, daemon=True).start()

    def _timer_loop(self) -> None:
        while True:
            time.sleep(1)
            winner = None 
            reason = None
            with self.lock:
                if not self.is_active:
                    return
                if self.disconnect is not None:
                    self.reconnect_left -= 1
                    if self.reconnect_left == 0:
                        if self.disconnect is self.player_x:
                            winner = self.player_o.username
                        else:
                            winner = self.player_x.username
                        reason = "DISCONNECT_TIMEOUT"
                else:
                    self.remaining_time -= 1
                    self.broadcast(Packet(MsgType.TURN_TIMER,{
                        "time_left": self.remaining_time, "current_turn": self.current_turn.value,
                    }))
                    if self.remaining_time == 0:
                        if self.current_turn == PlayerRole.PLAYER_X:
                            winner = self.player_o.username
                        else:
                            winner = self.player_x.username
                        reason = "TIMEOUT"
                if reason is not None: 
                    self.is_active = False    
            if reason is not None:
                self.broadcast(Packet(MsgType.GAME_OVER,{
                    "winner": winner, "reason": reason,
                }))
                self.on_finish_callback(self,winner,reason)
                return

    def handle_move(self, player: Player, row: int, col: int) -> None:
        winner = None
        reason = None
        with self.lock:
            if not self.is_active: 
                return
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
        with self.lock:  # Khóa phòng để tránh thay đổi bàn cờ cùng lúc
            # Chỉ cho vào xem khi trận còn diễn ra và người này chưa ở phòng khác
            if not self.is_active or spectator.room_id is not None:
                spectator.send(Packet(MsgType.ERROR, {"msg": "Khong the vao xem tran."}))
                return

            # Ghi nhận người này là khán giả của phòng
            self.spectators.append(spectator)
            spectator.room_id = self.room_id
            spectator.role = PlayerRole.SPECTATOR

            # Gửi bàn cờ hiện tại để người vào giữa trận nhìn thấy các nước đã đánh
            spectator.send(Packet(MsgType.FULL_STATE_SYNC, {
                "room_id": self.room_id,
                "player_x": self.player_x.username,
                "player_o": self.player_o.username,
                "board": [row[:] for row in self.board.grid],
                "current_turn": self.current_turn.value,
                "time_left": self.remaining_time,
                "is_spectator": True,
            }))


    def remove_spectator(self, spectator: Player) -> None:
        with self.lock:
            if spectator in self.spectators:
                self.spectators.remove(spectator)  # Xóa khỏi danh sách người xem
                spectator.room_id = None           # Không còn thuộc phòng này
                spectator.role = PlayerRole.NONE    # Trở lại trạng thái ở sảnh

    def handle_disconnect(self, player: Player) -> None:
        with self.lock:
            if not self.is_active or self.disconnect is not None:
                return
            self.disconnect = player
            self.reconnect_left = RECONNECT_TIMEOUT
            self.broadcast(Packet(MsgType.OPPONENT_DISCONNECTED,{
                "username": player.username, "time_left": self.reconnect_left,
            }))

    def handle_reconnect(self, player: Player) -> None:
        with self.lock:
            if not self.is_active:
                return
            if self.disconnect is player:
                self.disconnect = None
            player.send(Packet(MsgType.FULL_STATE_SYNC,{
                "room_id": self.room_id,
                "player_x": self.player_x.username,
                "player_o": self.player_o.username,
                "board": [row[:] for row in self.board.grid],
                "current_turn": self.current_turn.value,
                "time_left": self.remaining_time,
                "is_spectator": False,
            }))
            self.broadcast(Packet(MsgType.OPPONENT_RECONNECTED,{
                "username": player.username,
            }))
            other = self.player_o if player is self.player_x else self.player_x 
            if not other.is_connected and self.disconnect is None:
                self.disconnect = other
                self.reconnect_left = RECONNECT_TIMEOUT
                self.broadcast(Packet(MsgType.OPPONENT_DISCONNECTED,{
                    "username": other.username, "time_left": self.reconnect_left,
                }))

