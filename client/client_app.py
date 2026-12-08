import pygame
from client.network_client import NetworkClient
from client.scene_base import BaseScene


class CaroClientApp:
    def __init__(self, host: str, port: int, width: int = 900, height: int = 650):
        pygame.init()
        self.screen = pygame.display.set_mode((width, height))
        pygame.display.set_caption("UDM_16 - Caro Online")
        self.clock = pygame.time.Clock()
        self.network = NetworkClient(host, port)
        self.current_scene: BaseScene | None = None
        self.running: bool = True

    def change_scene(self, scene: BaseScene) -> None:
        self.current_scene = scene

    def run(self) -> None:
        self.network.connect()
        while self.running:
            dt = self.clock.tick(60) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                elif self.current_scene:
                    self.current_scene.handle_event(event)

            for packet in self.network.get_packets():
                if self.current_scene:
                    self.current_scene.handle_packet(packet)

            if self.current_scene:
                self.current_scene.update(dt)
                self.current_scene.draw(self.screen)

            pygame.display.flip()

        self.network.close()
        pygame.quit()