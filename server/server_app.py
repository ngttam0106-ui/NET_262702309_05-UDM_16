import json
import socket
import threading
import uuid

from common.constants import (
    DB_PATH,
    PORT,
    RECONNECT_TIMEOUT,
    SERVER_BIND_HOST,
    MsgType,
    PlayerRole,
)
from common.packet import Packet, SocketChannel
from server.database import MatchRepository
from server.player import Player
from server.room import GameRoom


class CaroServer:
    def __init__(self, host: str = SERVER_BIND_HOST, port: int = PORT, db_path: str = DB_PATH):
        self.host = host
        self.port = port
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        self.players: dict[str, Player] = {}                  # username -> Player
        self.rooms: dict[str, GameRoom] = {}                  # room_id -> GameRoom
        self.pending_challenges: set[tuple[str, str]] = set() # (challenger, target)
        self._reconnect_timers: dict[str, threading.Timer] = {}
        self.repo = MatchRepository(db_path)
        self.lock = threading.Lock()
        self.running = False

    def start(self) -> None:
        self.server_sock.bind((self.host, self.port))
        self.port = self.server_sock.getsockname()[1]
        self.server_sock.listen(50)
        self.running = True
        print(f"[SERVER] Dang lang nghe tai {self.host}:{self.port} ...")

        try:
            while self.running:
                try:
                    client_sock, addr = self.server_sock.accept()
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
        with self.lock:
            timers = list(self._reconnect_timers.values())
            self._reconnect_timers.clear()
            active_rooms = list(self.rooms.values())
            self.rooms.clear()
            for r in active_rooms:
                with r.lock:
                    r.is_active = False
        for t in timers:
            t.cancel()
        try:
            self.server_sock.close()
        except OSError:
            pass

    def _clear_challenges_for(self, username: str) -> None:
        """Goi khi da giu self.lock: xoa moi loi moi thach dau lien quan den username."""
        self.pending_challenges = {
            pair for pair in self.pending_challenges if username not in pair
        }

    def _client_worker(self, client_sock: socket.socket, addr: tuple) -> None:
        channel = SocketChannel(client_sock)
        current_player: Player | None = None

        try:
            while self.running:
                packet = channel.recv_packet()
                if packet.type in (MsgType.LOGIN, MsgType.RECONNECT):
                    new_player = self._handle_login(
                        channel,
                        packet.data,
                        is_reconnect=(packet.type == MsgType.RECONNECT),
                    )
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

    def _handle_login(
        self, channel: SocketChannel, data: dict, is_reconnect: bool = False
    ) -> Player | None:
        username = str(data.get("username", "")).strip()
        if not username or len(username) > 20:
            channel.send_packet(
                Packet(MsgType.ERROR, {"msg": "Ten nguoi choi phai tu 1 den 20 ky tu."})
            )
            return None

        reconnected_player: Player | None = None
        reconnected_room: GameRoom | None = None
        old_channel: SocketChannel | None = None
        fallback_timer: threading.Timer | None = None
        player: Player | None = None

        with self.lock:
            existing = self.players.get(username)
            # Khoi phuc ket noi neu nguoi choi dang trong thoi gian giu ghe 45s
            if (
                existing is not None
                and not existing.is_connected
                and existing.room_id
                and existing.role in (PlayerRole.PLAYER_X, PlayerRole.PLAYER_O)
            ):
                room = self.rooms.get(existing.room_id)
                if room is not None:
                    with room.lock:
                        if room.is_active:
                            old_channel = existing.channel
                            existing.channel = channel
                            existing.is_connected = True
                            fallback_timer = self._reconnect_timers.pop(username, None)
                            reconnected_player = existing
                            reconnected_room = room

            if reconnected_player is None:
                if is_reconnect:
                    channel.send_packet(
                        Packet(
                            MsgType.ERROR,
                            {"msg": "Khong con phien dau nao de ket noi lai."},
                        )
                    )
                    return None
                if existing is not None and existing.is_connected:
                    channel.send_packet(
                        Packet(MsgType.ERROR, {"msg": f"Ten '{username}' da co nguoi su dung."})
                    )
                    return None

                player = Player(username=username, channel=channel)
                self.players[username] = player

        if fallback_timer is not None:
            fallback_timer.cancel()
        if old_channel is not None and old_channel is not channel:
            old_channel.close()

        if reconnected_player is not None and reconnected_room is not None:
            with reconnected_room.lock:
                still_active = reconnected_room.is_active
            if not still_active:
                channel.send_packet(
                    Packet(MsgType.LOGIN_OK, {"username": username, "reconnected": False})
                )
                channel.send_packet(
                    Packet(MsgType.ERROR, {"msg": "Phong dau da ket thuc truoc khi ket noi lai."})
                )
                self.broadcast_online_list()
                self.broadcast_room_list()
                return reconnected_player

            channel.send_packet(
                Packet(MsgType.LOGIN_OK, {"username": username, "reconnected": True})
            )
            if hasattr(reconnected_room, "handle_reconnect"):
                reconnected_room.handle_reconnect(reconnected_player)
            elif hasattr(reconnected_room, "get_snapshot"):
                snap = dict(reconnected_room.get_snapshot())
                snap["role"] = reconnected_player.role.value
                reconnected_player.send(Packet(MsgType.FULL_STATE_SYNC, snap))

            with reconnected_room.lock:
                joined_ok = reconnected_room.is_active
            if not joined_ok:
                channel.send_packet(
                    Packet(MsgType.ERROR, {"msg": "Phong dau da ket thuc khi dang ket noi lai."})
                )
            else:
                print(f"[RECONNECT] '{username}' da quay lai phong {reconnected_room.room_id}.")
            self.broadcast_online_list()
            return reconnected_player

        channel.send_packet(Packet(MsgType.LOGIN_OK, {"username": username}))
        print(f"[LOGIN] '{username}' da vao sanh.")
        self.broadcast_online_list()
        self.broadcast_room_list()
        return player

    def _dispatch_packet(self, player: Player, packet: Packet) -> None:
        t = packet.type
        data = packet.data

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
                if player.room_id == room.room_id:
                    with self.lock:
                        self._clear_challenges_for(player.username)
                    self.broadcast_online_list()
                    self.broadcast_room_list()
            else:
                player.send(
                    Packet(MsgType.ERROR, {"msg": "Phong khong ton tai hoac da ket thuc."})
                )
        elif t == MsgType.SPECTATE_LEAVE:
            with self.lock:
                room = self.rooms.get(player.room_id or "")
                is_spec = player.role == PlayerRole.SPECTATOR
            if room and is_spec:
                room.remove_spectator(player)
                self.broadcast_online_list()
                self.broadcast_room_list()
        elif t == MsgType.HISTORY_REQ:
            self._handle_history_req(player, data)
        else:
            player.send(Packet(MsgType.ERROR, {"msg": f"Lenh khong ho tro: {t.value}"}))

    def _handle_challenge_req(self, sender: Player, data: dict) -> None:
        target_name = str(data.get("to_user", "")).strip()
        if not target_name or target_name == sender.username:
            return
        error_msg = "Nguoi choi khong kha dung hoac dang ban."
        with self.lock:
            target = self.players.get(target_name)
            if (
                not target
                or not target.is_connected
                or target.room_id is not None
                or sender.room_id is not None
            ):
                target = None
            elif (sender.username, target_name) in self.pending_challenges:
                target = None
                error_msg = "Ban da gui loi moi toi nguoi choi nay roi."
            else:
                self.pending_challenges.add((sender.username, target_name))
        if target is None:
            sender.send(Packet(MsgType.ERROR, {"msg": error_msg}))
            return
        target.send(
            Packet(MsgType.CHALLENGE_REQ, {"from_user": sender.username, "to_user": target_name})
        )

    def _handle_challenge_res(self, receiver: Player, data: dict) -> None:
        challenger_name = str(data.get("from_user", "")).strip()
        accepted = bool(data.get("accepted", False))
        pair = (challenger_name, receiver.username)
        error_msg: str | None = None
        room: GameRoom | None = None
        declined_target: Player | None = None

        with self.lock:
            if pair not in self.pending_challenges:
                error_msg = "Khong co loi moi thach dau hop le."
            else:
                self.pending_challenges.discard(pair)
                challenger = self.players.get(challenger_name)
                if not challenger or not challenger.is_connected:
                    error_msg = "Nguoi thach dau da ngat ket noi."
                elif not accepted:
                    declined_target = challenger
                elif challenger.room_id is not None or receiver.room_id is not None:
                    error_msg = "Mot trong hai nguoi choi da vao phong khac."
                else:
                    room_id = f"ROOM_{uuid.uuid4().hex[:6].upper()}"
                    room = GameRoom(room_id, challenger, receiver)
                    room.on_finish_callback = self._on_room_finished
                    challenger.room_id = room_id
                    challenger.role = PlayerRole.PLAYER_X
                    receiver.room_id = room_id
                    receiver.role = PlayerRole.PLAYER_O
                    self.rooms[room_id] = room
                    self._clear_challenges_for(challenger.username)
                    self._clear_challenges_for(receiver.username)

        if error_msg is not None:
            receiver.send(Packet(MsgType.ERROR, {"msg": error_msg}))
            return
        if declined_target is not None:
            declined_target.send(
                Packet(MsgType.CHALLENGE_RES, {"from_user": receiver.username, "accepted": False})
            )
            return
        if room is not None:
            print(
                f"[{room.room_id}] Khoi tao phong: X={room.player_x.username}, O={room.player_o.username}"
            )
            if hasattr(room, "start"):
                room.start()
            self.broadcast_online_list()
            self.broadcast_room_list()

    def _handle_move(self, player: Player, data: dict) -> None:
        with self.lock:
            room = self.rooms.get(player.room_id or "")
            role = player.role

        if room is None or not room.is_active:
            player.send(Packet(MsgType.ERROR, {"msg": "Ban hien khong o trong phong dau nao."}))
            return
        if role not in (PlayerRole.PLAYER_X, PlayerRole.PLAYER_O):
            player.send(Packet(MsgType.ERROR, {"msg": "Khan gia khong duoc phep danh co."}))
            return

        row = data.get("row")
        col = data.get("col")
        if type(row) is not int or type(col) is not int:
            player.send(Packet(MsgType.ERROR, {"msg": "Toa do nuoc di khong hop le."}))
            return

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

        if role not in (PlayerRole.PLAYER_X, PlayerRole.PLAYER_O):
            return

        print(f"[{room.room_id}] '{player.username}' da roi phong (SURRENDER).")
        if hasattr(room, "handle_player_leave"):
            room.handle_player_leave(player)
        else:
            # Fallback khi server/room.py chua tich hop handle_player_leave()
            should_finish = False
            winner = ""
            with room.lock:
                if room.is_active:
                    room.is_active = False
                    winner = (
                        room.player_o.username
                        if role == PlayerRole.PLAYER_X
                        else room.player_x.username
                    )
                    should_finish = True
            if should_finish:
                room.broadcast(
                    Packet(MsgType.GAME_OVER, {"winner": winner, "reason": "SURRENDER"})
                )
                self._on_room_finished(room, winner, "SURRENDER")

    def _handle_history_req(self, player: Player, data: dict) -> None:
        try:
            limit = int(data.get("limit", 20))
        except (TypeError, ValueError):
            limit = 20
        limit = max(1, min(limit, 100))
        try:
            matches = self.repo.get_recent_matches(limit=limit)
        except Exception as exc:
            player.send(Packet(MsgType.ERROR, {"msg": f"Khong doc duoc lich su: {exc}"}))
            return
        player.send(Packet(MsgType.HISTORY_RES, {"matches": matches}))

    def _expire_reconnect(self, username: str, room_id: str) -> None:
        """Fallback timeout 45s neu room.py khong tu cai handle_disconnect()."""
        winner: str | None = None
        room: GameRoom | None = None
        with self.lock:
            self._reconnect_timers.pop(username, None)
            player = self.players.get(username)
            room = self.rooms.get(room_id)
            if not player or player.is_connected or not room:
                return
            with room.lock:
                if not room.is_active:
                    return
                room.is_active = False
                winner = (
                    room.player_o.username
                    if player.role == PlayerRole.PLAYER_X
                    else room.player_x.username
                )
        if winner is not None and room is not None:
            room.broadcast(
                Packet(MsgType.GAME_OVER, {"winner": winner, "reason": "DISCONNECT_TIMEOUT"})
            )
            self._on_room_finished(room, winner, "DISCONNECT_TIMEOUT")

    def _on_room_finished(self, room: GameRoom, winner: str | None, reason: str) -> None:
        """Callback duoc GameRoom goi khi van dau ket thuc de luu DB va giai phong nguoi choi."""
        timers_to_cancel: list[threading.Timer] = []
        with self.lock:
            # Dam bao chi xu ly va luu DB dung 1 lan cho moi phong
            if self.rooms.get(room.room_id) is not room:
                return
            self.rooms.pop(room.room_id, None)
            with room.lock:
                room.is_active = False
                players_to_reset = [room.player_x, room.player_o, *list(room.spectators)]
                room.spectators.clear()
                moves_copy = list(getattr(room.board, "move_history", []))
                player_x_name = room.player_x.username
                player_o_name = room.player_o.username
            for p in players_to_reset:
                timer = self._reconnect_timers.pop(p.username, None)
                if timer is not None:
                    timers_to_cancel.append(timer)
                if p.room_id == room.room_id:
                    p.room_id = None
                    p.role = PlayerRole.NONE
                if not p.is_connected and self.players.get(p.username) is p:
                    self.players.pop(p.username, None)

        for timer in timers_to_cancel:
            timer.cancel()

        print(f"[{room.room_id}] Ket thuc: winner={winner or 'DRAW'}, reason={reason}")
        try:
            moves_json = json.dumps(moves_copy, ensure_ascii=False)
            self.repo.save_match(
                room_id=room.room_id,
                player_x=player_x_name,
                player_o=player_o_name,
                winner=winner or "DRAW",
                win_reason=reason,
                moves_json=moves_json,
            )
        except Exception as exc:
            print(f"[DB ERROR] Khong luu duoc tran {room.room_id}: {exc}")

        self.broadcast_online_list()
        self.broadcast_room_list()

    def _handle_disconnect(
        self, player: Player, channel: SocketChannel | None = None
    ) -> None:
        room: GameRoom | None = None
        is_spectator = False
        fallback_timer: threading.Timer | None = None

        with self.lock:
            # Chan truong hop socket cu dong muon lam rot ket noi moi vua reconnect
            if channel is not None and player.channel is not channel:
                return
            player.is_connected = False
            self._clear_challenges_for(player.username)
            room = self.rooms.get(player.room_id or "")

            room_active = False
            if room is not None:
                with room.lock:
                    room_active = room.is_active

            if room is None or not room_active:
                old_timer = self._reconnect_timers.pop(player.username, None)
                if old_timer is not None:
                    old_timer.cancel()
                if self.players.get(player.username) is player:
                    self.players.pop(player.username, None)
                room = None
            elif player.role == PlayerRole.SPECTATOR:
                is_spectator = True
                if self.players.get(player.username) is player:
                    self.players.pop(player.username, None)
            elif player.role in (PlayerRole.PLAYER_X, PlayerRole.PLAYER_O):
                # Giu ten trong self.players de cho RECONNECT_TIMEOUT (45s)
                if not hasattr(room, "handle_disconnect"):
                    old = self._reconnect_timers.pop(player.username, None)
                    if old is not None:
                        old.cancel()
                    fallback_timer = threading.Timer(
                        RECONNECT_TIMEOUT,
                        self._expire_reconnect,
                        args=(player.username, room.room_id),
                    )
                    fallback_timer.daemon = True
                    self._reconnect_timers[player.username] = fallback_timer

        if is_spectator and room is not None:
            room.remove_spectator(player)
        elif room is not None and hasattr(room, "handle_disconnect"):
            room.handle_disconnect(player)
        elif fallback_timer is not None and room is not None:
            fallback_timer.start()
            opponent = (
                room.player_o if player.role == PlayerRole.PLAYER_X else room.player_x
            )
            opponent.send(
                Packet(
                    MsgType.OPPONENT_DISCONNECTED,
                    {"username": player.username, "timeout": RECONNECT_TIMEOUT},
                )
            )

        self.broadcast_online_list()
        self.broadcast_room_list()

    def broadcast_online_list(self) -> None:
        with self.lock:
            online_players = [p for p in self.players.values() if p.is_connected]
            users = []
            for p in online_players:
                if hasattr(p, "to_dict"):
                    users.append(p.to_dict())
                else:
                    if p.room_id is None:
                        status = "Rảnh"
                    elif p.role == PlayerRole.SPECTATOR:
                        status = "Đang xem"
                    else:
                        status = "Đang đấu"
                    users.append({"username": p.username, "status": status})

        pkt = Packet(MsgType.ONLINE_LIST, {"users": users})
        for p in online_players:
            p.send(pkt)

    def broadcast_room_list(self) -> None:
        with self.lock:
            rooms_snapshot = list(self.rooms.values())
            recipients = [p for p in self.players.values() if p.is_connected]

        rooms_info = []
        for r in rooms_snapshot:
            with r.lock:
                if r.is_active:
                    rooms_info.append(
                        {
                            "room_id": r.room_id,
                            "player_x": r.player_x.username,
                            "player_o": r.player_o.username,
                            "spectators": len(r.spectators),
                        }
                    )

        pkt = Packet(MsgType.ROOM_LIST, {"rooms": rooms_info})
        for p in recipients:
            p.send(pkt)