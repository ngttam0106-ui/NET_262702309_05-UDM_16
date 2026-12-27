import math
import pygame
from client.lobby_scene import LobbyScene, strip_vn
from client.scene_base import BaseScene
from common.constants import BOARD_SIZE, RECONNECT_TIMEOUT, TURN_TIME_LIMIT, MsgType
from common.packet import Packet

MARGIN = 30      # lề trái / phải / dưới của bàn cờ
TOP = 60         # lề trên, chừa chỗ cho dòng "Phong dau"
PANEL_W = 240    # bề rộng vùng thông tin bên phải

LINE = (120, 110, 90)      # màu đường lưới
HOVER = (255, 230, 150)    # màu ô đang trỏ chuột
X_COLOR = (200, 40, 40)    # màu quân X
O_COLOR = (40, 80, 200)    # màu quân O
TEXT = (20, 20, 20)        # màu chữ
GREEN = (22, 140, 70)      # màu "den luot ban"

# nhãn hiển thị cho các lý do kết thúc (không dấu để tránh lỗi font)
REASON_LABEL = {
    "TIMEOUT": "het gio",
    "SURRENDER": "doi thu dau hang",
    "DISCONNECT_TIMEOUT": "doi thu mat ket noi",
}


class GameScene(BaseScene):
    def __init__(self, app, init_data: dict):
        super().__init__(app)
        self.font = pygame.font.SysFont("arial", 20)
        self.room_id = init_data.get("room_id", "")
        raw_board = init_data.get("board")
        if (
            isinstance(raw_board, list)
            and len(raw_board) == BOARD_SIZE
            and all(isinstance(row, list) and len(row) == BOARD_SIZE for row in raw_board)
        ):
            self.grid = [row[:] for row in raw_board]
        else:
            self.grid = [["" for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]
        self.is_spectator: bool = bool(init_data.get("is_spectator", False))
        self.player_x = str(init_data.get("player_x", ""))  # tên người cầm X
        self.player_o = str(init_data.get("player_o", ""))  # tên người cầm O

        # font nhỏ cho nhãn số hàng/cột
        self.small_font = pygame.font.SysFont("arial", 12)
        # ô đang được trỏ chuột, dạng (row, col) hoặc None
        self.hover = None

        # trạng thái ván đấu (tuần 2)
        # LobbyScene vẫn đang là scene hiện tại lúc GameScene được tạo, đọc tên từ đó
        lobby = getattr(app, "current_scene", None)
        self.my_name: str = getattr(lobby, "username", "")
        self.latest_players = list(getattr(lobby, "players", []))
        self.latest_rooms = list(getattr(lobby, "rooms", getattr(lobby, "active_rooms", [])))
        self.my_mark: str = self._detect_my_mark(init_data)  # "X", "O" hoặc "" (chưa biết)
        init_turn = init_data.get("current_turn", "X")
        if hasattr(init_turn, "value"):
            init_turn = init_turn.value
        self.turn = init_turn if init_turn in ("X", "O") else "X"            # quân đang tới lượt, X đi trước (BR-01)
        self.waiting = False       # đã gửi MOVE, đang chờ server trả lời
        self.pending = None        # (row, col) nước đi mình vừa gửi
        self.game_over = False     # True khi nhận GAME_OVER
        self.result_text = ""      # dòng kết quả hiện giữa bàn cờ
        self.last_symbol = ""      # quân vừa đi gần nhất
        self.notice = ""           # thông báo lỗi ngắn từ server
        self.notice_time = 0.0     # thời gian còn lại của thông báo
        self.leaving = False       # Đã gửi yêu cầu đầu hàng, chờ Server trả kết quả

        # đồng hồ đếm ngược mỗi lượt (tuần 3), lấy từ GAME_START / FULL_STATE_SYNC / TURN_TIMER
        raw_time = init_data.get("time_left")
        self.time_left = raw_time if type(raw_time) is int else None

        # chờ kết nối lại (tuần 3): đối thủ rớt mạng thì server giữ ghế 45s
        self.offline_name = ""     # tên người đang mất kết nối, rỗng = không ai mất
        self.offline_left = 0.0    # số giây còn lại để họ kết nối lại
        self.lost_connection = False  # chính mình mất kết nối tới Server

    # Xác định quân cờ của mình từ gói GAME_START (nếu gói có thông tin)
    def _detect_my_mark(self, init_data: dict) -> str:
        if self.is_spectator:
            return ""
        # Cách 1: gói có ghi sẵn quân cờ của mình
        for key in ("symbol", "mark", "role", "my_symbol", "my_role"):
            value = str(init_data.get(key, "")).upper().replace("PLAYER_", "")
            if value in ("X", "O"):
                return value
        # Cách 2: so tên mình với tên hai đấu thủ trong gói
        if self.my_name:
            for key, mark in (("player_x", "X"), ("x_player", "X"), ("x", "X"),
                              ("player_o", "O"), ("o_player", "O"), ("o", "O")):
                value = init_data.get(key)
                if isinstance(value, dict):
                    value = value.get("username")
                if value == self.my_name:
                    return mark
        return ""  # Cách 3: sẽ tự suy ra từ BOARD_UPDATE đầu tiên

    # Tính cạnh một ô sao cho bàn cờ vừa khít cửa sổ
    def _cell_size(self, size) -> int:
        w, h = size
        by_w = (w - 2 * MARGIN - PANEL_W) // BOARD_SIZE
        by_h = (h - TOP - MARGIN) // BOARD_SIZE
        return max(8, min(by_w, by_h))

    # Đổi toạ độ chuột (x, y) thành (row, col). Ngoài bàn cờ trả None
    def pixel_to_cell(self, pos):
        surface = pygame.display.get_surface()
        if surface is None:
            return None
        cell = self._cell_size(surface.get_size())
        col = (pos[0] - MARGIN) // cell
        row = (pos[1] - TOP) // cell
        if 0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE:
            return row, col
        return None

    # Có nên gửi nước đi này không? Server vẫn là bên kiểm tra cuối cùng
    def _can_move(self, row: int, col: int) -> bool:
        if self.is_spectator or self.game_over or self.waiting:
            return False
        if self.offline_name or self.lost_connection:
            return False  # tạm dừng ván đấu trong lúc chờ kết nối lại
        if self.grid[row][col] != "":
            return False
        # đã biết quân của mình thì chỉ đánh khi tới lượt; chưa biết thì để server quyết định
        if self.my_mark in ("X", "O") and self.turn != self.my_mark:
            return False
        return True

    # Gửi nước đi MOVE(row, col) lên server
    def _send_move(self, row: int, col: int) -> None:
        self.app.network.send(
            Packet(MsgType.MOVE, {"room_id": self.room_id, "row": row, "col": col})
        )
        self.waiting = True          # khóa click cho tới khi server trả lời
        self.pending = (row, col)

    # Hiện thông báo ngắn (lỗi từ server) bên phải bàn cờ trong 3 giây
    def _show_notice(self, msg: str) -> None:
        self.notice = strip_vn(str(msg))
        self.notice_time = 3.0

    def _leave_button(self) -> pygame.Rect:
        cell = self._cell_size(self.app.screen.get_size())
        side_x = MARGIN * 2 + cell * BOARD_SIZE
        return pygame.Rect(side_x, TOP + 190, 200, 42)

    def _back_to_lobby(self) -> None:
        lobby = LobbyScene(self.app)
        lobby.username = self.my_name
        lobby.is_logged_in = True
        lobby.players = self.latest_players
        lobby.active_rooms = self.latest_rooms
        lobby.rooms = self.latest_rooms  # LobbyScene vẽ tab phòng từ thuộc tính rooms
        lobby.message = "Da ve sanh."
        pygame.key.stop_text_input()
        self.app.change_scene(lobby)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._leave_button().collidepoint(event.pos):
                if self.game_over:
                    self._back_to_lobby()
                elif self.is_spectator:
                    self.app.network.send(Packet(MsgType.SPECTATE_LEAVE))
                    self._back_to_lobby()
                elif not self.leaving:
                    self.app.network.send(Packet(MsgType.LEAVE_ROOM))
                    self.leaving = True
                    self._show_notice("Dang roi phong...")
                return

        if self.is_spectator or self.leaving:
            return

        # bắt chuột di chuyển để tô ô đang trỏ
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.pixel_to_cell(event.pos)
        # click chuột trái: nếu hợp lệ thì gửi nước đi
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            cell = self.pixel_to_cell(event.pos)
            if cell and self._can_move(cell[0], cell[1]):
                self._send_move(cell[0], cell[1])

    def handle_packet(self, packet: Packet) -> None:
        t = packet.type
        d = packet.data

        # server báo có nước đi hợp lệ: đặt quân và đổi lượt
        if t == MsgType.BOARD_UPDATE:
            row, col, symbol = d.get("row"), d.get("col"), d.get("symbol")
            if (
                isinstance(row, int) and isinstance(col, int)
                and 0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE
                and symbol in ("X", "O")
            ):
                self.grid[row][col] = symbol
                self.last_symbol = symbol
                # Cách 3: tự suy ra quân của mình nếu chưa biết
                if not self.is_spectator and self.my_mark == "":
                    if self.pending == (row, col):
                        self.my_mark = symbol                         # nước đi của chính mình
                    else:
                        self.my_mark = "O" if symbol == "X" else "X"  # nước đi của đối thủ
            self.turn = d.get("next_turn", self.turn)
            self.waiting = False
            self.pending = None
            self.time_left = TURN_TIME_LIMIT  # sang lượt mới, đồng hồ về lại 30s

        # server phát mỗi giây: cập nhật số giây còn lại của lượt hiện tại
        elif t == MsgType.TURN_TIMER:
            left = d.get("time_left")
            if type(left) is int:
                self.time_left = left
            turn = d.get("current_turn")
            if turn in ("X", "O"):
                self.turn = turn

        # server báo trận kết thúc: lưu kết quả, khóa bàn cờ
        elif t == MsgType.GAME_OVER:
            self.game_over = True
            self.waiting = False
            self.time_left = None
            self.offline_name = ""
            winner_raw = str(d.get("winner") or "")
            winner = strip_vn(winner_raw)
            reason = d.get("reason", "")
            if reason == "DRAW":
                self.result_text = "HOA! Ban co da day"
            elif self.is_spectator:
                self.result_text = f"{winner} THANG!"
            else:
                if self.my_name and winner_raw:
                    i_won = winner_raw == self.my_name
                else:
                    i_won = self.last_symbol == self.my_mark
                if reason == "WIN":
                    self.result_text = "BAN THANG!" if i_won else "BAN THUA!"
                else:
                    label = REASON_LABEL.get(reason, reason)
                    who = "BAN THANG" if i_won else "BAN THUA"
                    self.result_text = f"{who} ({label})"
            if self.leaving:
                self._back_to_lobby()

        # đối thủ rớt mạng: server tạm dừng đồng hồ và giữ ghế cho họ
        elif t == MsgType.OPPONENT_DISCONNECTED:
            name = str(d.get("username", ""))
            if name and name != self.my_name:
                left = d.get("time_left", d.get("timeout", RECONNECT_TIMEOUT))
                self.offline_name = name
                self.offline_left = float(left) if type(left) in (int, float) else float(RECONNECT_TIMEOUT)

        # đối thủ đã quay lại: tiếp tục ván đấu
        elif t == MsgType.OPPONENT_RECONNECTED:
            name = str(d.get("username", ""))
            if name and name == self.offline_name:
                self.offline_name = ""
                self.offline_left = 0.0
                self._show_notice(f"{name} da ket noi lai")

        # server gửi lại toàn bộ trạng thái ván đấu (vào lại phòng, khán giả vào giữa trận)
        elif t == MsgType.FULL_STATE_SYNC:
            board = d.get("board")
            if (
                isinstance(board, list)
                and len(board) == BOARD_SIZE
                and all(isinstance(row, list) and len(row) == BOARD_SIZE for row in board)
            ):
                self.grid = [row[:] for row in board]
            turn = d.get("current_turn")
            if turn in ("X", "O"):
                self.turn = turn
            left = d.get("time_left")
            if type(left) is int:
                self.time_left = left
            self.waiting = False
            self.pending = None
            self.offline_name = ""
            self.offline_left = 0.0

        # server từ chối nước đi (sai lượt, ô đã đánh...): hiện lỗi, mở khóa click
        elif t == MsgType.ERROR:
            self.waiting = False
            self.pending = None
            self._show_notice(d.get("msg", "Co loi xay ra"))
        elif t == MsgType.ONLINE_LIST:
            self.latest_players = d.get("users", [])
        elif t == MsgType.ROOM_LIST:
            self.latest_rooms = d.get("rooms", [])

    def update(self, dt: float) -> None:
        # đếm ngược thời gian chờ đối thủ kết nối lại (server không phát từng giây)
        if self.offline_name and self.offline_left > 0:
            self.offline_left = max(0.0, self.offline_left - dt)
        # chính mình rớt mạng thì khóa bàn cờ và báo người chơi
        self.lost_connection = (
            not self.game_over and not getattr(self.app.network, "connected", True)
        )
        # đếm ngược để tự tắt thông báo lỗi sau vài giây
        if self.notice_time > 0:
            self.notice_time -= dt
            if self.notice_time <= 0:
                self.notice = ""

    def _status(self):
        """Trả về (chữ, màu) cho dòng trạng thái bên phải."""
        if self.is_spectator:
            return "Che do KHAN GIA", X_COLOR
        if self.game_over:
            return "Tran dau ket thuc", TEXT
        if self.offline_name or self.lost_connection:
            return "Van dau tam dung", X_COLOR
        if self.my_mark not in ("X", "O"):
            return f"Luot hien tai: {self.turn}", TEXT
        if self.turn == self.my_mark:
            return "Den luot BAN", GREEN
        return "Doi doi thu danh...", TEXT

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill((245, 235, 220))
        title = f"Phong dau: {self.room_id}"
        if self.player_x and self.player_o:
            title += f"   X: {strip_vn(self.player_x)}  vs  O: {strip_vn(self.player_o)}"
        text = self.font.render(title, True, (20, 20, 20))
        screen.blit(text, (20, 20))

        cell = self._cell_size(screen.get_size())
        board_px = cell * BOARD_SIZE

        # tô ô đang trỏ chuột (vẽ trước lưới để lưới đè lên)
        if self.hover and not self.game_over:
            r, c = self.hover
            pygame.draw.rect(screen, HOVER,
                             (MARGIN + c * cell, TOP + r * cell, cell, cell))

        # vẽ lưới BOARD_SIZE x BOARD_SIZE
        for i in range(BOARD_SIZE + 1):
            px = MARGIN + i * cell
            py = TOP + i * cell
            pygame.draw.line(screen, LINE, (MARGIN, py), (MARGIN + board_px, py), 1)
            pygame.draw.line(screen, LINE, (px, TOP), (px, TOP + board_px), 1)

        # nhãn số hàng/cột, cứ 5 ô ghi một lần
        for i in range(0, BOARD_SIZE, 5):
            label = self.small_font.render(str(i), True, TEXT)
            cx = MARGIN + i * cell + cell // 2 - label.get_width() // 2
            cy = TOP + i * cell + cell // 2 - label.get_height() // 2
            screen.blit(label, (cx, TOP - 16))
            screen.blit(label, (MARGIN - 22, cy))

        # vẽ quân cờ có trong self.grid
        for r in range(BOARD_SIZE):
            for c in range(BOARD_SIZE):
                if self.grid[r][c]:
                    self._draw_piece(screen, r, c, self.grid[r][c], cell)

        # thông tin bên phải bàn cờ
        side_x = MARGIN * 2 + board_px
        status_text, status_color = self._status()
        screen.blit(self.font.render(status_text, True, status_color), (side_x, TOP))
        if self.my_mark in ("X", "O"):
            mark_color = X_COLOR if self.my_mark == "X" else O_COLOR
            screen.blit(self.font.render(f"Quan cua ban: {self.my_mark}", True, mark_color),
                        (side_x, TOP + 30))
        elif self.is_spectator and not self.game_over:
            screen.blit(self.font.render(f"Luot hien tai: {self.turn}", True, TEXT),
                        (side_x, TOP + 30))
        if self.hover and not self.is_spectator and not self.game_over:
            info = f"O: ({self.hover[0]}, {self.hover[1]})"
            screen.blit(self.font.render(info, True, TEXT), (side_x, TOP + 60))
        if self.notice:
            screen.blit(self.font.render(self.notice, True, X_COLOR), (side_x, TOP + 100))

        # đồng hồ đếm ngược của lượt, còn dưới 10 giây thì đổi sang màu đỏ
        if self.time_left is not None and not self.game_over:
            clock_color = X_COLOR if self.time_left <= 10 else TEXT
            screen.blit(self.font.render(f"Con lai: {self.time_left}s", True, clock_color),
                        (side_x, TOP + 130))

        button = self._leave_button()
        pygame.draw.rect(screen, (190, 55, 55), button, border_radius=6)
        if self.game_over:
            label = "Ve sanh"
        elif self.is_spectator:
            label = "Roi phong"
        elif self.leaving:
            label = "Dang roi..."
        else:
            label = "Thoat phong"
        button_text = self.font.render(label, True, (255, 255, 255))
        screen.blit(button_text, button_text.get_rect(center=button.center))

        # thông báo chờ kết nối lại, đặt dưới nút thoát phòng
        wait_y = TOP + 245
        if self.lost_connection:
            screen.blit(self.font.render("Ban mat ket noi Server", True, X_COLOR), (side_x, wait_y))
            screen.blit(self.small_font.render(
                f"Mo lai client, dang nhap cung ten trong {RECONNECT_TIMEOUT}s", True, TEXT),
                (side_x, wait_y + 26))
        elif self.offline_name and not self.game_over:
            screen.blit(self.font.render(f"{strip_vn(self.offline_name)} mat ket noi", True, X_COLOR),
                        (side_x, wait_y))
            screen.blit(self.font.render(f"Cho ket noi lai: {math.ceil(self.offline_left)}s", True, TEXT),
                        (side_x, wait_y + 26))

        # kết quả trận: dải chữ ở giữa bàn cờ
        if self.game_over and self.result_text:
            banner = pygame.Rect(MARGIN, TOP + board_px // 2 - 30, board_px, 60)
            pygame.draw.rect(screen, (30, 34, 45), banner, border_radius=8)
            msg = self.font.render(self.result_text, True, (250, 204, 21))
            screen.blit(msg, msg.get_rect(center=banner.center))

    #  vẽ một quân X hoặc O tại ô (row, col)
    def _draw_piece(self, screen, row, col, mark, cell):
        x = MARGIN + col * cell
        y = TOP + row * cell
        pad = max(3, cell // 5)
        if mark == "X":
            pygame.draw.line(screen, X_COLOR, (x + pad, y + pad), (x + cell - pad, y + cell - pad), 3)
            pygame.draw.line(screen, X_COLOR, (x + cell - pad, y + pad), (x + pad, y + cell - pad), 3)
        else:
            pygame.draw.circle(screen, O_COLOR, (x + cell // 2, y + cell // 2), cell // 2 - pad, 3)