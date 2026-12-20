import pygame


class LobbyScene:
    def __init__(self, width=800, height=600):
        self.width = width
        self.height = height
        self.font = pygame.font.SysFont("arial", 20)
        self.title_font = pygame.font.SysFont("arial", 28, bold=True)

        self.username = ""
        self.is_logged_in = False
        self.message = "Nhập tên của bạn rồi bấm Vào sảnh"

        self.players = []
        self.challenge_buttons = []

        self.input_box = pygame.Rect(50, 100, 300, 40)
        self.join_btn = pygame.Rect(370, 100, 120, 40)

        self.on_login = None
        self.on_challenge = None
        self.on_login = None
        self.on_challenge = None
        self.on_challenge_res = None

        # Trạng thái popup lời mời thách đấu
        self.inviter = None
        self.popup_box = pygame.Rect(
            (self.width - 420) // 2, (self.height - 220) // 2, 420, 220
        )
        self.accept_btn = pygame.Rect(
            self.popup_box.x + 55, self.popup_box.y + 145, 140, 44
        )
        self.decline_btn = pygame.Rect(
            self.popup_box.x + 225, self.popup_box.y + 145, 140, 44
        )

        pygame.key.start_text_input()

        pygame.key.start_text_input()

    def set_players(self, players):
        self.players = players

    def set_logged_in(self, username):
        def set_invite(self, inviter_name):
        self.inviter = inviter_name
        if inviter_name:
            self.message = f"{inviter_name} đang mời bạn thách đấu!"
        self.username = username
        self.is_logged_in = True
        self.message = f"Xin chào, {username}!"

    def handle_event(self, event):
        # Đang hiện popup thách đấu thì chỉ nhận click Chấp nhận / Từ chối
        if self.inviter:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.accept_btn.collidepoint(event.pos):
                    inviter = self.inviter
                    self.inviter = None
                    self.message = f"Đã chấp nhận đấu với {inviter}..."
                    if self.on_challenge_res:
                        self.on_challenge_res(inviter, True)
                elif self.decline_btn.collidepoint(event.pos):
                    inviter = self.inviter
                    self.inviter = None
                    self.message = f"Đã từ chối lời mời của {inviter}."
                    if self.on_challenge_res:
                        self.on_challenge_res(inviter, False)
            return

        if event.type == pygame.TEXTINPUT and not self.is_logged_in:handle_event(self, event):
        if event.type == pygame.TEXTINPUT and not self.is_logged_in:
            if len(self.username) < 15:
                self.username += event.text

        elif event.type == pygame.KEYDOWN and not self.is_logged_in:
            if event.key == pygame.K_BACKSPACE:
                self.username = self.username[:-1]
            elif event.key == pygame.K_RETURN:
                self._submit_login()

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

        title = self.title_font.render("SẢNH CHỜ CARO ONLINE", True, (255, 255, 255))
        screen.blit(title, (50, 30))

        pygame.draw.rect(screen, (255, 255, 255), self.input_box, border_radius=5)
        display_text = self.username if self.username else "Nhập username..."
        text_color = (0, 0, 0) if self.username else (150, 150, 150)
        txt_surf = self.font.render(display_text, True, text_color)
        screen.blit(txt_surf, (self.input_box.x + 10, self.input_box.y + 8))

        btn_color = (100, 100, 100) if self.is_logged_in else (59, 130, 246)
        pygame.draw.rect(screen, btn_color, self.join_btn, border_radius=5)
        btn_label = "Đã vào" if self.is_logged_in else "Vào sảnh"
        btn_surf = self.font.render(btn_label, True, (255, 255, 255))
        screen.blit(btn_surf, btn_surf.get_rect(center=self.join_btn.center))

        msg_surf = self.font.render(self.message, True, (250, 204, 21))
        screen.blit(msg_surf, (510, 108))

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

            if p["status"] == "idle" and p["name"] != self.username:
                btn = pygame.Rect(625, y + 7, 110, 31)
                pygame.draw.rect(screen, (34, 197, 94), btn, border_radius=5)
                b_txt = self.font.render("Thách đấu", True, (255, 255, 255))
                screen.blit(b_txt, b_txt.get_rect(center=btn.center))
                self.challenge_buttons.append((btn, p["name"]))

            y += 55
            if self.inviter:
            overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 160))
            screen.blit(overlay, (0, 0))

            pygame.draw.rect(screen, (42, 48, 62), self.popup_box, border_radius=10)
            pygame.draw.rect(screen, (59, 130, 246), self.popup_box, width=2, border_radius=10)

            p_title = self.title_font.render("LỜI MỜI THÁCH ĐẤU", True, (255, 255, 255))
            screen.blit(p_title, p_title.get_rect(center=(self.popup_box.centerx, 235)))

            p_msg = self.font.render(f"{self.inviter} muốn đấu Caro với bạn!", True, (220, 225, 235))
            screen.blit(p_msg, p_msg.get_rect(center=(self.popup_box.centerx, 275)))

            pygame.draw.rect(screen, (34, 197, 94), self.accept_btn, border_radius=6)
            acc_txt = self.font.render("Chấp nhận", True, (255, 255, 255))
            screen.blit(acc_txt, acc_txt.get_rect(center=self.accept_btn.center))

            pygame.draw.rect(screen, (239, 68, 68), self.decline_btn, border_radius=6)
            dec_txt = self.font.render("Từ chối", True, (255, 255, 255))
            screen.blit(dec_txt, dec_txt.get_rect(center=self.decline_btn.center))
