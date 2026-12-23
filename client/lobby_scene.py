import unicodedata
import pygame
from client.scene_base import BaseScene
from common.constants import MsgType
from common.packet import Packet


TEXTINPUT_EVENT = getattr(pygame, "TEXTINPUT", None)


def strip_vn(text) -> str:
    s = str(text).replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", s)
    return "".join(
        ch for ch in normalized if unicodedata.category(ch) != "Mn" and ch.isprintable()
    )


def format_played_at(raw) -> str:
    s = str(raw or "").strip()
    if not s:
        return "-"
    if "T" in s:
        date_part, time_part = s.split("T", 1)
        parts = date_part.split("-")
        hhmm = time_part[:5]
        if len(parts) == 3:
            return f"{parts[2]}/{parts[1]} {hhmm}"
        return f"{date_part} {hhmm}"
    return strip_vn(s)


class LobbyScene(BaseScene):
    def __init__(self, app):
        super().__init__(app)
        self.width, self.height = app.screen.get_size()
        self.font = pygame.font.SysFont("arial,dejavusans", 19)
        self.font_small = pygame.font.SysFont("arial,dejavusans", 15)
        self.title_font = pygame.font.SysFont("arial,dejavusans", 26, bold=True)

        self.username = ""
        self.is_logged_in = False
        self.input_active = True
        self.message = "Nhap ten cua ban roi bam Vao sanh"
        self.active_tab = "ONLINE"

        self._textinput_active = False
        self._pending_keys: list[tuple[str, int]] = []

        self.players: list[dict] = []
        self.rooms: list[dict] = []
        self.history: list[dict] = []

        self.challenge_buttons: list[tuple[pygame.Rect, str]] = []
        self.spectate_buttons: list[tuple[pygame.Rect, str]] = []
        self.scroll_y = 0
        self.max_scroll = 0

        self.inviter: str | None = None
        self.input_box = pygame.Rect(40, 65, 290, 40)
        self.join_btn = pygame.Rect(342, 65, 125, 40)
        self.tab_rects: dict[str, pygame.Rect] = {}
        self.refresh_btn = pygame.Rect(0, 0, 100, 38)
        self.panel_rect = pygame.Rect(0, 0, 400, 300)
        self.popup_box = pygame.Rect(0, 0, 420, 220)
        self.accept_btn = pygame.Rect(0, 0, 140, 44)
        self.decline_btn = pygame.Rect(0, 0, 140, 44)
        self._update_layout()

        self._start_text_input()

    def _start_text_input(self) -> None:
        try:
            if hasattr(pygame.key, "start_text_input"):
                pygame.key.start_text_input()
            if hasattr(pygame.key, "set_text_input_rect"):
                pygame.key.set_text_input_rect(self.input_box)
        except Exception:
            pass

    def _stop_text_input(self) -> None:
        try:
            if hasattr(pygame.key, "stop_text_input"):
                pygame.key.stop_text_input()
        except Exception:
            pass

    def _update_layout(self) -> None:
        self.input_box = pygame.Rect(40, 65, 290, 40)
        self.join_btn = pygame.Rect(342, 65, 125, 40)

        self.tab_rects = {
            "ONLINE": pygame.Rect(40, 152, 175, 38),
            "ROOMS": pygame.Rect(225, 152, 190, 38),
            "HISTORY": pygame.Rect(425, 152, 125, 38),
        }
        refresh_x = max(560, self.width - 140)
        self.refresh_btn = pygame.Rect(refresh_x, 152, 100, 38)
        self.panel_rect = pygame.Rect(
            40, 200, max(200, self.width - 80), max(120, self.height - 224)
        )

        self.popup_box = pygame.Rect(
            (self.width - 420) // 2, (self.height - 220) // 2, 420, 220
        )
        self.accept_btn = pygame.Rect(
            self.popup_box.x + 55, self.popup_box.y + 145, 140, 44
        )
        self.decline_btn = pygame.Rect(
            self.popup_box.x + 225, self.popup_box.y + 145, 140, 44
        )

    def _request_history(self) -> None:
        if self.is_logged_in and self.app.network.connected:
            self.app.network.send(Packet(MsgType.HISTORY_REQ, {}))

    def _append_username(self, text: str) -> None:
        clean_text = strip_vn(text)
        if clean_text and len(self.username) < 20:
            self.username = (self.username + clean_text)[:20]

    def _flush_pending_keys(self, force: bool = False) -> None:
        if not self._pending_keys:
            return
        if self._textinput_active:
            self._pending_keys.clear()
            return
        now = pygame.time.get_ticks()
        remaining = []
        for ch, ts in self._pending_keys:
            if force or now - ts >= 50:
                self._append_username(ch)
            else:
                remaining.append((ch, ts))
        self._pending_keys = remaining

    def _fit_text(self, font: pygame.font.Font, text: str, max_width: int) -> str:
        if max_width <= 0:
            return ""
        if font.size(text)[0] <= max_width:
            return text
        ellipsis = "..."
        while text and font.size(text + ellipsis)[0] > max_width:
            text = text[:-1]
        return text + ellipsis

    def handle_event(self, event: pygame.event.Event) -> None:
        if self.inviter:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.accept_btn.collidepoint(event.pos):
                    self.app.network.send(
                        Packet(
                            MsgType.CHALLENGE_RES,
                            {"from_user": self.inviter, "accepted": True},
                        )
                    )
                    self.message = f"Da chap nhan dau voi {strip_vn(self.inviter)}..."
                    self.inviter = None
                elif self.decline_btn.collidepoint(event.pos):
                    self.app.network.send(
                        Packet(
                            MsgType.CHALLENGE_RES,
                            {"from_user": self.inviter, "accepted": False},
                        )
                    )
                    self.message = f"Da tu choi loi moi cua {strip_vn(self.inviter)}."
                    self.inviter = None
            return

        if event.type == pygame.MOUSEWHEEL:
            if self.panel_rect.collidepoint(pygame.mouse.get_pos()):
                self.scroll_y = max(
                    0, min(self.max_scroll, self.scroll_y - event.y * 36)
                )
            return

        if (
            TEXTINPUT_EVENT is not None
            and event.type == TEXTINPUT_EVENT
            and not self.is_logged_in
            and self.input_active
        ):
            self._textinput_active = True
            self._pending_keys.clear()
            self._append_username(event.text)

        elif event.type == pygame.KEYDOWN and not self.is_logged_in and self.input_active:
            if event.key == pygame.K_BACKSPACE:
                self._flush_pending_keys(force=True)
                self.username = self.username[:-1]
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._flush_pending_keys(force=True)
                self._submit_login()
            elif (
                not self._textinput_active
                and getattr(event, "unicode", "")
                and event.unicode.isprintable()
                and not (
                    getattr(event, "mod", 0)
                    & (pygame.KMOD_CTRL | pygame.KMOD_ALT | pygame.KMOD_META)
                )
            ):
                self._pending_keys.append((event.unicode, pygame.time.get_ticks()))

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if not self.is_logged_in:
                if self.input_box.collidepoint(pos):
                    self.input_active = True
                    self._start_text_input()
                    return
                if self.join_btn.collidepoint(pos):
                    self._submit_login()
                    return

            for tab_key, rect in self.tab_rects.items():
                if rect.collidepoint(pos):
                    if self.active_tab != tab_key:
                        self.active_tab = tab_key
                        self.scroll_y = 0
                        self.challenge_buttons.clear()
                        self.spectate_buttons.clear()
                        if tab_key == "HISTORY":
                            self._request_history()
                    return

            if (
                self.active_tab == "HISTORY"
                and self.refresh_btn.collidepoint(pos)
            ):
                if not self.is_logged_in:
                    self.message = "Ban can dang nhap truoc!"
                else:
                    self._request_history()
                    self.message = "Dang cap nhat lich su dau..."
                return

            if self.active_tab == "ONLINE":
                for btn_rect, target_name in self.challenge_buttons:
                    if btn_rect.collidepoint(pos):
                        if not self.is_logged_in:
                            self.message = "Ban can dang nhap truoc!"
                        else:
                            self.app.network.send(
                                Packet(MsgType.CHALLENGE_REQ, {"to_user": target_name})
                            )
                            self.message = (
                                f"Da gui loi moi toi {strip_vn(target_name)}!"
                            )
                        return

            elif self.active_tab == "ROOMS":
                for btn_rect, room_id in self.spectate_buttons:
                    if btn_rect.collidepoint(pos):
                        if not self.is_logged_in:
                            self.message = "Ban can dang nhap truoc khi xem tran!"
                        else:
                            self.app.network.send(
                                Packet(MsgType.SPECTATE_JOIN, {"room_id": room_id})
                            )
                            self.message = (
                                f"Dang vao xem phong {strip_vn(room_id)}..."
                            )
                        return

    def _submit_login(self) -> None:
        self._flush_pending_keys(force=True)
        name = self.username.strip()
        if len(name) < 2:
            self.message = "Ten phai co it nhat 2 ky tu!"
            return
        if not self.app.network.connected:
            try:
                res = self.app.network.connect()
            except Exception:
                res = False
            if not res and not self.app.network.connected:
                self.message = "Khong ket noi duoc toi Server!"
                return
        self.app.network.send(Packet(MsgType.LOGIN, {"username": name}))
        self.message = "Dang dang nhap..."

    def handle_packet(self, packet: Packet) -> None:
        t = packet.type
        data = packet.data

        if t == MsgType.LOGIN_OK:
            self._pending_keys.clear()
            self.username = data.get("username", self.username.strip())
            self.is_logged_in = True
            self.input_active = False
            self.message = f"Xin chao, {strip_vn(self.username)}!"
            self._stop_text_input()
            self._request_history()
        elif t == MsgType.ERROR:
            self.message = strip_vn(data.get("msg", "Co loi xay ra tu Server."))
            if not self.is_logged_in:
                self.input_active = True
                self._start_text_input()
        elif t == MsgType.ONLINE_LIST:
            raw_users = data.get("users", [])
            self.players = [
                u if isinstance(u, dict) else {"username": str(u), "status": "Rảnh"}
                for u in raw_users
            ]
            if self.inviter:
                inviter_info = next(
                    (p for p in self.players if p.get("username") == self.inviter),
                    None,
                )
                if (
                    inviter_info is None
                    or strip_vn(inviter_info.get("status", "")).lower() != "ranh"
                ):
                    self.message = (
                        f"Loi moi tu {strip_vn(self.inviter)} da het hieu luc."
                    )
                    self.inviter = None
        elif t == MsgType.ROOM_LIST:
            self.rooms = [
                r for r in data.get("rooms", []) if isinstance(r, dict)
            ]
        elif t == MsgType.HISTORY_RES:
            self.history = [
                m for m in data.get("matches", []) if isinstance(m, dict)
            ]
        elif t == MsgType.CHALLENGE_REQ:
            self.inviter = data.get("from_user")
            if self.inviter:
                self.message = f"{strip_vn(self.inviter)} dang moi ban thach dau!"
        elif t == MsgType.CHALLENGE_RES:
            if not data.get("accepted", False):
                other = strip_vn(data.get("from_user", "Doi thu"))
                self.message = f"{other} da tu choi loi moi thach dau."
        elif t in (MsgType.GAME_START, MsgType.FULL_STATE_SYNC):
            from client.game_scene import GameScene

            self._pending_keys.clear()
            self._stop_text_input()
            self.app.change_scene(GameScene(self.app, data))

    def update(self, dt: float) -> None:
        self._flush_pending_keys()

    def draw(self, screen: pygame.Surface) -> None:
        self.width, self.height = screen.get_size()
        self._update_layout()
        self._flush_pending_keys()
        self.challenge_buttons.clear()
        self.spectate_buttons.clear()

        screen.fill((30, 34, 45))

        title = self.title_font.render("SANH CHO CARO ONLINE", True, (255, 255, 255))
        screen.blit(title, (40, 22))

        pygame.draw.rect(screen, (255, 255, 255), self.input_box, border_radius=5)
        border_color = (
            (59, 130, 246)
            if (self.input_active and not self.is_logged_in)
            else (120, 125, 135)
        )
        pygame.draw.rect(screen, border_color, self.input_box, width=2, border_radius=5)

        display_text = strip_vn(self.username) if self.username else "Nhap username..."
        text_color = (0, 0, 0) if self.username else (150, 150, 150)
        txt_surf = self.font.render(display_text, True, text_color)

        clip_rect = self.input_box.inflate(-16, -6)
        old_clip = screen.get_clip()
        screen.set_clip(clip_rect)
        text_x = clip_rect.x
        if self.username and txt_surf.get_width() > clip_rect.w - 4:
            text_x = clip_rect.right - txt_surf.get_width() - 4
        text_y = txt_surf.get_rect(centery=self.input_box.centery).y
        screen.blit(txt_surf, (text_x, text_y))

        if (
            self.input_active
            and not self.is_logged_in
            and (pygame.time.get_ticks() // 500) % 2 == 0
        ):
            cx = text_x + (txt_surf.get_width() + 2 if self.username else 0)
            cx = min(cx, clip_rect.right - 1)
            pygame.draw.line(
                screen,
                (0, 0, 0),
                (cx, self.input_box.y + 8),
                (cx, self.input_box.bottom - 8),
                2,
            )
        screen.set_clip(old_clip)

        btn_color = (100, 100, 100) if self.is_logged_in else (59, 130, 246)
        pygame.draw.rect(screen, btn_color, self.join_btn, border_radius=5)
        btn_label = "Da vao" if self.is_logged_in else "Vao sanh"
        btn_surf = self.font.render(btn_label, True, (255, 255, 255))
        screen.blit(btn_surf, btn_surf.get_rect(center=self.join_btn.center))

        msg_text = self._fit_text(
            self.font_small, strip_vn(self.message), self.width - 80
        )
        msg_surf = self.font_small.render(msg_text, True, (250, 204, 21))
        screen.blit(msg_surf, (40, 116))

        tab_labels = {
            "ONLINE": f"Nguoi choi ({len(self.players)})",
            "ROOMS": f"Phong dang dau ({len(self.rooms)})",
            "HISTORY": "Lich su dau",
        }
        for tab_key, rect in self.tab_rects.items():
            is_selected = self.active_tab == tab_key
            fill = (59, 130, 246) if is_selected else (45, 52, 68)
            pygame.draw.rect(screen, fill, rect, border_radius=6)
            lbl = self.font_small.render(tab_labels[tab_key], True, (255, 255, 255))
            screen.blit(lbl, lbl.get_rect(center=rect.center))

        if self.active_tab == "HISTORY":
            refresh_fill = (60, 68, 86) if self.is_logged_in else (50, 56, 68)
            pygame.draw.rect(screen, refresh_fill, self.refresh_btn, border_radius=6)
            r_lbl = self.font_small.render("Lam moi", True, (255, 255, 255))
            screen.blit(r_lbl, r_lbl.get_rect(center=self.refresh_btn.center))
        else:
            auto_lbl = self.font_small.render("Tu dong cap nhat", True, (150, 160, 178))
            screen.blit(
                auto_lbl,
                (
                    self.panel_rect.right - auto_lbl.get_width(),
                    auto_lbl.get_rect(centery=self.refresh_btn.centery).y,
                ),
            )

        pygame.draw.rect(screen, (36, 41, 54), self.panel_rect, border_radius=8)
        pygame.draw.rect(screen, (60, 68, 86), self.panel_rect, width=1, border_radius=8)

        content_rect = self.panel_rect.inflate(-24, -24)
        if self.active_tab == "ONLINE":
            self._draw_players_tab(screen, content_rect)
        elif self.active_tab == "ROOMS":
            self._draw_rooms_tab(screen, content_rect)
        else:
            self._draw_history_tab(screen, content_rect)

        if self.inviter:
            self._draw_popup(screen)

    def _draw_players_tab(
        self, screen: pygame.Surface, content_rect: pygame.Rect
    ) -> None:
        row_h, gap = 46, 8
        self.max_scroll = max(0, len(self.players) * (row_h + gap) - content_rect.h)
        self.scroll_y = min(self.scroll_y, self.max_scroll)

        old_clip = screen.get_clip()
        screen.set_clip(content_rect)

        if not self.players:
            empty = self.font.render(
                "Chua co nguoi choi nao online.", True, (160, 170, 185)
            )
            screen.blit(
                empty,
                empty.get_rect(center=(content_rect.centerx, content_rect.y + 40)),
            )
            screen.set_clip(old_clip)
            return

        y = content_rect.y - self.scroll_y
        for p in self.players:
            row_rect = pygame.Rect(content_rect.x, y, content_rect.w, row_h)
            if row_rect.bottom >= content_rect.y and row_rect.top <= content_rect.bottom:
                uname = str(p.get("username", ""))
                status_display = strip_vn(p.get("status", "Rảnh"))

                pygame.draw.rect(screen, (48, 56, 74), row_rect, border_radius=6)
                raw_info = f"{strip_vn(uname)}  -  [{status_display}]"
                info_str = self._fit_text(self.font, raw_info, row_rect.w - 150)
                info = self.font.render(info_str, True, (255, 255, 255))
                screen.blit(
                    info, (row_rect.x + 16, info.get_rect(centery=row_rect.centery).y)
                )

                if (
                    self.is_logged_in
                    and status_display.lower() == "ranh"
                    and uname != self.username
                ):
                    btn = pygame.Rect(row_rect.right - 120, y + 7, 108, 32)
                    pygame.draw.rect(screen, (34, 197, 94), btn, border_radius=5)
                    b_txt = self.font_small.render("Thach dau", True, (255, 255, 255))
                    screen.blit(b_txt, b_txt.get_rect(center=btn.center))
                    if btn.colliderect(content_rect):
                        self.challenge_buttons.append((btn.clip(content_rect), uname))

            y += row_h + gap

        screen.set_clip(old_clip)

    def _draw_rooms_tab(
        self, screen: pygame.Surface, content_rect: pygame.Rect
    ) -> None:
        row_h, gap = 48, 8
        self.max_scroll = max(0, len(self.rooms) * (row_h + gap) - content_rect.h)
        self.scroll_y = min(self.scroll_y, self.max_scroll)

        old_clip = screen.get_clip()
        screen.set_clip(content_rect)

        if not self.rooms:
            empty = self.font.render(
                "Hien chua co phong nao dang dau.", True, (160, 170, 185)
            )
            screen.blit(
                empty,
                empty.get_rect(center=(content_rect.centerx, content_rect.y + 40)),
            )
            screen.set_clip(old_clip)
            return

        y = content_rect.y - self.scroll_y
        for room in self.rooms:
            row_rect = pygame.Rect(content_rect.x, y, content_rect.w, row_h)
            if row_rect.bottom >= content_rect.y and row_rect.top <= content_rect.bottom:
                room_id = str(room.get("room_id", ""))
                px = strip_vn(room.get("player_x", "?"))
                po = strip_vn(room.get("player_o", "?"))
                viewers = int(room.get("spectators", 0))

                pygame.draw.rect(screen, (48, 56, 74), row_rect, border_radius=6)
                room_label = (
                    f"{strip_vn(room_id)}: {px} (X) vs {po} (O)  -  {viewers} dang xem"
                )
                room_label = self._fit_text(self.font, room_label, row_rect.w - 148)
                info = self.font.render(room_label, True, (255, 255, 255))
                screen.blit(
                    info, (row_rect.x + 16, info.get_rect(centery=row_rect.centery).y)
                )

                btn = pygame.Rect(row_rect.right - 120, y + 8, 108, 32)
                btn_fill = (59, 130, 246) if self.is_logged_in else (100, 100, 100)
                pygame.draw.rect(screen, btn_fill, btn, border_radius=5)
                b_txt = self.font_small.render("Xem tran", True, (255, 255, 255))
                screen.blit(b_txt, b_txt.get_rect(center=btn.center))
                if btn.colliderect(content_rect) and room_id:
                    self.spectate_buttons.append((btn.clip(content_rect), room_id))

            y += row_h + gap

        screen.set_clip(old_clip)

    def _draw_history_tab(
        self, screen: pygame.Surface, content_rect: pygame.Rect
    ) -> None:
        header_h, row_h = 36, 34
        cols = [
            ("STT", 0.07),
            ("Phong", 0.17),
            ("Nguoi choi X", 0.19),
            ("Nguoi choi O", 0.19),
            ("Ket qua", 0.20),
            ("Thoi gian", 0.18),
        ]

        header_rect = pygame.Rect(
            content_rect.x, content_rect.y, content_rect.w, header_h
        )
        pygame.draw.rect(screen, (52, 60, 80), header_rect, border_radius=5)

        col_bounds: list[tuple[int, int]] = []
        col_x = content_rect.x
        for title, ratio in cols:
            cw = int(content_rect.w * ratio)
            col_bounds.append((col_x, cw))
            hdr_txt = self.font_small.render(title, True, (235, 240, 248))
            screen.blit(
                hdr_txt, (col_x + 8, hdr_txt.get_rect(centery=header_rect.centery).y)
            )
            col_x += cw

        rows_area = pygame.Rect(
            content_rect.x,
            content_rect.y + header_h + 4,
            content_rect.w,
            max(0, content_rect.h - header_h - 4),
        )
        self.max_scroll = max(0, len(self.history) * row_h - rows_area.h)
        self.scroll_y = min(self.scroll_y, self.max_scroll)

        old_clip = screen.get_clip()
        screen.set_clip(rows_area)

        if not self.history:
            empty = self.font.render(
                "Chua co lich su tran dau.", True, (160, 170, 185)
            )
            screen.blit(
                empty, empty.get_rect(center=(rows_area.centerx, rows_area.y + 40))
            )
            screen.set_clip(old_clip)
            return

        my_clean = strip_vn(self.username).lower()
        y = rows_area.y - self.scroll_y
        for idx, item in enumerate(self.history, start=1):
            row_rect = pygame.Rect(rows_area.x, y, rows_area.w, row_h)
            if row_rect.bottom >= rows_area.y and row_rect.top <= rows_area.bottom:
                bg = (42, 49, 64) if idx % 2 == 1 else (36, 42, 56)
                pygame.draw.rect(screen, bg, row_rect)
                pygame.draw.line(
                    screen,
                    (60, 68, 86),
                    (row_rect.x, row_rect.bottom - 1),
                    (row_rect.right, row_rect.bottom - 1),
                )

                room_id = strip_vn(item.get("room_id", "-"))
                px = strip_vn(item.get("player_x", "-"))
                po = strip_vn(item.get("player_o", "-"))
                raw_winner = str(item.get("winner") or "").strip()
                reason = str(item.get("win_reason") or "").strip().upper()
                winner_clean = strip_vn(raw_winner)

                if not winner_clean or winner_clean.upper() == "DRAW":
                    result_text = "Hoa"
                    result_color = (250, 204, 21)
                else:
                    result_text = (
                        f"{winner_clean} (Dau hang)"
                        if reason == "SURRENDER"
                        else winner_clean
                    )
                    result_color = (
                        (34, 197, 94)
                        if (my_clean and winner_clean.lower() == my_clean)
                        else (225, 232, 240)
                    )

                time_str = format_played_at(item.get("played_at"))
                values = [str(idx), room_id, px, po, result_text, time_str]

                for col_idx, ((cx, cw), val) in enumerate(zip(col_bounds, values)):
                    clipped = self._fit_text(self.font_small, val, cw - 12)
                    color = result_color if col_idx == 4 else (225, 232, 240)
                    cell_surf = self.font_small.render(clipped, True, color)
                    screen.blit(
                        cell_surf,
                        (cx + 8, cell_surf.get_rect(centery=row_rect.centery).y),
                    )
            y += row_h

        screen.set_clip(old_clip)

    def _draw_popup(self, screen: pygame.Surface) -> None:
        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        screen.blit(overlay, (0, 0))

        pygame.draw.rect(screen, (42, 48, 62), self.popup_box, border_radius=10)
        pygame.draw.rect(
            screen, (59, 130, 246), self.popup_box, width=2, border_radius=10
        )

        p_title = self.title_font.render("LOI MOI THACH DAU", True, (255, 255, 255))
        screen.blit(
            p_title,
            p_title.get_rect(center=(self.popup_box.centerx, self.popup_box.y + 50)),
        )

        p_msg = self.font.render(
            f"{strip_vn(self.inviter)} muon dau Caro voi ban!", True, (220, 225, 235)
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
