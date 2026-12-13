import pygame
from client.scene_base import BaseScene                 
from common.constants import BOARD_SIZE, MsgType       
from common.packet import Packet                        

MARGIN = 30      # lề trái / phải / dưới của bàn cờ
TOP = 60         # lề trên, chừa chỗ cho dòng "Phong dau"
PANEL_W = 240    # bề rộng vùng thông tin bên phải
LINE = (120, 110, 90)      # màu đường lưới


class GameScene(BaseScene):                             
    def __init__(self, app, init_data: dict):           
        super().__init__(app)                           
        self.font = pygame.font.SysFont("arial", 20)    
        self.room_id = init_data.get("room_id", "")     
        self.grid = [["" for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]  
        self.is_spectator: bool = init_data.get("is_spectator", False)            

    #Tính cạnh một ô sao cho bàn cờ vừa khít cửa sổ
    def _cell_size(self, size) -> int:
        w, h = size
        by_w = (w - 2 * MARGIN - PANEL_W) // BOARD_SIZE
        by_h = (h - TOP - MARGIN) // BOARD_SIZE
        return max(8, min(by_w, by_h))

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

        # vẽ lưới BOARD_SIZE x BOARD_SIZE
        cell = self._cell_size(screen.get_size())
        board_px = cell * BOARD_SIZE
        for i in range(BOARD_SIZE + 1):
            px = MARGIN + i * cell
            py = TOP + i * cell
            pygame.draw.line(screen, LINE, (MARGIN, py), (MARGIN + board_px, py), 1)
            pygame.draw.line(screen, LINE, (px, TOP), (px, TOP + board_px), 1)