import pygame
from client.scene_base import BaseScene                 
from common.constants import BOARD_SIZE, MsgType        
from common.packet import Packet                        

MARGIN = 30      # lề trái / phải / dưới của bàn cờ
TOP = 60         # lề trên, chừa chỗ cho dòng "Phong dau"
PANEL_W = 240    # bề rộng vùng thông tin bên phải
LINE = (120, 110, 90)      # màu đường lưới
HOVER = (255, 230, 150)    # màu ô đang trỏ chuột


class GameScene(BaseScene):                             
    def __init__(self, app, init_data: dict):           
        super().__init__(app)                           
        self.font = pygame.font.SysFont("arial", 20)    
        self.room_id = init_data.get("room_id", "")     
        self.grid = [["" for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]  
        self.is_spectator: bool = init_data.get("is_spectator", False)            

       # ô đang được trỏ chuột, dạng (row, col) hoặc None
        self.hover = None

    # Tính cạnh một ô sao cho bàn cờ vừa khít cửa sổ
    def _cell_size(self, size) -> int:
        w, h = size
        by_w = (w - 2 * MARGIN - PANEL_W) // BOARD_SIZE
        by_h = (h - TOP - MARGIN) // BOARD_SIZE
        return max(8, min(by_w, by_h))

    # Đổi toạ độ chuột (x, y) thành (row, col). Ngoài bàn cờ trả None
    def pixel_to_cell(self, pos):
        surface = pygame.display.get_surface()
        if surface is None:
            return None
        cell = self._cell_size(surface.get_size())
        col = (pos[0] - MARGIN) // cell
        row = (pos[1] - TOP) // cell
        if 0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE:
            return row, col
        return None

    def handle_event(self, event: pygame.event.Event) -> None:   
        if self.is_spectator:                                     
            return                                               

        # bắt chuột di chuyển để tô ô đang trỏ
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.pixel_to_cell(event.pos)
        # bắt click chuột trái, hiện tại chỉ in toạ độ
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            cell = self.pixel_to_cell(event.pos)
            if cell:
                print(f"Click ô (row={cell[0]}, col={cell[1]})")

    def handle_packet(self, packet: Packet) -> None:             
        pass                                                      

    def update(self, dt: float) -> None:                          
        pass                                                      

    def draw(self, screen: pygame.Surface) -> None:               
        screen.fill((245, 235, 220))
        text = self.font.render(f"Phong dau: {self.room_id}", True, (20, 20, 20))
        screen.blit(text, (20, 20))

        cell = self._cell_size(screen.get_size())
        board_px = cell * BOARD_SIZE

        # tô ô đang trỏ chuột (vẽ trước lưới để lưới đè lên)
        if self.hover:
            r, c = self.hover
            pygame.draw.rect(screen, HOVER,
                             (MARGIN + c * cell, TOP + r * cell, cell, cell))

        # vẽ lưới BOARD_SIZE x BOARD_SIZE
        for i in range(BOARD_SIZE + 1):
            px = MARGIN + i * cell
            py = TOP + i * cell
            pygame.draw.line(screen, LINE, (MARGIN, py), (MARGIN + board_px, py), 1)
            pygame.draw.line(screen, LINE, (px, TOP), (px, TOP + board_px), 1)