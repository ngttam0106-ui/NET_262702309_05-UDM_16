import sys
import pygame

# Bảng màu đơn giản
BG_COLOR = (24, 28, 38)
PANEL_COLOR = (36, 42, 58)
ROW_COLOR = (48, 56, 76)
BLUE = (59, 130, 246)
GREEN = (34, 197, 94)
RED = (239, 68, 68)
YELLOW = (245, 158, 11)
WHITE = (240, 244, 248)
GRAY = (160, 170, 185)


class LobbyScene:
    def __init__(self, width=850, height=600, host="127.0.0.1", port=5555, on_start_game=None):
        self.width = width
        self.height = height
        self.host = host
        self.port = port
        self.on_start_game = on_start_game  # hàm callback để chuyển sang GameScene

        # Trạng thái màn hình: "LOGIN" hoặc "LOBBY"
        self.state = "LOGIN"

        # Biến dùng cho màn hình đăng nhập
        self.username = ""
        self.input_text = ""
        self.input_active = True
        self.pending_name = None
        self.status_msg = "Nhập tên của bạn để vào sảnh chờ"
        self.status_color = GRAY

        # Biến dùng cho sảnh chờ
        self.online_users = []        # [{"username": "Tam", "status": "IDLE"}, ...]
        self.incoming_invite = None   # tên người đang mời mình
        self.waiting_invite = None    # tên người mình đang chờ họ đồng ý
        self.lobby_msg = "Đang trực tuyến"
        self.lobby_msg_color = GREEN
        self.scroll_y = 0
        self.max_scroll = 0

        # Lưu vùng bấm chuột của các nút
        self.invite_buttons = []
        self.refresh_rect = pygame.Rect(0, 0, 0, 0)
        self.logout_rect = pygame.Rect(0, 0, 0, 0)
        self.list_area = pygame.Rect(0, 0, 0, 0)

        # Khởi tạo font hỗ trợ tiếng Việt
        if not pygame.font.get_init():
            pygame.font.init()
        self.font_title = pygame.font.SysFont("arial,segoeui,dejavusans", 24, bold=True)
        self.font_sub = pygame.font.SysFont("arial,segoeui,dejavusans", 17, bold=True)
        self.font_text = pygame.font.SysFont("arial,segoeui,dejavusans", 15)
        self.font_small = pygame.font.SysFont("arial,segoeui,dejavusans", 13)

    # ---- Xử lý gói tin từ Server ----
    def _parse_raw_msg(self, raw_str):
        """Dự phòng nếu Server gửi chuỗi kiểu LOGIN_OK hoặc ONLINE_LIST|Tam:IDLE,Nhi:PLAYING"""
        parts = raw_str.strip().split("|")
        cmd = parts[0]

        if cmd == "LOGIN_OK":
            return {"type": "LOGIN_OK", "username": parts[1].strip() if len(parts) > 1 else ""}
        if cmd == "LOGIN_FAIL":
            return {"type": "LOGIN_FAIL", "reason": parts[1].strip() if len(parts) > 1 else "Tên đã tồn tại!"}
        if cmd == "ONLINE_LIST":
            users = []
            if len(parts) > 1 and parts[1].strip():
                for item in parts[1].split(","):
                    item = item.strip()
                    if not item:
                        continue
                    if ":" in item:
                        name, st = item.split(":", 1)
                        users.append({"username": name.strip(), "status": st.strip().upper()})
                    else:
                        users.append({"username": item, "status": "IDLE"})
            return {"type": "ONLINE_LIST", "users": users}
        if cmd == "INVITE_RECEIVED" and len(parts) > 1:
            return {"type": "INVITE_RECEIVED", "from": parts[1].strip()}
        if cmd == "INVITE_DECLINED" and len(parts) > 1:
            return {"type": "INVITE_DECLINED", "from": parts[1].strip()}
        if cmd == "START_GAME" and len(parts) >= 4:
            return {
                "type": "START_GAME",
                "room_id": parts[1].strip(),
                "p1": parts[2].strip(),
                "p2": parts[3].strip(),
                "symbol": parts[4].strip() if len(parts) > 4 else "X",
            }
        return {"type": "UNKNOWN"}

    def handle_server_message(self, msg, network):
        """Nhận gói tin từ queue của NetworkClient rồi cập nhật giao diện."""
        if msg.get("type") == "RAW":
            msg = self._parse_raw_msg(str(msg.get("data", "")))

        msg_type = msg.get("type")

        if msg_type == "CONNECTED":
            if self.pending_name:
                network.send_login(self.pending_name)
                self.status_msg = "Đang kiểm tra tên..."
                self.status_color = BLUE

        elif msg_type == "CONNECT_FAIL":
            self.pending_name = None
            self.status_msg = msg.get("message", "Không kết nối được server!")
            self.status_color = RED

        elif msg_type == "LOGIN_OK":
            self.username = (msg.get("username") or self.pending_name or self.input_text).strip()
            self.pending_name = None
            self.incoming_invite = None
            self.waiting_invite = None
            self.state = "LOBBY"
            self.scroll_y = 0
            self.lobby_msg = "Đăng nhập thành công"
            self.lobby_msg_color = GREEN
            if hasattr(network, "request_online_list"):
                network.request_online_list()

        elif msg_type == "LOGIN_FAIL":
            self.pending_name = None
            self.status_msg = msg.get("reason", "Tên đã có người dùng, bạn chọn tên khác nhé!")
            self.status_color = RED

        elif msg_type == "ONLINE_LIST":
            self._update_online_list(msg.get("users", []))

        elif msg_type == "INVITE_SENT":
            target = msg.get("to")
            if target:
                self.waiting_invite = target
                self.lobby_msg = f"Đã mời {target}, đang chờ phản hồi..."
                self.lobby_msg_color = BLUE

        elif msg_type == "INVITE_RECEIVED":
            sender = str(msg.get("from", "")).strip()
            if sender and sender != self.username:
                self.incoming_invite = sender
                self.lobby_msg = f"{sender} đang mời bạn đấu!"
                self.lobby_msg_color = YELLOW

        elif msg_type == "INVITE_DECLINED":
            who = msg.get("from", "Đối thủ")
            if who == self.waiting_invite:
                self.waiting_invite = None
            self.lobby_msg = f"{who} đã từ chối lời mời."
            self.lobby_msg_color = YELLOW

        elif msg_type == "INVITE_ERROR":
            self.waiting_invite = None
            self.lobby_msg = msg.get("message", "Không gửi được lời mời.")
            self.lobby_msg_color = RED

        elif msg_type == "START_GAME":
            self.incoming_invite = None
            self.waiting_invite = None
            # Tự động chuyển sang GameScene qua callback hoặc return cho client_app xử lý
            if self.on_start_game is not None:
                self.on_start_game(msg)
            return {"action": "START_GAME", "data": msg}

        elif msg_type == "DISCONNECTED":
            self._reset_state()
            self.state = "LOGIN"
            self.status_msg = msg.get("message", "Mất kết nối tới server!")
            self.status_color = RED

        return None

    def _update_online_list(self, raw_users):
        new_list = []
        for u in raw_users:
            if isinstance(u, str) and u.strip():
                new_list.append({"username": u.strip(), "status": "IDLE"})
            elif isinstance(u, dict) and u.get("username"):
                new_list.append({
                    "username": str(u["username"]).strip(),
                    "status": str(u.get("status", "IDLE")).strip().upper(),
                })
        self.online_users = new_list

        # Nếu người mời thoát hoặc đã vào ván khác thì tự tắt popup
        if self.incoming_invite:
            found = next((u for u in self.online_users if u["username"] == self.incoming_invite), None)
            if found is None or found["status"] != "IDLE":
                self.lobby_msg = f"Lời mời của {self.incoming_invite} đã hết hạn."
                self.lobby_msg_color = GRAY
                self.incoming_invite = None

        if self.waiting_invite:
            found = next((u for u in self.online_users if u["username"] == self.waiting_invite), None)
            if found is None or found["status"] != "IDLE":
                self.waiting_invite = None

    def on_return_to_lobby(self, network):
        self.incoming_invite = None
        self.waiting_invite = None
        self.lobby_msg = "Đã quay lại sảnh chờ"
        self.lobby_msg_color = GREEN
        if network.connected and hasattr(network, "request_online_list"):
            network.request_online_list()

    def _reset_state(self):
        self.online_users = []
        self.incoming_invite = None
        self.waiting_invite = None
        self.pending_name = None
        self.scroll_y = 0

    # ---- Tính vị trí khung để vẽ và click luôn khớp nhau ----
    def get_login_rects(self):
        card = pygame.Rect(self.width // 2 - 220, self.height // 2 - 150, 440, 300)
        input_rect = pygame.Rect(card.x + 45, card.y + 125, 350, 42)
        btn_rect = pygame.Rect(card.centerx - 95, card.y + 188, 190, 42)
        return card, input_rect, btn_rect

    def get_popup_rects(self):
        box = pygame.Rect(self.width // 2 - 200, self.height // 2 - 95, 400, 190)
        accept_rect = pygame.Rect(box.centerx - 130, box.bottom - 58, 120, 38)
        decline_rect = pygame.Rect(box.centerx + 10, box.bottom - 58, 120, 38)
        return box, accept_rect, decline_rect

    # ---- Xử lý sự kiện bàn phím và chuột ----
    def handle_event(self, event, network):
        if self.state == "LOGIN":
            self._handle_login_event(event, network)
        else:
            self._handle_lobby_event(event, network)

    def _handle_login_event(self, event, network):
        _, input_rect, btn_rect = self.get_login_rects()

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.input_active = input_rect.collidepoint(event.pos)
            if btn_rect.collidepoint(event.pos):
                self.submit_login(network)

        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.submit_login(network)
            elif event.key == pygame.K_BACKSPACE and self.input_active:
                self.input_text = self.input_text[:-1]

        elif event.type == pygame.TEXTINPUT and self.input_active:
            for ch in event.text:
                if ch.isprintable() and len(self.input_text) < 20:
                    self.input_text += ch

    def submit_login(self, network):
        name = self.input_text.strip()
        if not name:
            self.status_msg = "Bạn chưa nhập username!"
            self.status_color = RED
            return
        if any(ch in name for ch in "|,:;"):
            self.status_msg = "Tên không được chứa ký tự | , : ;"
            self.status_color = RED
            return

        if not network.connected:
            self.pending_name = name
            network.connect_async(self.host, self.port)
            self.status_msg = "Đang kết nối tới server..."
            self.status_color = BLUE
            return

        self.pending_name = name
        network.send_login(name)
        self.status_msg = "Đang kiểm tra tên..."
        self.status_color = BLUE

    def _reply_invite(self, accepted, network):
        if not self.incoming_invite:
            return
        sender = self.incoming_invite
        self.incoming_invite = None
        network.send_invite_response(sender, accepted)
        if accepted:
            self.lobby_msg = f"Đã đồng ý với {sender}, đang vào bàn cờ..."
            self.lobby_msg_color = GREEN
        else:
            self.lobby_msg = f"Đã từ chối lời mời của {sender}."
            self.lobby_msg_color = GRAY

    def _handle_lobby_event(self, event, network):
        # Đang mở popup thì chặn không cho bấm xuyên xuống danh sách phía sau
        if self.incoming_invite:
            _, accept_rect, decline_rect = self.get_popup_rects()
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if accept_rect.collidepoint(event.pos):
                    self._reply_invite(True, network)
                elif decline_rect.collidepoint(event.pos):
                    self._reply_invite(False, network)
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self._reply_invite(True, network)
                elif event.key == pygame.K_ESCAPE:
                    self._reply_invite(False, network)
            return

        if event.type == pygame.MOUSEWHEEL:
            if self.list_area.collidepoint(pygame.mouse.get_pos()):
                self.scroll_y = max(0, min(self.max_scroll, self.scroll_y - event.y * 30))
            return

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self.logout_rect.collidepoint(pos):
                if hasattr(network, "send_logout"):
                    network.send_logout()
                network.disconnect()
                self._reset_state()
                self.state = "LOGIN"
                self.status_msg = "Đã thoát sảnh chờ."
                self.status_color = GRAY
                return

            if self.refresh_rect.collidepoint(pos):
                if hasattr(network, "request_online_list"):
                    network.request_online_list()
                return

            for rect, target_user in self.invite_buttons:
                if rect.collidepoint(pos):
                    self.waiting_invite = target_user
                    network.send_invite(target_user)
                    self.lobby_msg = f"Đang gửi lời mời tới {target_user}..."
                    self.lobby_msg_color = BLUE
                    return

    # ---- Vẽ giao diện ----
    def draw(self, screen):
        self.width, self.height = screen.get_size()
        screen.fill(BG_COLOR)

        if self.state == "LOGIN":
            self._draw_login(screen)
        else:
            self._draw_lobby(screen)
            if self.incoming_invite:
                self._draw_invite_popup(screen)

    def _draw_button(self, screen, rect, text, color, font=None):
        pygame.draw.rect(screen, color, rect, border_radius=8)
        use_font = font or self.font_small
        surf = use_font.render(text, True, WHITE)
        screen.blit(surf, (rect.centerx - surf.get_width() // 2, rect.centery - surf.get_height() // 2))

    def _draw_login(self, screen):
        card, input_rect, btn_rect = self.get_login_rects()
        pygame.draw.rect(screen, PANEL_COLOR, card, border_radius=12)

        title = self.font_title.render("CARO ONLINE - UDM_16", True, WHITE)
        screen.blit(title, (card.centerx - title.get_width() // 2, card.y + 32))

        lbl = self.font_small.render("Tên người chơi (tối đa 20 ký tự):", True, GRAY)
        screen.blit(lbl, (input_rect.x, input_rect.y - 24))

        pygame.draw.rect(screen, (20, 24, 34), input_rect, border_radius=8)
        pygame.draw.rect(screen, BLUE if self.input_active else GRAY, input_rect, 2, border_radius=8)

        show_txt = self.input_text if self.input_text else "Nhập username..."
        txt_col = WHITE if self.input_text else (110, 120, 138)
        txt_surf = self.font_text.render(show_txt, True, txt_col)
        screen.blit(txt_surf, (input_rect.x + 12, input_rect.centery - txt_surf.get_height() // 2))

        # Con trỏ nhấp nháy đơn giản
        if self.input_active and (pygame.time.get_ticks() // 500) % 2 == 0:
            cx = input_rect.x + 12 + (txt_surf.get_width() + 2 if self.input_text else 0)
            cx = min(cx, input_rect.right - 10)
            pygame.draw.line(screen, WHITE, (cx, input_rect.y + 9), (cx, input_rect.bottom - 9), 2)

        self._draw_button(screen, btn_rect, "VÀO SẢNH", BLUE, self.font_sub)

        status_surf = self.font_small.render(self.status_msg, True, self.status_color)
        screen.blit(status_surf, (card.centerx - status_surf.get_width() // 2, btn_rect.bottom + 20))

    def _draw_lobby(self, screen):
        self.invite_buttons = []

        # Thanh tiêu đề trên cùng
        header = pygame.Rect(25, 20, self.width - 50, 68)
        pygame.draw.rect(screen, PANEL_COLOR, header, border_radius=10)

        hello = self.font_sub.render(f"Xin chào: {self.username}", True, WHITE)
        screen.blit(hello, (header.x + 20, header.y + 12))

        status = self.font_small.render(self.lobby_msg, True, self.lobby_msg_color)
        screen.blit(status, (header.x + 20, header.y + 40))

        self.logout_rect = pygame.Rect(header.right - 95, header.y + 17, 78, 34)
        self.refresh_rect = pygame.Rect(self.logout_rect.x - 98, header.y + 17, 88, 34)
        self._draw_button(screen, self.refresh_rect, "Làm mới", ROW_COLOR)
        self._draw_button(screen, self.logout_rect, "Thoát", RED)

        # Khung danh sách người chơi online
        heading = self.font_sub.render(f"Người chơi online ({len(self.online_users)})", True, WHITE)
        screen.blit(heading, (25, 102))

        panel = pygame.Rect(25, 132, self.width - 50, self.height - 157)
        pygame.draw.rect(screen, PANEL_COLOR, panel, border_radius=10)
        self.list_area = panel.inflate(-24, -24)

        row_h, gap = 50, 8
        total_h = len(self.online_users) * (row_h + gap)
        self.max_scroll = max(0, total_h - self.list_area.h)
        self.scroll_y = min(self.scroll_y, self.max_scroll)

        old_clip = screen.get_clip()
        screen.set_clip(self.list_area)

        if not self.online_users:
            empty = self.font_text.render("Chưa có ai trong sảnh.", True, GRAY)
            screen.blit(empty, (self.list_area.centerx - empty.get_width() // 2, self.list_area.y + 25))
        else:
            y = self.list_area.y - self.scroll_y
            for user in self.online_users:
                uname = user["username"]
                st = user["status"]
                row = pygame.Rect(self.list_area.x, y, self.list_area.w, row_h)

                if row.bottom >= self.list_area.y and row.top <= self.list_area.bottom:
                    pygame.draw.rect(screen, ROW_COLOR, row, border_radius=8)

                    is_me = uname == self.username
                    is_idle = st == "IDLE"
                    dot_col = BLUE if is_me else (GREEN if is_idle else YELLOW)
                    badge = "Bạn" if is_me else ("Rảnh" if is_idle else "Đang đấu")

                    pygame.draw.circle(screen, dot_col, (row.x + 18, row.centery), 5)
                    txt = self.font_text.render(f"{uname}  [{badge}]", True, WHITE)
                    screen.blit(txt, (row.x + 32, row.centery - txt.get_height() // 2))

                    if not is_me and is_idle:
                        btn = pygame.Rect(row.right - 115, row.centery - 15, 100, 30)
                        if self.waiting_invite == uname:
                            self._draw_button(screen, btn, "Đang chờ...", GRAY)
                        elif self.waiting_invite is not None:
                            self._draw_button(screen, btn, "Mời đấu", (85, 95, 115))
                        else:
                            self._draw_button(screen, btn, "Mời đấu", GREEN)
                            if btn.colliderect(self.list_area):
                                self.invite_buttons.append((btn.clip(self.list_area), uname))

                y += row_h + gap

        screen.set_clip(old_clip)

    def _draw_invite_popup(self, screen):
        # Lớp mờ che phía sau
        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 165))
        screen.blit(overlay, (0, 0))

        box, accept_rect, decline_rect = self.get_popup_rects()
        pygame.draw.rect(screen, PANEL_COLOR, box, border_radius=12)
        pygame.draw.rect(screen, YELLOW, box, 2, border_radius=12)

        title = self.font_sub.render("LỜI MỜI THÁCH ĐẤU", True, YELLOW)
        screen.blit(title, (box.centerx - title.get_width() // 2, box.y + 24))

        msg = self.font_text.render(f"{self.incoming_invite} mời bạn chơi Caro!", True, WHITE)
        screen.blit(msg, (box.centerx - msg.get_width() // 2, box.y + 68))

        hint = self.font_small.render("Enter: Chấp nhận   |   Esc: Từ chối", True, GRAY)
        screen.blit(hint, (box.centerx - hint.get_width() // 2, box.y + 98))

        self._draw_button(screen, accept_rect, "Chấp nhận", GREEN, self.font_text)
        self._draw_button(screen, decline_rect, "Từ chối", RED, self.font_text)


# ---- Chạy thử riêng file này: python client/lobby_scene.py ----
# Nhấn F2 để giả lập có người mời, F3 để giả lập đối thủ đồng ý -> vào bàn cờ
if __name__ == "__main__":
    class FakeNet:
        def __init__(self):
            self.connected = True
            self.inbox = []
            self.me = "Dat"

        def connect_async(self, host, port):
            self.connected = True
            self.inbox.append({"type": "CONNECTED"})

        def disconnect(self):
            self.connected = False

        def send_login(self, name):
            if name.lower() == "tam":
                self.inbox.append({"type": "LOGIN_FAIL", "reason": "Tên 'Tam' đã tồn tại!"})
            else:
                self.me = name
                self.inbox.append({"type": "LOGIN_OK", "username": name})

        def send_logout(self):
            pass

        def request_online_list(self):
            self.inbox.append({
                "type": "ONLINE_LIST",
                "users": [
                    {"username": self.me, "status": "IDLE"},
                    {"username": "Tam", "status": "IDLE"},
                    {"username": "Nhi", "status": "IDLE"},
                    {"username": "Trong", "status": "PLAYING"},
                ],
            })

        def send_invite(self, target):
            self.inbox.append({"type": "INVITE_SENT", "to": target})

        def send_invite_response(self, sender, accepted):
            if accepted:
                self.inbox.append({
                    "type": "START_GAME",
                    "room_id": "R1",
                    "p1": sender,
                    "p2": self.me,
                    "symbol": "O",
                })

    class DemoGameScene:
        def __init__(self, data, on_back):
            self.data = data
            self.on_back = on_back
            self.font = pygame.font.SysFont("arial,dejavusans", 18, bold=True)
            self.back_rect = pygame.Rect(340, 540, 170, 38)

        def handle_event(self, event):
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.back_rect.collidepoint(event.pos):
                    self.on_back()

        def draw(self, screen):
            screen.fill(BG_COLOR)
            txt = self.font.render(
                f"GameScene - Phòng {self.data['room_id']}: {self.data['p1']} vs {self.data['p2']} ({self.data['symbol']})",
                True, WHITE,
            )
            screen.blit(txt, (30, 18))
            # Vẽ nhanh bàn cờ 30x30 trống minh họa
            cell = 15
            bx, by = (850 - 30 * cell) // 2, 65
            pygame.draw.rect(screen, (230, 204, 155), (bx, by, 30 * cell, 30 * cell))
            for i in range(31):
                pygame.draw.line(screen, (90, 75, 50), (bx + i * cell, by), (bx + i * cell, by + 30 * cell))
                pygame.draw.line(screen, (90, 75, 50), (bx, by + i * cell), (bx + 30 * cell, by + i * cell))
            pygame.draw.rect(screen, BLUE, self.back_rect, border_radius=8)
            lbl = self.font.render("Về sảnh", True, WHITE)
            screen.blit(lbl, (self.back_rect.centerx - lbl.get_width() // 2, self.back_rect.centery - lbl.get_height() // 2))

    pygame.init()
    if hasattr(pygame.key, "start_text_input"):
        pygame.key.start_text_input()
    screen = pygame.display.set_mode((850, 600))
    pygame.display.set_caption("Demo LobbyScene (F2: Nhận lời mời | F3: Vào GameScene)")
    clock = pygame.time.Clock()
    net = FakeNet()
    game_scene = None

    def open_game(data):
        nonlocal game_scene
        game_scene = DemoGameScene(data, back_to_lobby)

    def back_to_lobby():
        nonlocal game_scene
        game_scene = None
        lobby.on_return_to_lobby(net)

    lobby = LobbyScene(850, 600, on_start_game=open_game)

    running = True
    while running:
        while net.inbox:
            lobby.handle_server_message(net.inbox.pop(0), net)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif game_scene is not None:
                game_scene.handle_event(event)
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F2 and lobby.state == "LOBBY":
                net.inbox.append({"type": "INVITE_RECEIVED", "from": "Nhi"})
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F3 and lobby.state == "LOBBY":
                net.inbox.append({
                    "type": "START_GAME", "room_id": "R2", "p1": lobby.username, "p2": "Tam", "symbol": "X"
                })
            else:
                lobby.handle_event(event, net)

        if game_scene is not None:
            game_scene.draw(screen)
        else:
            lobby.draw(screen)

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    sys.exit()
