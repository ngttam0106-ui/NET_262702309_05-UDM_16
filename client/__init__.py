self.small_font = pygame.font.SysFont("arial", 16)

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
