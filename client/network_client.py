import queue
import socket
import threading
from common.packet import Packet, SocketChannel


class NetworkClient:
    """Quản lý kết nối TCP ở luồng nền và đẩy gói tin nhận được vào Queue."""
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.channel: SocketChannel | None = None
        self.incoming: queue.Queue[Packet] = queue.Queue()
        self.connected: bool = False

    def connect(self) -> bool:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((self.host, self.port))
            self.channel = SocketChannel(sock)
            self.connected = True
            t = threading.Thread(target=self._recv_loop, daemon=True)
            t.start()
            return True
        except OSError as e:
            print(f"[CLIENT] Khong the ket noi toi Server {self.host}:{self.port} ({e})")
            self.connected = False
            return False

    def _recv_loop(self) -> None:
        try:
            while self.connected and self.channel:
                packet = self.channel.recv_packet()
                self.incoming.put(packet)
        except (ConnectionError, OSError):
            self.connected = False

    def send(self, packet: Packet) -> None:
        if self.connected and self.channel:
            try:
                self.channel.send_packet(packet)
            except OSError:
                self.connected = False

    def get_packets(self) -> list[Packet]:
        packets = []
        while not self.incoming.empty():
            packets.append(self.incoming.get_nowait())
        return packets

    def close(self) -> None:
        self.connected = False
        if self.channel:
            self.channel.close()