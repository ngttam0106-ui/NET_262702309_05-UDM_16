from contextlib import closing
from datetime import datetime
import sqlite3


class MatchRepository:
    def __init__(self, db_path: str = "caro_history.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS matches (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        room_id TEXT NOT NULL,
                        player_x TEXT NOT NULL,
                        player_o TEXT NOT NULL,
                        winner TEXT,
                        win_reason TEXT,
                        moves_json TEXT,
                        played_at TEXT NOT NULL
                    )
                """)

    def save_match(self, room_id: str, player_x: str, player_o: str,
                   winner: str, win_reason: str, moves_json: str) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute(
                    """INSERT INTO matches (room_id, player_x, player_o, winner, win_reason, moves_json, played_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (room_id, player_x, player_o, winner, win_reason, moves_json, datetime.now().isoformat())
                )

    def get_recent_matches(self, limit: int = 20) -> list[dict]:
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM matches ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]