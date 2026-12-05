#!/usr/bin/env python3
import os, socket, struct, sys

def send(sock, req_id, req_type, payload: str):
    data = struct.pack("<ii", req_id, req_type) + payload.encode("utf-8") + b"\x00\x00"
    sock.sendall(struct.pack("<i", len(data)) + data)

def recv(sock) -> bytes:
    raw = sock.recv(4)
    if not raw:
        return b""
    (length,) = struct.unpack("<i", raw)
    data = b""
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            break
        data += chunk
    return data

def rcon(host: str, port: int, password: str, cmd: str) -> str:
    s = socket.create_connection((host, port), timeout=8)
    try:
        send(s, 1, 3, password)
        recv(s)
        send(s, 2, 2, cmd)
        return recv(s)[8:].decode("utf-8", "ignore").rstrip("\x00")
    finally:
        s.close()

host = os.environ.get("MC_RCON_HOST", "127.0.0.1")
port = int(os.environ.get("MC_RCON_PORT", "25575"))
password = os.environ["MC_RCON_PASSWORD"]
for cmd in sys.argv[1:]:
    try:
        print(f"{cmd} => {rcon(host, port, password, cmd)}")
    except Exception as e:
        print(f"{cmd} => ERR {type(e).__name__}: {e}")
