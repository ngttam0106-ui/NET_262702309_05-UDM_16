from common.constants import BOARD_SIZE


class CaroBoard:
    def __init__(self, size: int = BOARD_SIZE):
        self.size = size
        self.grid = [["" for _ in range(size)] for _ in range(size)]
        self.move_history: list[tuple[int, int, str]] = []

    def is_valid_move(self, row: int, col: int) -> bool:
        return (
            0 <= row < self.size
            and 0 <= col < self.size
            and self.grid[row][col] == ""
        )

    def place_stone(self, row: int, col: int, symbol: str) -> bool:
        if not self.is_valid_move(row, col):
            return False
        self.grid[row][col] = symbol
        self.move_history.append((row, col, symbol))
        return True

    def check_win(self, row: int, col: int, symbol: str) -> bool:
        directions = [(0, 1), (1, 0), (1, 1), (1, -1)]
        for dr, dc in directions:
            count = 1
            for step in (1, -1):
                r, c = row + dr * step, col + dc * step
                while 0 <= r < self.size and 0 <= c < self.size and self.grid[r][c] == symbol:
                    count += 1
                    r += dr * step
                    c += dc * step
            if count >= 5:
                return True
        return False

    def is_full(self) -> bool:
        return len(self.move_history) >= self.size * self.size