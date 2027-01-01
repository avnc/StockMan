#!/usr/bin/env python3
"""StockMan server: serves index.html and keeps the stock list in one JSON file.

Python 3.9+ and nothing else. There is no login: anyone on the network can view and edit.
"""
import argparse, ipaddress, json, os, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
ID = re.compile(r"[A-Za-z0-9_-]{1,20}")
MAX_BODY = 256 * 1024
KEEP_BACKUPS = 30


class Store:
    """The stock list. Every change is written to disk before it is acknowledged."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.file = self.folder / "stock.json"
        self.backups = self.folder / "backups"
        self.backups.mkdir(parents=True, exist_ok=True)
        self.changed = threading.Condition()
        self.rev = 1
        # A damaged file stops the start here, so it is never overwritten with an empty list.
        self.rows = json.loads(self.file.read_text("utf-8")) if self.file.exists() else {}
        if not isinstance(self.rows, dict):
            raise ValueError(f"{self.file} is not a stock list")

    def snapshot(self):
        with self.changed:
            return {"rev": self.rev, "rows": self.rows}

    def change(self, edit):
        """edit(rows) alters a copy of the list; the copy replaces the list once it is saved."""
        with self.changed:
            rows = dict(self.rows)
            edit(rows)
            self._save(rows)
            self.rows = rows
            self.rev += 1
            self.changed.notify_all()
            return {"rev": self.rev, "rows": rows}

    def _save(self, rows):
        if self.file.exists():
            day = self.backups / time.strftime("stock-%Y-%m-%d.json")
            if not day.exists():  # the list as it was before the day's first change
                part = day.with_suffix(".tmp")
                part.write_bytes(self.file.read_bytes())
                part.replace(day)
                for old in sorted(self.backups.glob("stock-*.json"))[:-KEEP_BACKUPS]:
                    old.unlink()
        tmp = self.file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.file)

    def wait(self, rev, seconds):
        with self.changed:
            self.changed.wait_for(lambda: self.rev != rev, seconds)
            return {"rev": self.rev, "rows": self.rows}


def local_host(value):
    """True for an address of this network. Stops a website's own domain being pointed at this server."""
    name = (urlsplit("//" + (value or "")).hostname or "").rstrip(".")
    if "." not in name and ":" not in name:
        return bool(name)
    if name.endswith((".local", ".lan", ".home.arpa", ".internal")):
        return True
    try:
        ip = ipaddress.ip_address(name)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    store = None

    def log_message(self, *args):
        pass

    def reply(self, code, body=b"", kind="application/json", cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def refuse(self, code, why):
        self.close_connection = True  # an unread body must not be taken for the next request
        self.reply(code, {"error": why})

    def do_GET(self):
        if not local_host(self.headers.get("Host")):
            return self.refuse(403, "unknown host name")
        path = urlsplit(self.path).path
        if path == "/":
            page = (HERE / "index.html").read_text("utf-8")
            page = page.replace("</head>", '<script src="/local.js"></script></head>', 1)
            return self.reply(200, page.encode(), "text/html; charset=utf-8", "no-cache")
        if path == "/local.js":
            return self.reply(200, (HERE / "local.js").read_bytes(), "text/javascript; charset=utf-8", "no-cache")
        if path == "/api/stock":
            return self.reply(200, self.store.snapshot())
        if path == "/api/events":
            return self.events()
        self.reply(404, {"error": "not found"})

    def events(self):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        sent, state = None, self.store.snapshot()
        try:
            while True:
                if state["rev"] != sent:
                    self.wfile.write(b"data: " + json.dumps(state).encode() + b"\n\n")
                    sent = state["rev"]
                else:
                    self.wfile.write(b"event: beat\ndata: 1\n\n")
                self.wfile.flush()
                state = self.store.wait(sent, 15)
        except OSError:
            pass  # the page was closed

    def write(self, method):
        origin = self.headers.get("Origin")
        if not local_host(self.headers.get("Host")) or (origin and urlsplit(origin).netloc != self.headers.get("Host")):
            return self.refuse(403, "changes are only accepted from StockMan's own page")
        path = unquote(urlsplit(self.path).path)
        key = path[len("/api/stock/"):] if path.startswith("/api/stock/") else ""
        if not ID.fullmatch(key):
            return self.refuse(400, "bad number")
        data = None
        if method != "DELETE":
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self.refuse(411, "length needed")
            if not 0 < size <= MAX_BODY:
                return self.refuse(413, "too large")
            try:
                data = json.loads(self.rfile.read(size))
            except ValueError:
                data = None
            if not isinstance(data, dict):
                return self.refuse(400, "not a JSON object")

        def edit(rows):
            if method == "DELETE":
                rows.pop(key, None)
            elif method == "PUT":
                rows[key] = data
            else:
                rows[key] = {**rows[key], **data}  # KeyError: nothing to update

        try:
            self.reply(200, self.store.change(edit))
        except KeyError:
            self.reply(404, {"error": "no such piece"})
        except OSError as e:
            print("could not save:", e, file=sys.stderr, flush=True)
            self.reply(500, {"error": "could not save"})

    def do_PUT(self):
        self.write("PUT")

    def do_PATCH(self):
        self.write("PATCH")

    def do_DELETE(self):
        self.write("DELETE")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64  # the default of 5 can drop connections in a burst

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, address)


def make(folder, host, port):
    return Server((host, port), type("StockHandler", (Handler,), {"store": Store(folder)}))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="StockMan stock list server")
    a.add_argument("--host", default="0.0.0.0", help="address to listen on (default: all)")
    a.add_argument("--port", type=int, default=8321)
    a.add_argument("--data", default=str(Path.home() / ".local/share/stockman"), help="folder for the stock list and its backups")
    o = a.parse_args()
    server = make(o.data, o.host, o.port)
    print(f"StockMan on port {o.port}, data in {o.data}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
