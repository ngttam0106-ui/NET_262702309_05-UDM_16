import unittest

from common.constants import PlayerRole
from server.board import CaroBoard

SIZE = 30


class BoardTestCase(unittest.TestCase):
    def setUp(self):
        self.board = CaroBoard(SIZE)

    def place_all(self, cells, symbol="X"):
        for row, col in cells:
            self.assertTrue(self.board.place_stone(row, col, symbol))


class TestMoves(BoardTestCase):
    def test_new_board_is_30x30_and_empty(self):
        self.assertEqual(len(self.board.grid), 30)
        self.assertTrue(all(row == [""] * 30 for row in self.board.grid))

    def test_four_corners_are_valid(self):
        self.place_all([(0, 0), (0, 29), (29, 0), (29, 29)])

    def test_out_of_bounds_rejected(self):
        for cell in [(-1, 0), (0, -1), (30, 0), (0, 30)]:
            with self.subTest(cell=cell):
                self.assertFalse(self.board.place_stone(*cell, "X"))

    def test_occupied_cell_rejected_and_unchanged(self):
        self.place_all([(5, 5)])
        self.assertFalse(self.board.place_stone(5, 5, "O"))
        self.assertEqual(self.board.grid[5][5], "X")
        self.assertEqual(self.board.move_history, [(5, 5, "X")])

    def test_wrong_type_rejected_without_crash(self):
        for value in ["3", None, 1.5, True, [1]]:
            with self.subTest(value=value):
                self.assertFalse(self.board.place_stone(value, 0, "X"))
                self.assertFalse(self.board.place_stone(0, value, "X"))

    def test_invalid_symbol_rejected(self):
        for symbol in ["", "Z", None, PlayerRole.SPECTATOR]:
            with self.subTest(symbol=symbol):
                self.assertFalse(self.board.place_stone(0, 0, symbol))

    def test_enum_is_stored_as_plain_string(self):
        self.board.place_stone(0, 0, PlayerRole.PLAYER_X)
        self.assertIs(type(self.board.grid[0][0]), str)

    def test_boards_are_independent(self):
        self.place_all([(0, 0)])
        self.assertTrue(CaroBoard(SIZE).is_valid_move(0, 0))


class TestWin(BoardTestCase):
    LINES = {
        "ngang": [(10, 10 + i) for i in range(5)],
        "doc": [(10 + i, 10) for i in range(5)],
        "cheo chinh": [(10 + i, 10 + i) for i in range(5)],
        "cheo phu": [(10 + i, 14 - i) for i in range(5)],
        "bien tren": [(0, i) for i in range(5)],
        "bien phai": [(25 + i, 29) for i in range(5)],
        "goc duoi phai": [(25 + i, 25 + i) for i in range(5)],
        "goc duoi trai": [(25 + i, 4 - i) for i in range(5)],
    }

    def test_five_wins_whichever_stone_is_last(self):
        for name, line in self.LINES.items():
            for last in line:
                with self.subTest(line=name, last=last):
                    self.board = CaroBoard(SIZE)
                    self.place_all(c for c in line if c != last)
                    self.assertFalse(any(self.board.check_win(*c, "X") for c in line))
                    self.place_all([last])
                    self.assertTrue(self.board.check_win(*last, "X"))

    def test_player_o_can_win(self):
        self.place_all(self.LINES["doc"], "O")
        self.assertTrue(self.board.check_win(14, 10, "O"))
        self.assertFalse(self.board.check_win(14, 10, "X"))

    def test_more_than_five_wins(self):
        self.place_all([(0, c) for c in (0, 1, 2, 4, 5, 6)])
        self.assertFalse(self.board.check_win(0, 2, "X"))
        self.place_all([(0, 3)])
        self.assertTrue(self.board.check_win(0, 3, "X"))

    def test_blocked_both_ends_still_wins(self):
        # BR-01 chỉ yêu cầu tối thiểu 5 quân liên tiếp, không có luật chặn 2 đầu
        self.place_all([(10, 9), (10, 15)], "O")
        self.place_all(self.LINES["ngang"])
        self.assertTrue(self.board.check_win(10, 12, "X"))

    def test_line_broken_by_opponent(self):
        self.place_all([(0, 0), (0, 1), (0, 3), (0, 4), (0, 5)])
        self.place_all([(0, 2)], "O")
        self.assertFalse(self.board.check_win(0, 4, "X"))

    def test_line_does_not_wrap_to_next_row(self):
        self.place_all([(0, 27), (0, 28), (0, 29), (1, 0), (1, 1)])
        self.assertFalse(self.board.check_win(0, 29, "X"))
        self.assertFalse(self.board.check_win(1, 0, "X"))

    def test_empty_cell_is_not_a_win(self):
        self.place_all(self.LINES["ngang"][:4])
        self.assertFalse(self.board.check_win(10, 14, "X"))
        self.assertFalse(CaroBoard(SIZE).check_win(0, 0, ""))


class TestDraw(BoardTestCase):
    def test_full_900_cells_without_winner(self):
        # Mẫu XXOO, đảo quân sau mỗi hàng: không phương nào có 5 quân liên tiếp
        for i in range(SIZE * SIZE):
            row, col = divmod(i, SIZE)
            self.assertFalse(self.board.is_full())
            symbol = "X" if (col // 2 + row) % 2 == 0 else "O"
            self.assertTrue(self.board.place_stone(row, col, symbol))
            self.assertFalse(self.board.check_win(row, col, symbol))
        self.assertTrue(self.board.is_full())
        self.assertEqual(len(self.board.move_history), 900)

    def test_rejected_move_does_not_count(self):
        board = CaroBoard(1)
        self.assertFalse(board.place_stone(0, 1, "X"))
        self.assertFalse(board.is_full())


if __name__ == "__main__":
    unittest.main()
