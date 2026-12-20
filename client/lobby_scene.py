from __future__ import annotations

import unicodedata
import pygame
from client.scene_base import BaseScene
from common.constants import BOARD_SIZE, MsgType
from common.packet import Packet

FREE_STATUSES = {"ranh", "idle", "online", "free", "available"}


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

        self.username: str = ""
        self.is_logged_in: bool = False
        self.is_logging_in: bool = False
        self.message: str = "Nhap ten cua ban roi bam Vao sanh"

        self.players: list[dict] = []
        self.challenge_buttons: list[tuple[pygame.Rect, str]] = []
        self.active_rooms: list[dict] = []
        self.watch_buttons: list[tuple[pygame.Rect, str]] = []

        self._was_connected: bool = bool(getattr(app.network, "connected", False))
        self._overlay_cache: pygame.Surface | None = None
        self._overlay_size: tuple[int, int] = (0, 0)

        self.input_box = pygame.Rect(50, 95, 300, 40)
        self.join_btn = pygame.Rect(370, 95, 130, 40)

        # Trang thai popup loi moi thach dau
        self.inviter: str | None = None
        self.popup_box = pygame.Rect(0, 0, 420, 220)
        self.accept_btn = pygame.Rect(0, 0, 140, 44)
        self.decline_btn = pygame.Rect(0, 0, 140, 44)
        self._update_popup_layout(self.width, self.height)

        pygame.key.start_text_input()

    def _update_popup_layout(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        pw = min(420, max(320, width - 40))
        ph = 220
        self.popup_box = pygame.Rect((width - pw) // 2, (height - ph) // 2, pw, ph)
        btn_w = min(140, (pw - 60) // 2)
        gap = min(30, max(12, pw - 2 * btn_w - 80))
        start_x = self.popup_box.centerx - btn_w - gap // 2
        btn_y = self.popup_box.y + 145
        self.accept_btn = pygame.Rect(start_x, btn_y, btn_w, 44)
        self.decline_btn = pygame.Rect(start_x + btn_w + gap, btn_y, btn_w, 44)

    def _render_fit(
        self, text: str, color: tuple[int, int, int], max_width: int
    ) -> pygame.Surface:
        surf = self.font.render(text, True, color)
        if surf.get_width() <= max_width:
            return surf
        surf = self.small_font.render(text, True, color)
        if surf.get_width() <= max_width:
            return surf
        trimmed = text
        while trimmed and self.small_font.size(trimmed + "...")[0] > max_width:
            trimmed = trimmed[:-1]
        return self.small_font.render(trimmed + "...", True, color)

    def _handle_disconnect(self, msg: str) -> None:
        self._was_connected = False
        self.is_logged_in = False
        self.is_logging_in = False
        self.inviter = None
        self.players.clear()
        self.challenge_buttons.clear()
        self.active_rooms.clear()
        self.watch_buttons.clear()
        self.message = msg
        pygame.key.start_text_input()

    def _send_packet(self, packet: Packet) -> bool:
        self.app.network.send(packet)
        if not getattr(self.app.network, "connected", False):
            self._handle_disconnect("Mat ket noi toi Server! Vui long thu lai.")
            return False
        return True

    def _respond_challenge(self, inviter: str, accepted: bool) -> None:
        if self._send_packet(
            Packet(
                MsgType.CHALLENGE_RES,
                {"from_user": inviter, "accepted": accepted},
            )
        ):
            if accepted:
                self.message = f"Da chap nhan dau voi {strip_vn(inviter)}..."
            else:
                self.message = f"Da tu choi loi moi cua {strip_vn(inviter)}."

    def handle_event(self, event: pygame.event.Event) -> None:
        # Dang hien popup thach dau thi chi nhan Chap nhan / Tu choi (hoac ESC = Tu choi)
        if self.inviter:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.accept_btn.collidepoint(event.pos):
                    inviter = self.inviter
                    self.inviter = None
                    self._respond_challenge(inviter, True)
                elif self.decline_btn.collidepoint(event.pos):
                    inviter = self.inviter
                    self.inviter = None
                    self._respond_challenge(inviter, False)
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                inviter = self.inviter
                self.inviter = None
                self._respond_challenge(inviter, False)
            return

        if (
            event.type == pygame.TEXTINPUT
            and not self.is_logged_in
            and not self.is_logging_in
        ):
            clean_text = "".join(ch for ch in strip_vn(event.text) if ch.isprintable())
            if clean_text and len(self.username) < 20:
                self.username = (self.username + clean_text)[:20]

        elif (
            event.type == pygame.KEYDOWN
            and not self.is_logged_in
            and not self.is_logging_in
        ):
            if event.key == pygame.K_BACKSPACE:
                self.username = self.username[:-1]
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._submit_login()

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if (
                self.join_btn.collidepoint(event.pos)
                and not self.is_logged_in
                and not self.is_logging_in
            ):
                self._submit_login()
                return

            for btn_rect, target_name in self.challenge_buttons:
                if btn_rect.collidepoint(event.pos):
                    if not self.is_logged_in:
                        self.message = "Ban can dang nhap truoc!"
                    elif self._send_packet(
                        Packet(MsgType.CHALLENGE_REQ, {"to_user": target_name})
                    ):
                        self.message = f"Da gui loi moi toi {strip_vn(target_name)}!"
                    return

            for btn_rect, room_id in self.watch_buttons:
                if btn_rect.collidepoint(event.pos) and self.is_logged_in:
                    if self._send_packet(
                        Packet(MsgType.SPECTATE_JOIN, {"room_id": room_id})
                    ):
                        self.message = "Dang vao xem tran..."
                    return

    def _submit_login(self) -> None:
        name = self.username.strip()
        if len(name) < 2 or len(name) > 20:
            self.message = "Ten phai co tu 2 den 20 ky tu!"
            return
        if not self.app.network.connected and not self.app.network.connect():
            self.message = "Khong ket noi duoc toi Server!"
            return
        self._was_connected = True
        self.username = name
        self.is_logging_in = True
        if self._send_packet(Packet(MsgType.LOGIN, {"username": name})):
            self.message = "Dang dang nhap..."

    def handle_packet(self, packet: Packet) -> None:
        t = packet.type
        data = packet.data if isinstance(packet.data, dict) else {}

        if t == MsgType.LOGIN_OK:
            self.username = str(data.get("username") or self.username.strip())
            self.is_logged_in = True
            self.is_logging_in = False
            self.inviter = None
            self.message = f"Xin chao, {strip_vn(self.username)}!"
            pygame.key.stop_text_input()
        elif t == MsgType.ERROR:
            self.is_logging_in = False
            self.message = strip_vn(data.get("msg") or "Co loi xay ra tu Server.")
        elif t == MsgType.ONLINE_LIST:
            raw_users = data.get("users")
            if not isinstance(raw_users, list):
                raw_users = []
            parsed_users: list[dict] = []
            for u in raw_users:
                if isinstance(u, dict):
                    uname = str(u.get("username") or u.get("name") or "").strip()
                    status = u.get("status")
                    status_str = (
                        "Ranh"
                        if status is None or str(status).strip() == ""
                        else str(status)
                    )
                    if uname:
                        parsed_users.append({"username": uname, "status": status_str})
                elif u is not None:
                    uname = str(u).strip()
                    if uname:
                        parsed_users.append({"username": uname, "status": "Ranh"})
            self.players = parsed_users
        elif t == MsgType.ROOM_LIST:
            raw_rooms = data.get("rooms")
            if not isinstance(raw_rooms, list):
                raw_rooms = []
            self.active_rooms = [r for r in raw_rooms if isinstance(r, dict)]
        elif t == MsgType.CHALLENGE_REQ:
            sender = str(data.get("from_user") or "").strip()
            if not sender or not self.is_logged_in or sender == self.username:
                return
            # Dang mo popup cua nguoi khac thi tu dong tu choi loi moi moi den
            if self.inviter and self.inviter != sender:
                self._send_packet(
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
            self.is_logging_in = False
            pygame.key.stop_text_input()
            self.app.change_scene(GameScene(self.app, data))
        elif t == MsgType.FULL_STATE_SYNC:
            from client.game_scene import GameScene

            self.inviter = None
            self.is_logging_in = False
            pygame.key.stop_text_input()
            is_spec = data.get("is_spectator", True)
            scene = GameScene(self.app, {**data, "is_spectator": is_spec})
            board_data = data.get("board")
            if not isinstance(board_data, list):
                board_data = data.get("grid")
            if (
                isinstance(board_data, list)
                and len(board_data) == BOARD_SIZE
                and all(
                    isinstance(row, list) and len(row) == BOARD_SIZE
                    for row in board_data
                )
            ):
                scene.grid = [row[:] for row in board_data]
            scene.turn = data.get("current_turn") or data.get("turn") or "X"
            self.app.change_scene(scene)

    def update(self, dt: float) -> None:
        connected = bool(getattr(self.app.network, "connected", False))
        if connected:
            self._was_connected = True
        elif self._was_connected:
            self._handle_disconnect("Mat ket noi toi Server! Vui long dang nhap lai.")

    def draw(self, screen: pygame.Surface) -> None:
        w, h = screen.get_size()
        if (w, h) != (self.width, self.height):
            self._update_popup_layout(w, h)

        screen.fill((30, 34, 45))

        title = self.title_font.render("SANH CHO CARO ONLINE", True, (255, 255, 255))
        screen.blit(title, (50, 30))

        # O nhap username (clip de khong tran chu)
        pygame.draw.rect(screen, (255, 255, 255), self.input_box, border_radius=5)
        text_area = self.input_box.inflate(-16, -6)
        screen.set_clip(text_area)
        display_text = strip_vn(self.username) if self.username else "Nhap username..."
        text_color = (0, 0, 0) if self.username else (150, 150, 150)
        txt_surf = self.font.render(display_text, True, text_color)
        tx = text_area.x + 2
        if self.username and txt_surf.get_width() > text_area.width - 4:
            tx = text_area.right - txt_surf.get_width() - 2
        screen.blit(txt_surf, (tx, self.input_box.y + 9))
        screen.set_clip(None)

        # Nut Vao sanh
        if self.is_logged_in:
            btn_color, btn_label = (100, 100, 100), "Da vao"
        elif self.is_logging_in:
            btn_color, btn_label = (100, 100, 100), "Dang vao..."
        else:
            btn_color, btn_label = (59, 130, 246), "Vao sanh"
        pygame.draw.rect(screen, btn_color, self.join_btn, border_radius=5)
        btn_surf = self.font.render(btn_label, True, (255, 255, 255))
        screen.blit(btn_surf, btn_surf.get_rect(center=self.join_btn.center))

        msg_surf = self._render_fit(strip_vn(self.message), (250, 204, 21), self.width - 100)
        screen.blit(msg_surf, (50, 148))

        list_title = self.font.render(
            f"Nguoi choi online ({len(self.players)}):", True, (255, 255, 255)
        )
        screen.blit(list_title, (50, 190))

        self.challenge_buttons.clear()
        y = 228
        # Chua khoang trong phia duoi cho muc "Phong dang dau:" neu co phong
        players_bottom = self.height - 155 if self.active_rooms else self.height - 50
        for p in self.players:
            if y + 45 > players_bottom:
                break
            uname = p.get("username") or ""
            status_display = strip_vn(p.get("status") or "Ranh")
            is_free = status_display.strip().lower() in FREE_STATUSES

            row_rect = pygame.Rect(50, y, self.width - 100, 45)
            pygame.draw.rect(screen, (45, 52, 68), row_rect, border_radius=6)

            show_btn = self.is_logged_in and is_free and uname != self.username
            max_info_w = row_rect.width - (165 if show_btn else 40)
            info = self._render_fit(
                f"{strip_vn(uname)}  -  [{status_display}]",
                (255, 255, 255),
                max_info_w,
            )
            screen.blit(info, (70, y + 11))

            if show_btn:
                btn = pygame.Rect(row_rect.right - 125, y + 7, 110, 31)
                pygame.draw.rect(screen, (34, 197, 94), btn, border_radius=5)
                b_txt = self.font.render("Thach dau", True, (255, 255, 255))
                screen.blit(b_txt, b_txt.get_rect(center=btn.center))
                self.challenge_buttons.append((btn, uname))

            y += 55

        self.watch_buttons.clear()
        if y + 55 <= self.height:
            y += 15
            rooms_title = self.font.render(
                f"Phong dang dau ({len(self.active_rooms)}):", True, (255, 255, 255)
            )
            screen.blit(rooms_title, (50, y))
            y += 35
            for room in self.active_rooms:
                if y + 32 > self.height - 15:
                    break
                room_id = str(room.get("room_id") or "")
                players_text = (
                    f"{strip_vn(room.get('player_x') or '')} vs "
                    f"{strip_vn(room.get('player_o') or '')}"
                )
                max_room_w = self.width - (245 if self.is_logged_in else 100)
                screen.blit(
                    self._render_fit(players_text, (255, 255, 255), max_room_w),
                    (50, y + 5),
                )
                if self.is_logged_in and room_id:
                    button = pygame.Rect(self.width - 175, y, 125, 32)
                    pygame.draw.rect(screen, (59, 130, 246), button, border_radius=5)
                    label = self.font.render("Xem tran", True, (255, 255, 255))
                    screen.blit(label, label.get_rect(center=button.center))
                    self.watch_buttons.append((button, room_id))
                y += 40

        # Ve popup BEN NGOAI vong lap for
        if self.inviter:
            if (
                self._overlay_cache is None
                or self._overlay_size != (self.width, self.height)
            ):
                self._overlay_cache = pygame.Surface(
                    (self.width, self.height), pygame.SRCALPHA
                )
                self._overlay_cache.fill((0, 0, 0, 160))
                self._overlay_size = (self.width, self.height)
            screen.blit(self._overlay_cache, (0, 0))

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
            p_msg = self._render_fit(
                msg_text, (220, 225, 235), self.popup_box.width - 36
            )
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
