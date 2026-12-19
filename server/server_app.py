import json
import socket
import threading
import time
import uuid
from common.constants import (
    DB_PATH,
    PORT,
    SERVER_BIND_HOST,
    TURN_TIME_LIMIT,
    MsgType,
    PlayerRole,
)
from common.packet import Packet, SocketChannel
from server.database import MatchRepository
from server.player import Player
from server.room import GameRoom

CHALLENGE_TTL = 60.0  # giay het han loi moi thach dau


class CaroServer:
    def __init__(self, host: str = SERVER_BIND_HOST, port: int = PORT, db_path: str = DB_PATH):
        self.host = host
        self.port = port
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        self.players: dict[str, Player] = {}                        # username -> Player
        self.rooms: dict[str, GameRoom] = {}                        # room_id -> GameRoom
        self.pending_challenges: dict[tuple[str, str], float] = {}  # (from_user, to_user) -> timestamp
        self.repo = MatchRepository(db_path)
        self.lock = threading.Lock()
        self.running = False

    def start(self) -> None:
        self.server_sock.bind((self.host, self.port))
        self.port = self.server_sock.getsockname()[1]
        self.server_sock.listen(50)
        self.server_sock.settimeout(1.0)
        self.running = True
        print(f"[SERVER] Dang lang nghe tai {self.host}:{self.port} ...")

        try:
            while self.running:
                try:
                    client_sock, addr = self.server_sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if not self.running:
                        break
                    raise
                print(f"[CONNECT] Ket noi moi tu {addr}")
                threading.Thread(
                    target=self._client_worker,
                    args=(client_sock, addr),
                    daemon=True,
                ).start()
        except KeyboardInterrupt:
            print("\n[SERVER] Dang tat may chu...")
        finally:
            self.stop()

    def stop(self) -> None:
        self.running = False
        try:
            self.server_sock.close()
        except OSError:
            pass

    def _client_worker(self, client_sock: socket.socket, addr: tuple) -> None:
        channel = SocketChannel(client_sock)
        current_player: Player | None = None

        try:
            while self.running:
                packet = channel.recv_packet()
                if packet.type in (MsgType.LOGIN, MsgType.RECONNECT):
                    new_player = self._handle_login(channel, packet.data)
                    if new_player is not None:
                        current_player = new_player
                elif current_player is None:
                    channel.send_packet(
                        Packet(MsgType.ERROR, {"msg": "Vui long dang nhap truoc."})
                    )
                else:
                    self._dispatch_packet(current_player, packet)
        except (ConnectionError, OSError, ValueError) as exc:
            print(f"[DISCONNECT] {addr} ngat ket noi: {exc}")
        finally:
            if current_player is not None:
                self._handle_disconnect(current_player, channel)
            channel.close()

    def _handle_login(self, channel: SocketChannel, data: dict) -> Player | None:
        username = str(data.get("username", "")).strip()
        if not username or len(username) > 20:
            channel.send_packet(
                Packet(MsgType.ERROR, {"msg": "Ten nguoi choi phai tu 1 den 20 ky tu."})
            )
            return None

        reconnected_player: Player | None = None
        reconnected_room: GameRoom | None = None
        player: Player | None = None

        with self.lock:
            existing = self.players.get(username)
            # Khoi phuc ket noi neu nguoi choi dang trong thoi gian giu ghe 45s
            if existing is not None and not existing.is_connected and existing.room_id:
                room = self.rooms.get(existing.room_id)
                if room and room.is_active:
                    existing.channel = channel
                    existing.is_connected = True
                    reconnected_player = existing
                    reconnected_room = room

            if reconnected_player is None:
                if existing is not None and existing.is_connected:
                    channel.send_packet(
                        Packet(MsgType.ERROR, {"msg": f"Ten '{username}' da co nguoi su dung."})
                    )
                    return None

                player = Player(username=username, channel=channel)
                self.players[username] = player

        if reconnected_player is not None and reconnected_room is not None:
            channel.send_packet(
                Packet(MsgType.LOGIN_OK, {"username": username, "reconnected": True})
            )
            if hasattr(reconnected_room, "handle_reconnect"):
                reconnected_room.handle_reconnect(reconnected_player)
            print(f"[RECONNECT] '{username}' da quay lai phong {reconnected_room.room_id}.")
            self.broadcast_online_list()
            return reconnected_player

        assert player is not None
        channel.send_packet(Packet(MsgType.LOGIN_OK, {"username": username}))
        print(f"[LOGIN] '{username}' da vao sanh.")
        self.broadcast_online_list()
        self.broadcast_room_list()
        return player

    def _clear_challenges_for(self, username: str) -> None:
        """Go loi moi co lien quan toi username (goi khi dang giu self.lock)."""
        stale = [k for k in self.pending_challenges if username in k]
        for k in stale:
            self.pending_challenges.pop(k, None)

    def _prune_expired_challenges(self, now: float) -> None:
        """Don cac loi moi qua han CHALLENGE_TTL (goi khi dang giu self.lock)."""
        expired = [k for k, ts in self.pending_challenges.items() if now - ts > CHALLENGE_TTL]
        for k in expired:
            self.pending_challenges.pop(k, None)

    @staticmethod
    def _parse_coord(value) -> int | None:
        if type(value) is int:
            return value
        return None

    def _dispatch_packet(self, player: Player, packet: Packet) -> None:
        t = packet.type
        data = packet.data if isinstance(packet.data, dict) else {}

        if t == MsgType.CHALLENGE_REQ:
            self._handle_challenge_req(player, data)
        elif t == MsgType.CHALLENGE_RES:
            self._handle_challenge_res(player, data)
        elif t == MsgType.MOVE:
            self._handle_move(player, data)
        elif t == MsgType.LEAVE_ROOM:
            self._handle_leave_room(player)
        elif t == MsgType.SPECTATE_JOIN:
            room_id = str(data.get("room_id", ""))
            with self.lock:
                room = self.rooms.get(room_id)
                can_join = bool(room and room.is_active and player.room_id is None)
            if can_join and room is not None:
                room.add_spectator(player)
                self.broadcast_online_list()
                self.broadcast_room_list()
            else:
                player.send(Packet(MsgType.ERROR, {"msg": "Phong khong ton tai hoac da ket thuc."}))
        elif t == MsgType.SPECTATE_LEAVE:
            with self.lock:
                room = self.rooms.get(player.room_id or "")
            if room:
                room.remove_spectator(player)
                self.broadcast_online_list()
                self.broadcast_room_list()
        elif t == MsgType.HISTORY_REQ:
            try:
                matches = self.repo.get_recent_matches(limit=20)
            except Exception as exc:
                print(f"[DB ERROR] Khong doc duoc lich su: {exc}")
                matches = []
            player.send(Packet(MsgType.HISTORY_RES, {"matches": matches}))
        else:
            player.send(Packet(MsgType.ERROR, {"msg": f"Lenh khong ho tro: {t.value}"}))

    def _handle_move(self, player: Player, data: dict) -> None:
        row = self._parse_coord(data.get("row"))
        col = self._parse_coord(data.get("col"))
        if row is None or col is None:
            player.send(Packet(MsgType.ERROR, {"msg": "Toa do nuoc di khong hop le."}))
            return

        with self.lock:
            room = self.rooms.get(player.room_id or "")
            role = player.role

        if room is None or not room.is_active:
            player.send(Packet(MsgType.ERROR, {"msg": "Ban hien khong o trong phong dau."}))
            return
        if role not in (PlayerRole.PLAYER_X, PlayerRole.PLAYER_O):
            player.send(Packet(MsgType.ERROR, {"msg": "Khan gia khong duoc phep danh co."}))
            return

        # Goi handle_move ben ngoai self.lock de tranh deadlock giua cac phong
        room.handle_move(player, row, col)

    def _handle_leave_room(self, player: Player) -> None:
        with self.lock:
            room = self.rooms.get(player.room_id or "")
            role = player.role

        if room is None:
            return
        if role == PlayerRole.SPECTATOR:
            room.remove_spectator(player)
            self.broadcast_online_list()
            self.broadcast_room_list()
            return

        print(f"[{room.room_id}] '{player.username}' da roi phong (SURRENDER).")
        if hasattr(room, "handle_player_leave"):
            room.handle_player_leave(player)
        elif room.is_active:
            # Fallback khi server/room.py chua tich hop handle_player_leave()
            winner = (
                room.player_o.username
                if role == PlayerRole.PLAYER_X
                else room.player_x.username
            )
            room.is_active = False
            room.broadcast(
                Packet(MsgType.GAME_OVER, {"winner": winner, "reason": "SURRENDER"})
            )
            self._on_room_finished(room, winner, "SURRENDER")

    def _handle_challenge_req(self, sender: Player, data: dict) -> None:
        target_name = str(data.get("to_user", "")).strip()
        if not target_name or target_name == sender.username:
            return

        now = time.monotonic()
        with self.lock:
            self._prune_expired_challenges(now)
            target = self.players.get(target_name)
            if (
                not target
                or not target.is_connected
                or target.room_id is not None
                or sender.room_id is not None
            ):
                target = None
            else:
                self.pending_challenges[(sender.username, target_name)] = now

        if target is None:
            sender.send(Packet(MsgType.ERROR, {"msg": "Nguoi choi khong kha dung hoac dang ban."}))
            return

        sent = target.send(
            Packet(MsgType.CHALLENGE_REQ, {"from_user": sender.username, "to_user": target_name})
        )
        if not sent:
            with self.lock:
                self.pending_challenges.pop((sender.username, target_name), None)
            sender.send(Packet(MsgType.ERROR, {"msg": "Khong gui duoc loi moi toi doi thu."}))

    def _handle_challenge_res(self, receiver: Player, data: dict) -> None:
        challenger_name = str(data.get("from_user", "")).strip()
        accepted = bool(data.get("accepted", False))
        now = time.monotonic()

        room: GameRoom | None = None
        challenger: Player | None = None
        error_msg: str | None = None

        with self.lock:
            self._prune_expired_challenges(now)
            key = (challenger_name, receiver.username)
            if key not in self.pending_challenges:
                error_msg = "Loi moi thach dau khong ton tai hoac da het han."
            else:
                self.pending_challenges.pop(key, None)
                challenger = self.players.get(challenger_name)
                if not challenger or not challenger.is_connected:
                    error_msg = "Nguoi gui loi moi da thoat."
                elif not accepted:
                    pass  # se gui tu choi ben ngoai lock
                elif challenger.room_id is not None or receiver.room_id is not None:
                    error_msg = "Mot trong hai nguoi choi da vao phong khac."
                else:
                    room_id = f"ROOM_{uuid.uuid4().hex[:6].upper()}"
                    room = GameRoom(room_id, challenger, receiver)
                    room.on_finish_callback = self._on_room_finished
                    # Gan room_id va role ngay trong self.lock de chan nguoi khac moi chen
                    challenger.room_id = room_id
                    challenger.role = PlayerRole.PLAYER_X
                    receiver.room_id = room_id
                    receiver.role = PlayerRole.PLAYER_O
                    self.rooms[room_id] = room
                    self._clear_challenges_for(challenger.username)
                    self._clear_challenges_for(receiver.username)

        if error_msg:
            receiver.send(Packet(MsgType.ERROR, {"msg": error_msg}))
            return

        if not accepted and challenger is not None:
            challenger.send(
                Packet(MsgType.CHALLENGE_RES, {"from_user": receiver.username, "accepted": False})
            )
            return

        assert room is not None and challenger is not None
        print(f"[{room.room_id}] Khoi tao phong: X={challenger.username}, O={receiver.username}")

        if hasattr(room, "start"):
            room.start()
        else:
            # Fallback khi server/room.py chua co ham start()
            snapshot = {
                "room_id": room.room_id,
                "player_x": room.player_x.username,
                "player_o": room.player_o.username,
                "current_turn": room.current_turn.value,
                "time_left": getattr(room, "time_left", getattr(room, "remaining_time", TURN_TIME_LIMIT)),
                "board": room.board.grid,
            }
            room.broadcast(Packet(MsgType.GAME_START, snapshot))

        self.broadcast_online_list()
        self.broadcast_room_list()

    def _on_room_finished(self, room: GameRoom, winner: str | None, reason: str) -> None:
        """Callback duoc GameRoom goi khi van dau ket thuc de luu DB va giai phong nguoi choi."""
        with self.lock:
            # Dam bao chi xu ly va luu DB dung 1 lan cho moi phong
            if self.rooms.get(room.room_id) is not room:
                return
            self.rooms.pop(room.room_id, None)
            room.is_active = False
            players_to_reset = [room.player_x, room.player_o, *list(room.spectators)]
            for p in players_to_reset:
                if p.room_id == room.room_id:
                    p.room_id = None
                    p.role = PlayerRole.NONE
                if not p.is_connected and self.players.get(p.username) is p:
                    self.players.pop(p.username, None)
            room.spectators.clear()
            moves_copy = list(getattr(room.board, "move_history", []))
            player_x_name = room.player_x.username
            player_o_name = room.player_o.username

        moves_json = json.dumps(moves_copy, ensure_ascii=False)
        try:
            self.repo.save_match(
                room_id=room.room_id,
                player_x=player_x_name,
                player_o=player_o_name,
                winner=winner or "DRAW",
                win_reason=reason,
                moves_json=moves_json,
            )
        except Exception as exc:
            print(f"[{room.room_id}] [DB ERROR] Loi luu lich su tran dau: {exc}")

        print(f"[{room.room_id}] Ket thuc: winner={winner or 'DRAW'}, reason={reason}")
        self.broadcast_online_list()
        self.broadcast_room_list()

    def _handle_disconnect(self, player: Player, channel: SocketChannel | None = None) -> None:
        room: GameRoom | None = None
        role: PlayerRole = PlayerRole.NONE

        with self.lock:
            # Neu player da reconnect bang socket moi thi bo qua su kien dong cua socket cu
            if channel is not None and player.channel is not channel:
                return

            player.is_connected = False
            self._clear_challenges_for(player.username)
            room = self.rooms.get(player.room_id or "")
            role = player.role

            if room is None or not room.is_active:
                if self.players.get(player.username) is player:
                    self.players.pop(player.username, None)
                room = None
            elif role == PlayerRole.SPECTATOR:
                if self.players.get(player.username) is player:
                    self.players.pop(player.username, None)

        # Goi vao room ben ngoai self.lock de tranh deadlock
        if room is not None:
            if role == PlayerRole.SPECTATOR:
                room.remove_spectator(player)
            elif hasattr(room, "handle_disconnect"):
                room.handle_disconnect(player)

        self.broadcast_online_list()
        self.broadcast_room_list()

    def broadcast_online_list(self) -> None:
        with self.lock:
            online_players = [p for p in self.players.values() if p.is_connected]
            users = [p.to_dict() for p in online_players]

        pkt = Packet(MsgType.ONLINE_LIST, {"users": users})
        for p in online_players:
            p.send(pkt)

    def broadcast_room_list(self) -> None:
        with self.lock:
            rooms_info = [
                {
                    "room_id": r.room_id,
                    "player_x": r.player_x.username,
                    "player_o": r.player_o.username,
                    "spectators": len(r.spectators),
                }
                for r in list(self.rooms.values())
                if r.is_active
            ]
            online_players = [p for p in self.players.values() if p.is_connected]

        pkt = Packet(MsgType.ROOM_LIST, {"rooms": rooms_info})
        for p in online_players:
            p.send(pkt)