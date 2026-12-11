from common.constants import PlayerRole
from common.packet import Packet, SocketChannel


class Player:
    def __init__(self, username: str, channel: SocketChannel):
        self.username: str = username
        self.channel: SocketChannel = channel
        self.room_id: str | None = None
        self.role: PlayerRole = PlayerRole.NONE
        self.is_connected: bool = True

    @property
    def status(self) -> str:
        """Xác định trạng thái hiện tại của người chơi ở sảnh chờ."""
        if self.room_id is None:
            return "Rảnh"
        if self.role == PlayerRole.SPECTATOR:
            return "Đang xem"
        return "Đang đấu"

    def to_dict(self) -> dict:
        """Chuyển thông tin người chơi thành dict để đóng gói JSON."""
        return {
            "username": self.username,
            "status": self.status,
        }

    def send(self, packet: Packet) -> bool:
        if not self.is_connected:
            return False
        try:
            self.channel.send_packet(packet)
            return True
        except OSError:
            self.is_connected = False
            return False