import pygame
from client.scene_base import BaseScene
from common.constants import MsgType
from common.packet import Packet


class LobbyScene(BaseScene):
    def __init__(self, app):
        super().__init__(app)
        self.font = pygame.font.SysFont("arial", 22)
        self.online_users: list[str] = []
        self.active_rooms: list[dict] = []

    def handle_event(self, event: pygame.event.Event) -> None:
        
        pass

    def handle_packet(self, packet: Packet) -> None:
        if packet.type == MsgType.ONLINE_LIST:
            self.online_users = packet.data.get("users", [])
        elif packet.type == MsgType.GAME_START:
            from client.game_scene import GameScene
            self.app.change_scene(GameScene(self.app, packet.data))

    def update(self, dt: float) -> None:
        pass

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill((30, 34, 42))
        text = self.font.render("UDM_16 - SANH CHO (Dang phat trien)", True, (240, 240, 240))
        screen.blit(text, (40, 40))