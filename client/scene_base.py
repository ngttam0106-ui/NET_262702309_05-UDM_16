from abc import ABC, abstractmethod
import pygame
from common.packet import Packet


class BaseScene(ABC):
    def __init__(self, app):
        self.app = app

    @abstractmethod
    def handle_event(self, event: pygame.event.Event) -> None:
        pass

    @abstractmethod
    def handle_packet(self, packet: Packet) -> None:
        pass

    @abstractmethod
    def update(self, dt: float) -> None:
        pass

    @abstractmethod
    def draw(self, screen: pygame.Surface) -> None:
        pass