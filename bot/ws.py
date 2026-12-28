"""Minimal WebSocket client (RFC 6455) on the standard library, for read-only market-data streams.

Python has no WebSocket client built in and the project keeps to the standard library, so this does
just what a market-data reader needs: a TLS handshake with extra headers (API-key signing), text
frames out (masked, as clients must), text/binary frames in (with continuation frames), answering
pings, and noticing a close. No compression extension is requested, so frames arrive uncompressed.
"""
import base64
import hashlib
import os
import socket
import struct
import time

from .net import _CTX

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class Closed(Exception):
    pass


class WebSocket:
    def __init__(self, host, path, headers=None, timeout=10, port=443):
        raw = socket.create_connection((host, port), timeout=timeout)
        self.sock = _CTX.wrap_socket(raw, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        lines = [f"GET {path} HTTP/1.1", f"Host: {host}", "Upgrade: websocket", "Connection: Upgrade",
                 f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13", "User-Agent: prop-edge/0.1"]
        lines += [f"{k}: {v}" for k, v in (headers or {}).items()]
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise Closed("connection closed during the handshake")
            resp += chunk
            if len(resp) > 65536:
                raise Closed("handshake reply too long")
        head, rest = resp.split(b"\r\n\r\n", 1)
        self.last_frame = time.time()           # any frame, pings and pongs included (a quiet feed is still alive)
        self.buf = bytearray(rest)              # deleting from a bytearray's front is cheap; Kalshi sends ~1,000 frames a second
        status, *hdr = head.decode(errors="replace").split("\r\n")
        if " 101 " not in status + " ":
            raise Closed(f"handshake refused: {status} {self.buf[:300]!r}")
        got = {k.strip().lower(): v.strip() for k, v in (h.split(":", 1) for h in hdr if ":" in h)}
        want = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
        if got.get("sec-websocket-accept") != want:
            raise Closed("handshake reply did not match our key")

    def settimeout(self, t):
        self.sock.settimeout(t)

    def _send_frame(self, opcode, payload=b""):
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, text):
        self._send_frame(0x1, text.encode())

    def _exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise Closed("connection closed")
            self.buf += chunk
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def recv(self):
        """The next text (str) or binary (bytes) message. Answers pings; raises Closed on a close frame.
        A socket timeout propagates as socket.timeout / TimeoutError."""
        parts, kind = [], None
        while True:
            b1, b2 = self._exact(2)
            fin, opcode, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            mask = self._exact(4) if b2 & 0x80 else None
            data = self._exact(n)
            self.last_frame = time.time()
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:                       # ping: answer, keep reading
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:                       # pong
                continue
            if opcode == 0x8:
                code = struct.unpack(">H", data[:2])[0] if len(data) >= 2 else None
                raise Closed(f"server closed the connection ({code}: {data[2:200]!r})")
            if opcode in (0x1, 0x2):
                kind, parts = opcode, [data]
            elif opcode == 0x0:
                parts.append(data)
            if fin and kind:
                msg = b"".join(parts)
                return msg.decode() if kind == 0x1 else msg

    def ping(self):
        self._send_frame(0x9, b"keepalive")

    def close(self):
        try:
            self._send_frame(0x8, struct.pack(">H", 1000))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
