import pygame

# Bảng màu cơ bản cho giao diện
BG_COLOR = (30, 34, 45)
PANEL_COLOR = (42, 48, 62)
ROW_COLOR = (52, 60, 78)
ROW_HOVER_COLOR = (63, 73, 94)
INPUT_BG = (22, 25, 34)

WHITE = (245, 245, 245)
GRAY = (160, 170, 185)
BLUE = (59, 130, 246)
BLUE_HOVER = (37, 99, 235)
GREEN = (34, 197, 94)
ORANGE = (245, 158, 11)
RED = (239, 68, 68)


class LobbyScene:
    def __init__(self, width=900, height=600):
        self.width = width
        self.height = height

        # Font chữ (dùng Arial để hiển thị tốt tiếng Việt trên Windows)
        self.font_title = pygame.font.SysFont("arial", 28, bold=True)
        self.font_heading = pygame.font.SysFont("arial", 18, bold=True)
        self.font_text = pygame.font.SysFont("arial", 16)
        self.font_small = pygame.font.SysFont("arial", 14)

        # Trạng thái nhập username
        self.username_input = ""
        self.my_username = None  # Lưu tên sau khi server xác nhận
        self.input_active = True
        self.status_msg = "Nhập tên của bạn để vào sảnh chờ."
        self.status_color = GRAY

        # Danh sách người chơi online: [{"username": "An", "status": "idle"}, ...]
        self.online_players = []
        self.scroll_y = 0
        self.action_buttons = []  # Lưu tọa độ các nút Thách đấu / Xem trận mỗi frame

        # Trạng thái lời mời thách đấu nhận được từ người khác
        self.incoming_challenger = None

        # Các vùng khung giao diện (Rect)
        self.input_rect = pygame.Rect(60, 125, 320, 40)
        self.join_btn_rect = pygame.Rect(395, 125, 120, 40)
        self.list_area = pygame.Rect(60, 225, width - 120, 325)

        # Nút chấp nhận / từ chối khi có lời mời
        self.accept_btn_rect = pygame.Rect(width - 265, 25, 95, 35)
        self.decline_btn_rect = pygame.Rect(width - 160, 25, 85, 35)

        # Các hàm callback để phần Network (client) gắn vào
        self.on_submit_username = None     # callback(username)
        self.on_challenge_player = None    # callback(target_username)
        self.on_spectate_player = None     # callback(target_username)
        self.on_reply_challenge = None     # callback(challenger_name, is_accepted)

        pygame.key.start_text_input()

    # ==========================================================
    # CÁC HÀM ĐỂ PHẦN MẠNG (CLIENT SOCKET) GỌI CẬP NHẬT UI
    # ==========================================================
    def set_login_success(self, username):
        """Gọi hàm này khi Server trả về gói tin đăng ký tên thành công."""
        self.my_username = username
        self.username_input = username
        self.input_active = False
        self.status_msg = f"Đã vào sảnh với tên: {username}"
        self.status_color = GREEN

    def set_login_error(self, error_text):
        """Gọi hàm này khi tên bị trùng hoặc không hợp lệ."""
        self.status_msg = f"Lỗi: {error_text}"
        self.status_color = RED

    def update_online_players(self, players_list):
        """Cập nhật danh sách người chơi online mới nhất từ Server."""
        self.online_players = players_list

    def set_incoming_challenge(self, challenger_name):
        """Hiển thị thông báo khi có người mời thách đấu."""
        self.incoming_challenger = challenger_name

    # ==========================================================
    # XỬ LÝ SỰ KIỆN CHUỘT & BÀN PHÍM
    # ==========================================================
    def handle_event(self, event):
        # 1. Xử lý click chuột
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos

            # Nếu đang có lời mời thách đấu thì ưu tiên xử lý 2 nút này
            if self.incoming_challenger:
                if self.accept_btn_rect.collidepoint(pos):
                    challenger = self.incoming_challenger
                    self.incoming_challenger = None
                    if self.on_reply_challenge:
                        self.on_reply_challenge(challenger, True)
                    return
                elif self.decline_btn_rect.collidepoint(pos):
                    challenger = self.incoming_challenger
                    self.incoming_challenger = None
                    if self.on_reply_challenge:
                        self.on_reply_challenge(challenger, False)
                    return

            # Click vào ô nhập username (chỉ cho nhập khi chưa đăng nhập)
            if self.my_username is None:
                self.input_active = self.input_rect.collidepoint(pos)

            # Click nút "Vào sảnh"
            if self.join_btn_rect.collidepoint(pos) and self.my_username is None:
                self._submit_username()

            # Click vào nút "Thách đấu" hoặc "Xem trận" trong danh sách
            if self.list_area.collidepoint(pos):
                for btn_rect, target_user, action in self.action_buttons:
                    if btn_rect.collidepoint(pos):
                        if self.my_username is None:
                            self.status_msg = "Bạn cần nhập username trước!"
                            self.status_color = ORANGE
                            return

                        if action == "challenge":
                            self.status_msg = f"Đã gửi lời mời tới {target_user}..."
                            self.status_color = BLUE
                            if self.on_challenge_player:
                                self.on_challenge_player(target_user)
                        elif action == "spectate":
                            self.status_msg = f"Đang vào xem trận của {target_user}..."
                            self.status_color = ORANGE
                            if self.on_spectate_player:
                                self.on_spectate_player(target_user)

        # 2. Cuộn danh sách bằng con lăn chuột
        elif event.type == pygame.MOUSEWHEEL:
            if self.list_area.collidepoint(pygame.mouse.get_pos()):
                self.scroll_y -= event.y * 25
                max_scroll = max(0, len(self.online_players) * 58 - self.list_area.height)
                self.scroll_y = max(0, min(self.scroll_y, max_scroll))

        # 3. Nhập văn bản (hỗ trợ gõ tiếng Việt có dấu)
        elif event.type == pygame.TEXTINPUT and self.input_active and self.my_username is None:
            if len(self.username_input) < 16:
                self.username_input += event.text

        # 4. Phím Backspace và Enter
        elif event.type == pygame.KEYDOWN and self.input_active and self.my_username is None:
            if event.key == pygame.K_BACKSPACE:
                self.username_input = self.username_input[:-1]
            elif event.key == pygame.K_RETURN:
                self._submit_username()

    def _submit_username(self):
        name = self.username_input.strip()
        if len(name) < 2:
            self.status_msg = "Username phải có ít nhất 2 ký tự!"
            self.status_color = ORANGE
            return

        if self.on_submit_username:
            self.on_submit_username(name)
        else:
            # Nếu chạy test giao diện độc lập chưa nối server
            self.set_login_success(name)

    def update(self, dt):
        pass

    # ==========================================================
    # VẼ GIAO DIỆN LÊN MÀN HÌNH
    # ==========================================================
    def draw(self, screen):
        screen.fill(BG_COLOR)

        # Tiêu đề game
        title_surf = self.font_title.render("GAME CARO TRỰC TUYẾN", True, WHITE)
        screen.blit(title_surf, (45, 25))

        # Banner thông báo nếu có người mời thách đấu
        if self.incoming_challenger:
            self._draw_challenge_banner(screen)

        # Khung 1: Nhập username
        self._draw_username_box(screen)

        # Khung 2: Danh sách người chơi online
        self._draw_online_list(screen)

    def _draw_challenge_banner(self, screen):
        banner_rect = pygame.Rect(400, 18, self.width - 445, 48)
        pygame.draw.rect(screen, PANEL_COLOR, banner_rect, border_radius=8)
        pygame.draw.rect(screen, BLUE, banner_rect, width=2, border_radius=8)

        msg = f"{self.incoming_challenger} mời bạn đấu!"
        msg_surf = self.font_small.render(msg, True, WHITE)
        screen.blit(msg_surf, (banner_rect.x + 12, banner_rect.y + 15))

        # Nút Chấp nhận
        pygame.draw.rect(screen, GREEN, self.accept_btn_rect, border_radius=6)
        acc_txt = self.font_small.render("Chấp nhận", True, WHITE)
        screen.blit(acc_txt, acc_txt.get_rect(center=self.accept_btn_rect.center))

        # Nút Từ chối
        pygame.draw.rect(screen, RED, self.decline_btn_rect, border_radius=6)
        dec_txt = self.font_small.render("Từ chối", True, WHITE)
        screen.blit(dec_txt, dec_txt.get_rect(center=self.decline_btn_rect.center))

    def _draw_username_box(self, screen):
        panel_rect = pygame.Rect(45, 80, self.width - 90, 105)
        pygame.draw.rect(screen, PANEL_COLOR, panel_rect, border_radius=10)

        label = self.font_heading.render("Tên người chơi (Username):", True, WHITE)
        screen.blit(label, (60, 92))

        # Vẽ ô input
        border_color = BLUE if self.input_active else GRAY
        pygame.draw.rect(screen, INPUT_BG, self.input_rect, border_radius=6)
        pygame.draw.rect(screen, border_color, self.input_rect, width=2, border_radius=6)

        if self.username_input:
            txt_surf = self.font_text.render(self.username_input, True, WHITE)
        else:
            txt_surf = self.font_text.render("Nhập tên hiển thị...", True, GRAY)
        screen.blit(txt_surf, (self.input_rect.x + 12, self.input_rect.y + 10))

        # Vẽ con trỏ nhấp nháy mỗi 0.5 giây
        if self.input_active and self.my_username is None:
            if (pygame.time.get_ticks() // 500) % 2 == 0:
                cursor_x = self.input_rect.x + 14 + (txt_surf.get_width() if self.username_input else 0)
                pygame.draw.line(
                    screen,
                    WHITE,
                    (cursor_x, self.input_rect.y + 8),
                    (cursor_x, self.input_rect.bottom - 8),
                    2,
                )

        # Vẽ nút "Vào sảnh"
        btn_color = GRAY if self.my_username else BLUE
        btn_label = "Đã kết nối" if self.my_username else "Vào sảnh"
        pygame.draw.rect(screen, btn_color, self.join_btn_rect, border_radius=6)
        btn_txt = self.font_heading.render(btn_label, True, WHITE)
        screen.blit(btn_txt, btn_txt.get_rect(center=self.join_btn_rect.center))

        # Dòng thông báo trạng thái bên cạnh nút
        status_surf = self.font_small.render(self.status_msg, True, self.status_color)
        screen.blit(status_surf, (self.join_btn_rect.right + 18, self.join_btn_rect.y + 12))

    def _draw_online_list(self, screen):
        outer_rect = pygame.Rect(45, 198, self.width - 90, self.height - 218)
        pygame.draw.rect(screen, PANEL_COLOR, outer_rect, border_radius=10)

        header = f"Danh sách người chơi trực tuyến ({len(self.online_players)})"
        header_surf = self.font_heading.render(header, True, WHITE)
        screen.blit(header_surf, (60, 210))

        self.action_buttons.clear()

        if not self.online_players:
            empty_surf = self.font_text.render("Chưa có ai online trong sảnh...", True, GRAY)
            screen.blit(empty_surf, empty_surf.get_rect(center=self.list_area.center))
            return

        # Giới hạn vùng vẽ để danh sách cuộn không bị tràn ra ngoài khung
        screen.set_clip(self.list_area)
        mouse_pos = pygame.mouse.get_pos()

        for i, player in enumerate(self.online_players):
            row_y = self.list_area.y + 15 + i * 58 - self.scroll_y
            row_rect = pygame.Rect(self.list_area.x, row_y, self.list_area.width, 50)

            if not row_rect.colliderect(self.list_area):
                continue

            is_me = player["username"] == self.my_username
            bg = ROW_HOVER_COLOR if row_rect.collidepoint(mouse_pos) else ROW_COLOR
            pygame.draw.rect(screen, bg, row_rect, border_radius=8)

            # Chấm tròn trạng thái (Xanh: rảnh, Cam: đang đấu)
            status = player.get("status", "idle")
            dot_color = GREEN if status == "idle" else ORANGE
            pygame.draw.circle(screen, dot_color, (row_rect.x + 20, row_rect.centery), 6)

            # Tên người chơi + trạng thái chữ
            name_text = f"{player['username']} (Bạn)" if is_me else player["username"]
            status_text = "Sẵn sàng" if status == "idle" else "Đang đấu"
            info_surf = self.font_text.render(f"{name_text}  -  [{status_text}]", True, WHITE)
            screen.blit(info_surf, (row_rect.x + 38, row_rect.y + 15))

            # Vẽ nút tương tác bên phải (không vẽ cho chính mình)
            if not is_me:
                btn_rect = pygame.Rect(row_rect.right - 125, row_rect.y + 8, 110, 34)
                if status == "idle":
                    color = BLUE_HOVER if btn_rect.collidepoint(mouse_pos) else BLUE
                    label = "Thách đấu"
                    action = "challenge"
                else:
                    color = ORANGE
                    label = "Xem trận"
                    action = "spectate"

                pygame.draw.rect(screen, color, btn_rect, border_radius=6)
                lbl_surf = self.font_small.render(label, True, WHITE)
                screen.blit(lbl_surf, lbl_surf.get_rect(center=btn_rect.center))

                # Lưu lại nút để bắt sự kiện click
                if btn_rect.colliderect(self.list_area):
                    self.action_buttons.append((btn_rect, player["username"], action))

        screen.set_clip(None)


# ==========================================================
# CHẠY THỬ GIAO DIỆN VỚI DỮ LIỆU GIẢ (MOCK DATA)
# ==========================================================
if __name__ == "__main__":
    pygame.init()
    screen = pygame.display.set_mode((900, 600))
    pygame.display.set_caption("Test Lobby Scene - Caro Online")
    clock = pygame.time.Clock()

    lobby = LobbyScene(900, 600)

    # Giả lập danh sách người chơi từ server gửi về
    sample_players = [
        {"username": "MinhKhoa", "status": "idle"},
        {"username": "ThanhTam", "status": "playing"},
        {"username": "HoangNam", "status": "idle"},
        {"username": "LinhNhi", "status": "playing"},
        {"username": "TuanAnh", "status": "idle"},
        {"username": "QuocBao", "status": "idle"},
    ]
    lobby.update_online_players(sample_players)
    lobby.set_incoming_challenge("MinhKhoa")

    # In ra console để kiểm tra các sự kiện gọi mạng
    lobby.on_challenge_player = lambda target: print("Gửi Packet thách đấu tới:", target)
    lobby.on_spectate_player = lambda target: print("Gửi Packet vào xem trận của:", target)
    lobby.on_reply_challenge = lambda user, ok: print(f"Trả lời {user}: {ok}")

    running = True
    while running:
        dt = clock.tick(60) / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            lobby.handle_event(event)

        lobby.update(dt)
        lobby.draw(screen)
        pygame.display.flip()

    pygame.quit()
