#!/usr/bin/env python3
"""Worker service for lab 4: horizontally scalable task digest.

Each replica:
  * serves an HTTP API (port 8080),
  * enqueues tasks into a Redis broker (list "tasks"),
  * consumes tasks from the queue, computes SHA256 and stores the
    result in the broker (hash "result:<id>"), tagged with the replica id.

Uses only the Python standard library (a minimal RESP client is included).
"""

import hashlib
import json
import os
import socket
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WORKER_ID = os.environ.get("HOSTNAME", socket.gethostname())
REDIS_HOST = os.environ.get("REDIS_HOST", "broker")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
QUEUE = "tasks"
LISTEN_PORT = int(os.environ.get("PORT", "8080"))


class RedisError(Exception):
    pass


class Redis:
    """Minimal Redis client (RESP protocol) with one connection per thread.

    Blocking commands (BLPOP) must not hold a shared lock, otherwise other
    threads (HTTP handlers) starve; hence thread-local connections.
    """

    def __init__(self, host, port):
        self._host, self._port = host, port
        self._local = threading.local()

    @property
    def _sock(self):
        return getattr(self._local, "sock", None)

    @_sock.setter
    def _sock(self, value):
        self._local.sock = value

    @property
    def _buf(self):
        return getattr(self._local, "buf", b"")

    @_buf.setter
    def _buf(self, value):
        self._local.buf = value

    def command(self, *args):
        if self._sock is None:
            self._connect()
        try:
            return self._call(args)
        except (OSError, RedisError):
            self._close()
            self._connect()
            return self._call(args)

    def _connect(self):
        sock = socket.create_connection((self._host, self._port), timeout=10)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock, self._buf = sock, b""

    def _close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None

    def _call(self, args):
        parts = [str(a) for a in args]
        payload = "*%d\r\n" % len(parts)
        payload += "".join("$%d\r\n%s\r\n" % (len(p), p) for p in parts)
        self._sock.sendall(payload.encode())
        return self._reply()

    def _reply(self):
        line = self._line()
        kind, rest = line[:1], line[1:]
        if kind == b"+":
            return rest.decode()
        if kind == b"-":
            raise RedisError(rest.decode())
        if kind == b":":
            return int(rest)
        if kind == b"$":
            n = int(rest)
            if n == -1:
                return None
            return self._exact(n + 2)[:n]
        if kind == b"*":
            n = int(rest)
            if n == -1:
                return None
            return [self._reply() for _ in range(n)]
        raise RedisError("unexpected reply: %r" % line)

    def _line(self):
        while b"\r\n" not in self._buf:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise OSError("connection closed")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\r\n", 1)
        return line

    def _exact(self, n):
        while len(self._buf) < n:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise OSError("connection closed")
            self._buf += chunk
        data, self._buf = self._buf[:n], self._buf[n:]
        return data


REDIS = Redis(REDIS_HOST, REDIS_PORT)


def consume_tasks():
    """Background consumer: pull tasks from the broker and process them."""
    while True:
        try:
            reply = REDIS.command("BLPOP", QUEUE, 2)
            if not reply:
                continue
            task = json.loads(reply[1].decode())
            digest = hashlib.sha256(task["data"].encode()).hexdigest()
            REDIS.command("HSET", "result:" + task["id"],
                          "sha256", digest, "worker", WORKER_ID)
        except Exception:
            import time
            time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self._send(200, {
                "service": "task-digest",
                "worker": WORKER_ID,
                "endpoints": {
                    "GET /healthz": "health check",
                    "POST /task {\"data\": \"...\"}": "enqueue a task",
                    "GET /result/<id>": "fetch task result",
                },
            })
        elif self.path == "/healthz":
            self._send(200, {"status": "ok", "worker": WORKER_ID})
        elif self.path.startswith("/result/"):
            task_id = self.path[len("/result/"):]
            fields = REDIS.command("HGETALL", "result:" + task_id)
            if not fields:
                self._send(404, {"error": "task not found"})
                return
            result = {fields[i].decode(): fields[i + 1].decode()
                      for i in range(0, len(fields), 2)}
            self._send(200, {"task_id": task_id, **result})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/task":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")["data"]
            if not isinstance(data, str):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            self._send(400, {"error": "expect JSON {\"data\": \"...\"}"})
            return
        task_id = uuid.uuid4().hex
        REDIS.command("RPUSH", QUEUE, json.dumps({"id": task_id, "data": data}))
        self._send(201, {"task_id": task_id, "queued_by": WORKER_ID})

    def log_message(self, fmt, *args):
        print("[%s] %s" % (WORKER_ID, fmt % args), flush=True)


def main():
    threading.Thread(target=consume_tasks, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", LISTEN_PORT), Handler)
    print("[%s] listening on :%d" % (WORKER_ID, LISTEN_PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
