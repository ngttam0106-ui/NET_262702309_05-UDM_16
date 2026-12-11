import json
import socket
import struct
import threading
from common.constants import MsgType


class Packet:
    def __init__(self, msg_type: MsgType | str, data: dict | None = None):
        self.type = MsgType(msg_type)
        self.data = data or {}

    def to_bytes(self) -> bytes:
        payload = json.dumps(
            {"type": self.type.value, "data": self.data},
            ensure_ascii=False,
        ).encode("utf-8")
        header = struct.pack("!I", len(payload))
        return header + payload

    @classmethod
    def from_json(cls, raw_str: str) -> "Packet":
        obj = json.loads(raw_str)
        return cls(MsgType(obj["type"]), obj.get("data", {}))


class SocketChannel:
    """Lớp bọc TCP Socket an toàn đa luồng với header 4 byte độ dài."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self._send_lock = threading.Lock()

    def send_packet(self, packet: Packet) -> None:
        raw = packet.to_bytes()
        with self._send_lock:
            self.sock.sendall(raw)

    def recv_packet(self) -> Packet:
        header = self._recv_exact(4)
        (length,) = struct.unpack("!I", header)
        if length <= 0 or length > 5_000_000:
            raise ValueError(f"Kích thước gói tin không hợp lệ: {length}")
        payload = self._recv_exact(length)
        return Packet.from_json(payload.decode("utf-8"))

    def _recv_exact(self, num_bytes: int) -> bytes:
        buf = bytearray()
        while len(buf) < num_bytes:
            chunk = self.sock.recv(num_bytes - len(buf))
            if not chunk:
                raise ConnectionError("Kết nối TCP đã đóng.")
            buf.extend(chunk)
        return bytes(buf)

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass