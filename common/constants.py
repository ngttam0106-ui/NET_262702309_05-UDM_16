import json
from enum import Enum
from pathlib import Path

_CONFIG_FILE = Path(__file__).resolve().parent.parent / "config.json"
_CFG = json.loads(_CONFIG_FILE.read_text(encoding="utf-8")) if _CONFIG_FILE.exists() else {}

SERVER_BIND_HOST: str = _CFG.get("server_bind_host", "0.0.0.0")
CLIENT_CONNECT_HOST: str = _CFG.get("client_connect_host", "127.0.0.1")
PORT: int = int(_CFG.get("port", 5555))
BOARD_SIZE: int = int(_CFG.get("board_size", 30))
TURN_TIME_LIMIT: int = int(_CFG.get("turn_time_limit", 30))
RECONNECT_TIMEOUT: int = int(_CFG.get("reconnect_timeout", 45))
DB_PATH: str = _CFG.get("db_path", "caro_history.db")


class MsgType(str, Enum):
    # Xác thực & Sảnh chờ
    LOGIN = "LOGIN"
    LOGIN_OK = "LOGIN_OK"
    ERROR = "ERROR"
    ONLINE_LIST = "ONLINE_LIST"
    ROOM_LIST = "ROOM_LIST"
    HISTORY_REQ = "HISTORY_REQ"
    HISTORY_RES = "HISTORY_RES"

    # Thách đấu
    CHALLENGE_REQ = "CHALLENGE_REQ"
    CHALLENGE_RES = "CHALLENGE_RES"

    # Trong trận đấu
    GAME_START = "GAME_START"
    MOVE = "MOVE"
    BOARD_UPDATE = "BOARD_UPDATE"
    TURN_TIMER = "TURN_TIMER"
    LEAVE_ROOM = "LEAVE_ROOM"
    GAME_OVER = "GAME_OVER"

    # Khán giả & Khôi phục kết nối
    SPECTATE_JOIN = "SPECTATE_JOIN"
    SPECTATE_LEAVE = "SPECTATE_LEAVE"
    FULL_STATE_SYNC = "FULL_STATE_SYNC"
    RECONNECT = "RECONNECT"
    OPPONENT_DISCONNECTED = "OPPONENT_DISCONNECTED"
    OPPONENT_RECONNECTED = "OPPONENT_RECONNECTED"


class PlayerRole(str, Enum):
    NONE = "NONE"
    PLAYER_X = "X"
    PLAYER_O = "O"
    SPECTATOR = "SPECTATOR"