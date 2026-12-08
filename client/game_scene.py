import pygame
from client.scene_base import BaseScene
from common.constants import BOARD_SIZE, MsgType
from common.packet import Packet


class GameScene(BaseScene):
    def __init__(self, app, init_data: dict):
        super().__init__(app)
        self.font = pygame.font.SysFont("arial", 20)
        self.room_id = init_data.get("room_id", "")
        self.grid = [["" for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]
        self.is_spectator: bool = init_data.get("is_spectator", False)

    def handle_event(self, event: pygame.event.Event) -> None:
        if self.is_spectator:
            return

    def handle_packet(self, packet: Packet) -> None:
        
        pass

    def update(self, dt: float) -> None:
        pass

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill((245, 235, 220))
        text = self.font.render(f"Phong dau: {self.room_id}", True, (20, 20, 20))
        screen.blit(text, (20, 20))