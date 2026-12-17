import socket, base64, os, json, sys, time

class WS:
    def __init__(self, host, port, path):
        self.s = socket.create_connection((host, port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        head, rest = buf.split(b"\r\n\r\n", 1)
        assert b"101" in head.split(b"\r\n")[0], head
        self.buf = rest
    def _read(self, n):
        while len(self.buf) < n:
            d = self.s.recv(65536)
            if not d: raise EOFError()
            self.buf += d
        r, self.buf = self.buf[:n], self.buf[n:]
        return r
    def send(self, obj):
        data = json.dumps(obj).encode()
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126: hdr.append(0x80 | n)
        elif n < 65536: hdr.append(0x80 | 126); hdr += n.to_bytes(2, "big")
        else: hdr.append(0x80 | 127); hdr += n.to_bytes(8, "big")
        mask = os.urandom(4); hdr += mask
        self.s.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
    def recv(self, timeout=15):
        self.s.settimeout(timeout)
        frames = []
        while True:
            b1, b2 = self._read(2)
            fin = b1 & 0x80; op = b1 & 0x0f
            masked = b2 & 0x80; ln = b2 & 0x7f
            if ln == 126: ln = int.from_bytes(self._read(2), "big")
            elif ln == 127: ln = int.from_bytes(self._read(8), "big")
            mask = self._read(4) if masked else None
            payload = self._read(ln)
            if mask: payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if op == 9:  # ping -> pong
                self.s.sendall(bytes([0x8a, 0x80 | len(payload)]) + os.urandom(4))
                continue
            if op == 8: raise EOFError("close")
            frames.append(payload)
            if fin: break
        return b"".join(frames).decode("utf-8", "replace")

if __name__ == "__main__":
    ws = WS("192.168.1.101", 5666, "/websocket?type=main")
    req = {"reqid": "req0001", "req": "user.login", "user": "lang", "password": "<YOUR_FNOS_PASSWORD>", "stay": 2, "deviceType": 1, "deviceName": "linux", "did": "your-device-id"}
    ws.send(req)
    for i in range(3):
        try:
            print("RECV", ws.recv(10)[:800])
        except Exception as e:
            print("recv err", type(e).__name__, e); break
