import pygame


class LobbyScene:
    def __init__(self, width=800, height=600):
        self.width = width
        self.height = height
        self.font = pygame.font.SysFont("arial", 20)
        self.title_font = pygame.font.SysFont("arial", 28, bold=True)

        # 1. Dữ liệu nhập Username
        self.username = ""
        self.is_logged_in = False
        self.message = "Nhập tên của bạn rồi bấm Vào sảnh"

        # 2. Danh sách người chơi online: [{"name": "An", "status": "idle"}, ...]
        self.players = []
        self.challenge_buttons = []  # Lưu danh sách (Rect, tên_đối_thủ)

        # Khung ô nhập tên và nút Vào sảnh
        self.input_box = pygame.Rect(50, 100, 300, 40)
        self.join_btn = pygame.Rect(370, 100, 120, 40)

        # Các hàm nối với phần mạng (Socket)
        self.on_login = None       # Gọi khi bấm Vào sảnh: on_login(username)
        self.on_challenge = None   # Gọi khi bấm Thách đấu: on_challenge(target_name)

        pygame.key.start_text_input()

    def set_players(self, players):
        """Gọi hàm này khi Server gửi danh sách người chơi online về."""
        self.players = players

    def set_logged_in(self, username):
        """Gọi hàm này khi Server xác nhận tên hợp lệ."""
        self.username = username
        self.is_logged_in = True
        self.message = f"Xin chào, {username}!"

    def handle_event(self, event):
        # Gõ chữ từ bàn phím (hỗ trợ tiếng Việt)
        if event.type == pygame.TEXTINPUT and not self.is_logged_in:
            if len(self.username) < 15:
                self.username += event.text

        # Xóa chữ (Backspace) hoặc nhấn Enter
        elif event.type == pygame.KEYDOWN and not self.is_logged_in:
            if event.key == pygame.K_BACKSPACE:
                self.username = self.username[:-1]
            elif event.key == pygame.K_RETURN:
                self._submit_login()

        # Click chuột
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.join_btn.collidepoint(event.pos) and not self.is_logged_in:
                self._submit_login()

            for btn_rect, target_name in self.challenge_buttons:
                if btn_rect.collidepoint(event.pos):
                    if not self.is_logged_in:
                        self.message = "Bạn cần nhập username trước!"
                    else:
                        self.message = f"Đã gửi lời mời tới {target_name}!"
                        if self.on_challenge:
                            self.on_challenge(target_name)

    def _submit_login(self):
        name = self.username.strip()
        if len(name) < 2:
            self.message = "Tên phải có ít nhất 2 ký tự!"
            return

        if self.on_login:
            self.on_login(name)
        else:
            self.set_logged_in(name)

    def draw(self, screen):
        screen.fill((30, 34, 45))

        # Tiêu đề
        title = self.title_font.render("SẢNH CHỜ CARO ONLINE", True, (255, 255, 255))
        screen.blit(title, (50, 30))

        # --- PHẦN 1: Ô NHẬP USERNAME ---
        pygame.draw.rect(screen, (255, 255, 255), self.input_box, border_radius=5)
        display_text = self.username if self.username else "Nhập username..."
        text_color = (0, 0, 0) if self.username else (150, 150, 150)
        txt_surf = self.font.render(display_text, True, text_color)
        screen.blit(txt_surf, (self.input_box.x + 10, self.input_box.y + 8))

        # Nút Vào sảnh
        btn_color = (100, 100, 100) if self.is_logged_in else (59, 130, 246)
        pygame.draw.rect(screen, btn_color, self.join_btn, border_radius=5)
        btn_label = "Đã vào" if self.is_logged_in else "Vào sảnh"
        btn_surf = self.font.render(btn_label, True, (255, 255, 255))
        screen.blit(btn_surf, btn_surf.get_rect(center=self.join_btn.center))

        # Dòng thông báo bên cạnh nút
        msg_surf = self.font.render(self.message, True, (250, 204, 21))
        screen.blit(msg_surf, (510, 108))

        # --- PHẦN 2: DANH SÁCH NGƯỜI CHƠI ONLINE ---
        list_title = self.font.render(f"Người chơi online ({len(self.players)}):", True, (255, 255, 255))
        screen.blit(list_title, (50, 170))

        self.challenge_buttons.clear()
        y = 210
        for p in self.players:
            row_rect = pygame.Rect(50, y, 700, 45)
            pygame.draw.rect(screen, (45, 52, 68), row_rect, border_radius=6)

            status_text = "Sẵn sàng" if p["status"] == "idle" else "Đang đấu"
            info = self.font.render(f"{p['name']}  -  [{status_text}]", True, (255, 255, 255))
            screen.blit(info, (70, y + 10))

            # Hiện nút Thách đấu nếu người đó đang rảnh và không phải chính mình
            if p["status"] == "idle" and p["name"] != self.username:
                btn = pygame.Rect(625, y + 7, 110, 31)
                pygame.draw.rect(screen, (34, 197, 94), btn, border_radius=5)
                b_txt = self.font.render("Thách đấu", True, (255, 255, 255))
                screen.blit(b_txt, b_txt.get_rect(center=btn.center))
                self.challenge_buttons.append((btn, p["name"]))

            y += 55


