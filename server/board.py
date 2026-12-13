from common.constants import BOARD_SIZE, PlayerRole

EMPTY = ""
WIN_LENGTH = 5
SYMBOLS = (PlayerRole.PLAYER_X.value, PlayerRole.PLAYER_O.value)
# 4 phương cần xét: ngang, dọc, chéo chính, chéo phụ
DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))


class CaroBoard:
    def __init__(self, size: int = BOARD_SIZE):
        self.size = size
        self.grid = [[EMPTY for _ in range(size)] for _ in range(size)]
        self.move_history: list[tuple[int, int, str]] = []

    def _in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < self.size and 0 <= col < self.size

    def is_valid_move(self, row: int, col: int) -> bool:
        if type(row) is not int or type(col) is not int:
            return False
        return self._in_bounds(row, col) and self.grid[row][col] == EMPTY

    def place_stone(self, row: int, col: int, symbol: str) -> bool:
        if symbol not in SYMBOLS or not self.is_valid_move(row, col):
            return False
        symbol = PlayerRole(symbol).value 
        self.grid[row][col] = symbol
        self.move_history.append((row, col, symbol))
        return True

    def check_win(self, row: int, col: int, symbol: str) -> bool:
        """Quân vừa đánh tại (row, col) có tạo chuỗi từ 5 quân liên tiếp trở lên không."""
        if not self._in_bounds(row, col) or self.grid[row][col] != symbol or symbol == EMPTY:
            return False
        for dr, dc in DIRECTIONS:
            count = (
                1
                + self._count(row, col, dr, dc, symbol)
                + self._count(row, col, -dr, -dc, symbol)
            )
            if count >= WIN_LENGTH:
                return True
        return False

    def _count(self, row: int, col: int, dr: int, dc: int, symbol: str) -> int:
        """Đếm số quân symbol liên tiếp theo hướng (dr, dc), không tính ô xuất phát."""
        count = 0
        r, c = row + dr, col + dc
        while self._in_bounds(r, c) and self.grid[r][c] == symbol:
            count += 1
            r += dr
            c += dc
        return count

    def is_full(self) -> bool:
        return len(self.move_history) >= self.size * self.size
