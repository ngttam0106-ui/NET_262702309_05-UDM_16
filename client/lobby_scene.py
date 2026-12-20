import unicodedata
import pygame
from client.scene_base import BaseScene
from common.constants import MsgType
from common.packet import Packet


def strip_vn(text: str | None) -> str:
    """Chuyen chuoi tieng Viet co dau sang khong dau de tranh loi font."""
    if text is None:
        return ""
    text = str(text).replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


class LobbyScene(BaseScene):
    def __init__(self, app):
        super().__init__(app)
        self.width, self.height = app.screen.get_size()
        self.font = pygame.font.SysFont("arial", 20)
        self.small_font = pygame.font.SysFont("arial", 16)
        self.title_font = pygame.font.SysFont("arial", 28, bold=True)

        self.username = ""
        self.is_logged_in = False
        self.message = "Nhap ten cua ban roi bam Vao sanh"

        self.players: list[dict] = []
        self.challenge_buttons: list[tuple[pygame.Rect, str]] = []
        self.active_rooms: list[dict] = []
        self.watch_buttons: list[tuple[pygame.Rect, str]] = []

        self.input_box = pygame.Rect(50, 95, 300, 40)
        self.join_btn = pygame.Rect(370, 95, 130, 40)

        # Trang thai popup loi moi thach dau
        self.inviter: str | None = None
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

    def handle_event(self, event: pygame.event.Event) -> None:
        # Dang hien popup thach dau thi chi nhan click Chap nhan / Tu choi
        if self.inviter:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.accept_btn.collidepoint(event.pos):
                    inviter = self.inviter
                    self.inviter = None
                    self.app.network.send(
                        Packet(
                            MsgType.CHALLENGE_RES,
                            {"from_user": inviter, "accepted": True},
                        )
                    )
                    self.message = f"Da chap nhan dau voi {strip_vn(inviter)}..."
                elif self.decline_btn.collidepoint(event.pos):
                    inviter = self.inviter
                    self.inviter = None
                    self.app.network.send(
                        Packet(
                            MsgType.CHALLENGE_RES,
                            {"from_user": inviter, "accepted": False},
                        )
                    )
                    self.message = f"Da tu choi loi moi cua {strip_vn(inviter)}."
            return

        if event.type == pygame.TEXTINPUT and not self.is_logged_in:
            clean_text = strip_vn(event.text)
            if len(self.username) < 20:
                self.username = (self.username + clean_text)[:20]

        elif event.type == pygame.KEYDOWN and not self.is_logged_in:
            if event.key == pygame.K_BACKSPACE:
                self.username = self.username[:-1]
            elif event.key == pygame.K_RETURN:
                self._submit_login()

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.join_btn.collidepoint(event.pos) and not self.is_logged_in:
                self._submit_login()
                return

            for btn_rect, target_name in self.challenge_buttons:
                if btn_rect.collidepoint(event.pos):
                    if not self.is_logged_in:
                        self.message = "Ban can dang nhap truoc!"
                    else:
                        self.app.network.send(
                            Packet(MsgType.CHALLENGE_REQ, {"to_user": target_name})
                        )
                        self.message = f"Da gui loi moi toi {strip_vn(target_name)}!"
                    return

            for btn_rect, room_id in self.watch_buttons:
                if btn_rect.collidepoint(event.pos) and self.is_logged_in:
                    self.app.network.send(
                        Packet(MsgType.SPECTATE_JOIN, {"room_id": room_id})
                    )
                    self.message = "Dang vao xem tran..."
                    return

    def _submit_login(self) -> None:
        name = self.username.strip()
        if len(name) < 2:
            self.message = "Ten phai co it nhat 2 ky tu!"
            return
        if not self.app.network.connected and not self.app.network.connect():
            self.message = "Khong ket noi duoc toi Server!"
            return
        self.app.network.send(Packet(MsgType.LOGIN, {"username": name}))
        self.message = "Dang dang nhap..."

    def handle_packet(self, packet: Packet) -> None:
        t = packet.type
        data = packet.data if isinstance(packet.data, dict) else {}

        if t == MsgType.LOGIN_OK:
            self.username = data.get("username") or self.username.strip()
            self.is_logged_in = True
            self.inviter = None
            self.message = f"Xin chao, {strip_vn(self.username)}!"
            pygame.key.stop_text_input()
        elif t == MsgType.ERROR:
            self.message = strip_vn(data.get("msg") or "Co loi xay ra tu Server.")
        elif t == MsgType.ONLINE_LIST:
            raw_users = data.get("users") or []
            self.players = [
                u if isinstance(u, dict) else {"username": str(u), "status": "Ranh"}
                for u in raw_users
            ]
        elif t == MsgType.ROOM_LIST:
            raw_rooms = data.get("rooms") or []
            self.active_rooms = [r for r in raw_rooms if isinstance(r, dict)]
        elif t == MsgType.CHALLENGE_REQ:
            sender = data.get("from_user")
            if not sender or not self.is_logged_in or sender == self.username:
                return
            # Dang mo popup cua nguoi khac thi tu dong tu choi loi moi moi den
            if self.inviter and self.inviter != sender:
                self.app.network.send(
                    Packet(
                        MsgType.CHALLENGE_RES,
                        {"from_user": sender, "accepted": False},
                    )
                )
                return
            self.inviter = sender
            self.message = f"{strip_vn(self.inviter)} dang moi ban thach dau!"
        elif t == MsgType.CHALLENGE_RES:
            other = strip_vn(data.get("from_user") or "Doi thu")
            if data.get("accepted") is True:
                self.message = f"{other} da chap nhan! Dang vao van..."
            else:
                self.message = f"{other} da tu choi loi moi thach dau."
        elif t == MsgType.GAME_START:
            # Import trong ham de tranh circular import voi client.game_scene
            from client.game_scene import GameScene

            self.inviter = None
            pygame.key.stop_text_input()
            self.app.change_scene(GameScene(self.app, data))
        elif t == MsgType.FULL_STATE_SYNC:
            from client.game_scene import GameScene

            self.inviter = None
            pygame.key.stop_text_input()
            is_spec = data.get("is_spectator", True)
            scene = GameScene(self.app, {**data, "is_spectator": is_spec})
            board_data = data.get("board") or data.get("grid")
            if isinstance(board_data, list):
                scene.grid = [row[:] for row in board_data]
            scene.turn = data.get("current_turn") or data.get("turn") or "X"
            self.app.change_scene(scene)

    def update(self, dt: float) -> None:
        pass

    def draw(self, screen: pygame.Surface) -> None:
        self.width, self.height = screen.get_size()
        screen.fill((30, 34, 45))

        title = self.title_font.render("SANH CHO CARO ONLINE", True, (255, 255, 255))
        screen.blit(title, (50, 30))

        pygame.draw.rect(screen, (255, 255, 255), self.input_box, border_radius=5)
        display_text = strip_vn(self.username) if self.username else "Nhap username..."
        text_color = (0, 0, 0) if self.username else (150, 150, 150)
        txt_surf = self.font.render(display_text, True, text_color)
        screen.blit(txt_surf, (self.input_box.x + 10, self.input_box.y + 9))

        btn_color = (100, 100, 100) if self.is_logged_in else (59, 130, 246)
        pygame.draw.rect(screen, btn_color, self.join_btn, border_radius=5)
        btn_label = "Da vao" if self.is_logged_in else "Vao sanh"
        btn_surf = self.font.render(btn_label, True, (255, 255, 255))
        screen.blit(btn_surf, btn_surf.get_rect(center=self.join_btn.center))

        msg_surf = self.font.render(strip_vn(self.message), True, (250, 204, 21))
        screen.blit(msg_surf, (50, 148))

        list_title = self.font.render(
            f"Nguoi choi online ({len(self.players)}):", True, (255, 255, 255)
        )
        screen.blit(list_title, (50, 190))

        self.challenge_buttons.clear()
        y = 228
        for p in self.players:
            uname = p.get("username") or ""
            status_raw = p.get("status") or "Ranh"
            status_display = strip_vn(status_raw)

            row_rect = pygame.Rect(50, y, self.width - 100, 45)
            pygame.draw.rect(screen, (45, 52, 68), row_rect, border_radius=6)

            info = self.font.render(
                f"{strip_vn(uname)}  -  [{status_display}]", True, (255, 255, 255)
            )
            screen.blit(info, (70, y + 11))

            if (
                self.is_logged_in
                and status_display.lower() == "ranh"
                and uname != self.username
            ):
                btn = pygame.Rect(row_rect.right - 125, y + 7, 110, 31)
                pygame.draw.rect(screen, (34, 197, 94), btn, border_radius=5)
                b_txt = self.font.render("Thach dau", True, (255, 255, 255))
                screen.blit(b_txt, b_txt.get_rect(center=btn.center))
                self.challenge_buttons.append((btn, uname))

            y += 55
            if y > self.height - 50:
                break

        y += 20
        rooms_title = self.font.render("Phong dang dau:", True, (255, 255, 255))
        screen.blit(rooms_title, (50, y))
        self.watch_buttons.clear()
        y += 35
        for room in self.active_rooms:
            if y > self.height - 50:
                break
            room_id = room.get("room_id") or ""
            players = f"{strip_vn(room.get('player_x') or '')} vs {strip_vn(room.get('player_o') or '')}"
            screen.blit(self.font.render(players, True, (255, 255, 255)), (50, y + 5))
            if self.is_logged_in:
                button = pygame.Rect(self.width - 175, y, 125, 32)
                pygame.draw.rect(screen, (59, 130, 246), button, border_radius=5)
                label = self.font.render("Xem tran", True, (255, 255, 255))
                screen.blit(label, label.get_rect(center=button.center))
                self.watch_buttons.append((button, room_id))
            y += 40

        # Ve popup BEN NGOAI vong lap for
        if self.inviter:
            overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 160))
            screen.blit(overlay, (0, 0))

            pygame.draw.rect(screen, (42, 48, 62), self.popup_box, border_radius=10)
            pygame.draw.rect(
                screen, (59, 130, 246), self.popup_box, width=2, border_radius=10
            )

            p_title = self.title_font.render(
                "LOI MOI THACH DAU", True, (255, 255, 255)
            )
            screen.blit(
                p_title,
                p_title.get_rect(center=(self.popup_box.centerx, self.popup_box.y + 50)),
            )

            msg_text = f"{strip_vn(self.inviter)} muon dau Caro voi ban!"
            p_msg = self.font.render(msg_text, True, (220, 225, 235))
            if p_msg.get_width() > self.popup_box.width - 36:
                p_msg = self.small_font.render(msg_text, True, (220, 225, 235))
            screen.blit(
                p_msg,
                p_msg.get_rect(center=(self.popup_box.centerx, self.popup_box.y + 98)),
            )

            pygame.draw.rect(screen, (34, 197, 94), self.accept_btn, border_radius=6)
            acc_txt = self.font.render("Chap nhan", True, (255, 255, 255))
            screen.blit(acc_txt, acc_txt.get_rect(center=self.accept_btn.center))

            pygame.draw.rect(screen, (239, 68, 68), self.decline_btn, border_radius=6)
            dec_txt = self.font.render("Tu choi", True, (255, 255, 255))
            screen.blit(dec_txt, dec_txt.get_rect(center=self.decline_btn.center))
