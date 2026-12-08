from common.constants import PlayerRole
from common.packet import Packet, SocketChannel


class Player:
    def __init__(self, username: str, channel: SocketChannel):
        self.username = username
        self.channel = channel
        self.room_id: str | None = None
        self.role: PlayerRole = PlayerRole.NONE
        self.is_connected: bool = True

    def send(self, packet: Packet) -> bool:
        if not self.is_connected:
            return False
        try:
            self.channel.send_packet(packet)
            return True
        except OSError:
            self.is_connected = False
            return False