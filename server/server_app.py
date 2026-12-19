import json
import socket
import threading
import uuid
from common.constants import DB_PATH, PORT, SERVER_BIND_HOST, MsgType, PlayerRole
from common.packet import Packet, SocketChannel
from server.database import MatchRepository
from server.player import Player
from server.room import GameRoom


class CaroServer:
    def __init__(self, host: str = SERVER_BIND_HOST, port: int = PORT):
        self.host = host
        self.port = port
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        self.players: dict[str, Player] = {}       # username -> Player
        self.rooms: dict[str, GameRoom] = {}       # room_id -> GameRoom
        self.pending_challenges: set[tuple[str, str]] = set()  # (challenger, target)
        self.repo = MatchRepository(DB_PATH)
        self.lock = threading.Lock()
        self.running = False

    def start(self) -> None:
        self.server_sock.bind((self.host, self.port))
        self.server_sock.listen(50)
        self.running = True
        print(f"[SERVER] Đang lắng nghe tại {self.host}:{self.port} ...")

        try:
            while self.running:
                client_sock, addr = self.server_sock.accept()
                print(f"[CONNECT] Kết nối mới từ {addr}")
                threading.Thread(
                    target=self._client_worker,
                    args=(client_sock, addr),
                    daemon=True,
                ).start()
        except KeyboardInterrupt:
            print("\n[SERVER] Đang tắt máy chủ...")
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
                    current_player = self._handle_login(channel, packet.data)
                elif current_player is None:
                    channel.send_packet(
                        Packet(MsgType.ERROR, {"msg": "Vui lòng đăng nhập trước."})
                    )
                else:
                    self._dispatch_packet(current_player, packet)
        except (ConnectionError, OSError, ValueError) as exc:
            print(f"[DISCONNECT] {addr} ngắt kết nối: {exc}")
        finally:
            if current_player is not None:
                self._handle_disconnect(current_player)
            channel.close()

    def _handle_login(self, channel: SocketChannel, data: dict) -> Player | None:
        username = str(data.get("username", "")).strip()
        if not username or len(username) > 20:
            channel.send_packet(
                Packet(MsgType.ERROR, {"msg": "Tên người chơi phải từ 1 đến 20 ký tự."})
            )
            return None

        reconnected_player: Player | None = None
        reconnected_room: GameRoom | None = None

        with self.lock:
            existing = self.players.get(username)
            # Khôi phục kết nối nếu người chơi đang trong thời gian giữ ghế 45s của phòng đấu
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
                        Packet(MsgType.ERROR, {"msg": f"Tên '{username}' đã có người sử dụng."})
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
            print(f"[RECONNECT] '{username}' đã quay lại phòng {reconnected_room.room_id}.")
            self.broadcast_online_list()
            return reconnected_player

        channel.send_packet(Packet(MsgType.LOGIN_OK, {"username": username}))
        print(f"[LOGIN] '{username}' đã vào sảnh.")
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
            room = self.rooms.get(player.room_id or "")
            if room:
                room.handle_move(player, int(data.get("row", -1)), int(data.get("col", -1)))
        elif t == MsgType.LEAVE_ROOM:
            room = self.rooms.get(player.room_id or "")
            if room and hasattr(room, "handle_player_leave"):
                room.handle_player_leave(player)
        elif t == MsgType.SPECTATE_JOIN:
            room = self.rooms.get(str(data.get("room_id", "")))
            if room and room.is_active and player.room_id is None:
                room.add_spectator(player)
                self.broadcast_online_list()
                self.broadcast_room_list()
            else:
                player.send(Packet(MsgType.ERROR, {"msg": "Phòng không tồn tại hoặc đã kết thúc."}))
        elif t == MsgType.SPECTATE_LEAVE:
            room = self.rooms.get(player.room_id or "")
            if room:
                room.remove_spectator(player)
                self.broadcast_online_list()
                self.broadcast_room_list()
        elif t == MsgType.HISTORY_REQ:
            matches = self.repo.get_recent_matches(limit=20)
            player.send(Packet(MsgType.HISTORY_RES, {"matches": matches}))
        else:
            player.send(Packet(MsgType.ERROR, {"msg": f"Lệnh không hỗ trợ: {t.value}"}))

    def _handle_challenge_req(self, sender: Player, data: dict) -> None:
        target_name = str(data.get("to_user", "")).strip()
        if not target_name:
            sender.send(Packet(MsgType.ERROR, {"msg": "Thiếu tên người chơi cần thách đấu."}))
            return
        if target_name == sender.username:
            sender.send(Packet(MsgType.ERROR, {"msg": "Không thể tự thách đấu chính mình."}))
            return

        err_msg: str | None = None
        target: Player | None = None

        with self.lock:
            target = self.players.get(target_name)
            if not sender.is_connected or sender.room_id is not None:
                err_msg = "Bạn đang ở trong phòng khác, không thể thách đấu."
            elif not target or not target.is_connected or target.room_id is not None:
                err_msg = "Người chơi không khả dụng hoặc đang bận."
            elif (sender.username, target_name) in self.pending_challenges:
                err_msg = f"Bạn đã gửi lời mời tới '{target_name}' rồi, vui lòng chờ phản hồi."
            else:
                self.pending_challenges.add((sender.username, target_name))

        if err_msg or target is None:
            sender.send(Packet(MsgType.ERROR, {"msg": err_msg or "Người chơi không khả dụng."}))
            return

        sent = target.send(
            Packet(MsgType.CHALLENGE_REQ, {"from_user": sender.username, "to_user": target_name})
        )
        if not sent:
            with self.lock:
                self.pending_challenges.discard((sender.username, target_name))
            sender.send(Packet(MsgType.ERROR, {"msg": f"'{target_name}' vừa mất kết nối."}))
            return

        print(f"[CHALLENGE] '{sender.username}' -> '{target_name}'")

    def _handle_challenge_res(self, receiver: Player, data: dict) -> None:
        challenger_name = str(data.get("from_user", "")).strip()
        accepted = bool(data.get("accepted", False))
        if not challenger_name or challenger_name == receiver.username:
            receiver.send(Packet(MsgType.ERROR, {"msg": "Phản hồi thách đấu không hợp lệ."}))
            return

        err_msg: str | None = None
        rejected_target: Player | None = None
        room: GameRoom | None = None

        with self.lock:
            pair = (challenger_name, receiver.username)
            if pair not in self.pending_challenges:
                err_msg = "Lời mời thách đấu không tồn tại hoặc đã hết hạn."
            else:
                self.pending_challenges.discard(pair)
                challenger = self.players.get(challenger_name)
                if not challenger or not challenger.is_connected:
                    err_msg = f"'{challenger_name}' đã rời khỏi sảnh chờ."
                elif not accepted:
                    rejected_target = challenger
                elif challenger.room_id is not None or receiver.room_id is not None:
                    err_msg = "Một trong hai người chơi đã vào phòng khác."
                else:
                    room_id = f"ROOM_{uuid.uuid4().hex[:6].upper()}"
                    while room_id in self.rooms:
                        room_id = f"ROOM_{uuid.uuid4().hex[:6].upper()}"

                    # Người mời cầm X (đi trước), người nhận cầm O (BR-01)
                    challenger.room_id = room_id
                    challenger.role = PlayerRole.PLAYER_X
                    receiver.room_id = room_id
                    receiver.role = PlayerRole.PLAYER_O

                    busy = {challenger.username, receiver.username}
                    self.pending_challenges = {
                        p for p in self.pending_challenges
                        if p[0] not in busy and p[1] not in busy
                    }

                    room = GameRoom(room_id, challenger, receiver)
                    room.on_finish_callback = self._on_room_finished
                    self.rooms[room_id] = room

        if err_msg:
            receiver.send(Packet(MsgType.ERROR, {"msg": err_msg}))
            return

        if rejected_target is not None:
            rejected_target.send(
                Packet(MsgType.CHALLENGE_RES, {"from_user": receiver.username, "accepted": False})
            )
            print(f"[CHALLENGE] '{receiver.username}' đã từ chối '{challenger_name}'.")
            return

        if room is not None:
            print(f"[ROOM] Tạo phòng {room.room_id}: {room.player_x.username} (X) vs {room.player_o.username} (O)")
            if hasattr(room, "start"):
                room.start()
            else:
                self._send_game_start(room)
            self.broadcast_online_list()
            self.broadcast_room_list()

    def _send_game_start(self, room: GameRoom) -> None:
        base = {
            "room_id": room.room_id,
            "player_x": room.player_x.username,
            "player_o": room.player_o.username,
            "current_turn": room.current_turn.value,
            "turn_time_limit": room.remaining_time,
            "board_size": room.board.size,
            "is_spectator": False,
        }
        room.player_x.send(
            Packet(MsgType.GAME_START, {**base, "your_role": PlayerRole.PLAYER_X.value})
        )
        room.player_o.send(
            Packet(MsgType.GAME_START, {**base, "your_role": PlayerRole.PLAYER_O.value})
        )

    def _on_room_finished(self, room: GameRoom, winner: str | None, reason: str) -> None:
        """Callback được GameRoom gọi khi ván đấu kết thúc để lưu DB và giải phóng người chơi."""
        moves_json = json.dumps(getattr(room.board, "move_history", []), ensure_ascii=False)
        self.repo.save_match(
            room_id=room.room_id,
            player_x=room.player_x.username,
            player_o=room.player_o.username,
            winner=winner or "DRAW",
            win_reason=reason,
            moves_json=moves_json,
        )
        with self.lock:
            self.rooms.pop(room.room_id, None)
            for p in (room.player_x, room.player_o, *list(room.spectators)):
                p.room_id = None
                p.role = PlayerRole.NONE
                if not p.is_connected:
                    self.players.pop(p.username, None)
            room.spectators.clear()

        self.broadcast_online_list()
        self.broadcast_room_list()

    def _handle_disconnect(self, player: Player) -> None:
        with self.lock:
            player.is_connected = False
            room = self.rooms.get(player.room_id or "")
            self.pending_challenges = {
                pair for pair in self.pending_challenges
                if player.username not in pair
            }

            if room is None or not room.is_active:
                if self.players.get(player.username) is player:
                    self.players.pop(player.username, None)
            elif player.role == PlayerRole.SPECTATOR:
                room.remove_spectator(player)
                if self.players.get(player.username) is player:
                    self.players.pop(player.username, None)
            else:
                if hasattr(room, "handle_disconnect"):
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
                for r in self.rooms.values()
                if r.is_active
            ]
            pkt = Packet(MsgType.ROOM_LIST, {"rooms": rooms_info})
            for p in list(self.players.values()):
                if p.is_connected:
                    p.send(pkt)