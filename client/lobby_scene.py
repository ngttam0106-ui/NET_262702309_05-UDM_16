import pygame


class LobbyScene:
    def __init__(self, width=800, height=600, on_start_game=None):
        self.width = width
        self.height = height
        self.on_start_game = on_start_game

        self.state = "LOGIN"
        self.username = ""
        self.input_text = ""
        self.status_msg = "Nhập tên để vào sảnh chờ"

        self.online_users = []
        self.incoming_invite = None
        self.invite_btns = []

        self.input_rect = pygame.Rect(width // 2 - 150, 240, 300, 42)
        self.login_btn = pygame.Rect(width // 2 - 80, 300, 160, 42)
        self.popup_box = pygame.Rect(width // 2 - 180, height // 2 - 90, 360, 180)
        self.accept_btn = pygame.Rect(width // 2 - 125, height // 2 + 20, 110, 38)
        self.decline_btn = pygame.Rect(width // 2 + 15, height // 2 + 20, 110, 38)

        if not pygame.font.get_init():
            pygame.font.init()
        self.font_title = pygame.font.SysFont("arial,dejavusans", 24, bold=True)
        self.font_text = pygame.font.SysFont("arial,dejavusans", 16)
        self.font_small = pygame.font.SysFont("arial,dejavusans", 14)

    def handle_server_message(self, msg, network=None):
        msg_type = msg.get("type")

        if msg_type == "LOGIN_OK":
            self.username = msg.get("username", self.input_text.strip())
            self.state = "LOBBY"
            self.status_msg = "Vào sảnh thành công!"

        elif msg_type == "LOGIN_FAIL":
            self.status_msg = msg.get("reason", "Tên đã tồn tại, chọn tên khác!")

        elif msg_type == "ONLINE_LIST":
            self.online_users = msg.get("users", [])

        elif msg_type == "INVITE_RECEIVED":
            self.incoming_invite = msg.get("from")

        elif msg_type == "INVITE_DECLINED":
            self.status_msg = f"{msg.get('from', 'Đối thủ')} đã từ chối."

        elif msg_type == "START_GAME":
            self.incoming_invite = None
            if self.on_start_game:
                self.on_start_game(msg)
            return {"action": "START_GAME", "data": msg}

        return None

    def handle_event(self, event, network):
        if self.state == "LOGIN":
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.login_btn.collidepoint(event.pos):
                    self._send_login(network)

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_RETURN:
                    self._send_login(network)
                elif event.key == pygame.K_BACKSPACE:
                    self.input_text = self.input_text[:-1]
                elif len(self.input_text) < 18 and event.unicode.isprintable():
                    self.input_text += event.unicode

        elif self.state == "LOBBY":
            if self.incoming_invite:
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self.accept_btn.collidepoint(event.pos):
                        network.send_invite_response(self.incoming_invite, True)
                        self.incoming_invite = None
                        self.status_msg = "Đang vào bàn cờ..."
                    elif self.decline_btn.collidepoint(event.pos):
                        network.send_invite_response(self.incoming_invite, False)
                        self.incoming_invite = None
                        self.status_msg = "Đã từ chối lời mời."
                return

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for rect, target in self.invite_btns:
                    if rect.collidepoint(event.pos):
                        network.send_invite(target)
                        self.status_msg = f"Đã gửi lời mời tới {target}"
                        break

    def _send_login(self, network):
        name = self.input_text.strip()
        if not name:
            self.status_msg = "Không được để trống username!"
            return
        network.send_login(name)
        self.status_msg = "Đang đăng nhập..."

    def draw(self, screen):
        screen.fill((30, 35, 48))
        if self.state == "LOGIN":
            self._draw_login(screen)
        else:
            self._draw_lobby(screen)
            if self.incoming_invite:
                self._draw_popup(screen)

    def _draw_login(self, screen):
        title = self.font_title.render("GAME CARO ONLINE", True, (255, 255, 255))
        screen.blit(title, (self.width // 2 - title.get_width() // 2, 160))

        pygame.draw.rect(screen, (20, 24, 34), self.input_rect, border_radius=6)
        pygame.draw.rect(screen, (70, 130, 240), self.input_rect, 2, border_radius=6)
        txt = self.input_text if self.input_text else "Nhập username..."
        color = (255, 255, 255) if self.input_text else (130, 140, 155)
        surf = self.font_text.render(txt, True, color)
        screen.blit(surf, (self.input_rect.x + 12, self.input_rect.y + 10))

        pygame.draw.rect(screen, (59, 130, 246), self.login_btn, border_radius=6)
        btn_txt = self.font_text.render("Vào sảnh", True, (255, 255, 255))
        screen.blit(btn_txt, (self.login_btn.centerx - btn_txt.get_width() // 2,
                              self.login_btn.centery - btn_txt.get_height() // 2))

        st_surf = self.font_small.render(self.status_msg, True, (200, 210, 225))
        screen.blit(st_surf, (self.width // 2 - st_surf.get_width() // 2, 365))

    def _draw_lobby(self, screen):
        self.invite_btns = []

        header = self.font_title.render(f"Sảnh chờ - {self.username}", True, (255, 255, 255))
        screen.blit(header, (40, 30))

        st_surf = self.font_small.render(self.status_msg, True, (120, 220, 150))
        screen.blit(st_surf, (40, 68))

        y = 120
        for user in self.online_users:
            if isinstance(user, dict):
                name = user.get("username", "")
                status = user.get("status", "IDLE")
            else:
                name = str(user)
                status = "IDLE"

            row = pygame.Rect(40, y, self.width - 80, 44)
            pygame.draw.rect(screen, (45, 52, 70), row, border_radius=6)

            label = f"{name} (Bạn)" if name == self.username else name
            txt = self.font_text.render(label, True, (255, 255, 255))
            screen.blit(txt, (row.x + 15, row.y + 11))

            if name != self.username and status == "IDLE":
                btn = pygame.Rect(row.right - 115, row.y + 7, 100, 30)
                pygame.draw.rect(screen, (34, 197, 94), btn, border_radius=5)
                b_txt = self.font_small.render("Mời đấu", True, (255, 255, 255))
                screen.blit(b_txt, (btn.centerx - b_txt.get_width() // 2,
                                    btn.centery - b_txt.get_height() // 2))
                self.invite_btns.append((btn, name))

            y += 54

    def _draw_popup(self, screen):
        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        screen.blit(overlay, (0, 0))

        pygame.draw.rect(screen, (40, 46, 64), self.popup_box, border_radius=10)
        pygame.draw.rect(screen, (245, 158, 11), self.popup_box, 2, border_radius=10)

        title = self.font_text.render("LỜI MỜI THÁCH ĐẤU", True, (245, 158, 11))
        screen.blit(title, (self.popup_box.centerx - title.get_width() // 2, self.popup_box.y + 25))

        msg = self.font_text.render(f"{self.incoming_invite} mời bạn chơi Caro!", True, (255, 255, 255))
        screen.blit(msg, (self.popup_box.centerx - msg.get_width() // 2, self.popup_box.y + 65))

        pygame.draw.rect(screen, (34, 197, 94), self.accept_btn, border_radius=6)
        acc = self.font_small.render("Chấp nhận", True, (255, 255, 255))
        screen.blit(acc, (self.accept_btn.centerx - acc.get_width() // 2,
                          self.accept_btn.centery - acc.get_height() // 2))

        pygame.draw.rect(screen, (239, 68, 68), self.decline_btn, border_radius=6)
        dec = self.font_small.render("Từ chối", True, (255, 255, 255))
        screen.blit(dec, (self.decline_btn.centerx - dec.get_width() // 2,
                          self.decline_btn.centery - dec.get_height() // 2))


if __name__ == "__main__":
    class FakeNetwork:
        def __init__(self, scene):
            self.scene = scene

        def send_login(self, name):
            if name.lower() == "tam":
                self.scene.handle_server_message({"type": "LOGIN_FAIL"})
            else:
                self.scene.handle_server_message({"type": "LOGIN_OK", "username": name})
                self.scene.handle_server_message({
                    "type": "ONLINE_LIST",
                    "users": [name, "Tam", "Nhi"],
                })

        def send_invite(self, target):
            print("Gửi lời mời tới:", target)

        def send_invite_response(self, from_user, accepted):
            if accepted:
                self.scene.handle_server_message({
                    "type": "START_GAME",
                    "room_id": "R1",
                    "p1": from_user,
                    "p2": self.scene.username,
                })

    pygame.init()
    screen = pygame.display.set_mode((800, 600))
    pygame.display.set_caption("Test LobbyScene (Bấm F2 để giả lập lời mời)")
    clock = pygame.time.Clock()

    game_data = None

    def chuyen_sang_game(data):
        global game_data
        game_data = data

    lobby = LobbyScene(800, 600, on_start_game=chuyen_sang_game)
    net = FakeNetwork(lobby)
    font_game = pygame.font.SysFont("arial,dejavusans", 22, bold=True)

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif game_data is None:
                if event.type == pygame.KEYDOWN and event.key == pygame.K_F2 and lobby.state == "LOBBY":
                    lobby.handle_server_message({"type": "INVITE_RECEIVED", "from": "Nhi"})
                else:
                    lobby.handle_event(event, net)

        if game_data is not None:
            screen.fill((25, 30, 42))
            info = font_game.render(
                f"Đã vào GameScene: {game_data['p1']} vs {game_data['p2']}",
                True,
                (120, 220, 150),
            )
            screen.blit(info, (200, 280))
        else:
            lobby.draw(screen)

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
