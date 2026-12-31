"""Local-only review surface. The UI can append example facts and record a review."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sqlite3
from urllib.parse import urlsplit

from . import report, samples, store
from .evaluate import evaluate
from .model import Conflict, Invalid, code, exact, json_text, parse_json

ASSETS = {"/": ("index.html", "text/html"),
          "/replay.js": ("replay.js", "text/javascript"),
          "/app.js": ("app.js", "text/javascript"),
          "/locale.js": ("locale.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
WEB = store.ROOT.parent / "web"


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, path, port):
        self.path = path
        super().__init__(("127.0.0.1", port), Handler)
        self.authority = f"127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "Casebook"
    sys_version = ""

    def log_message(self, fmt, *args):
        # Keep payloads and local paths out of access logs.
        pass

    def send(self, value, mime="application/json", status=200):
        if mime == "application/json":
            value = json_text(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(value)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; "
                         "frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")
        if mime == "text/csv":
            self.send_header("Content-Disposition", 'attachment; filename="casebook.csv"')
        self.end_headers()
        self.wfile.write(value)

    def serve(self, write):
        try:
            raw = b""
            if write:
                lengths = self.headers.get_all("Content-Length", [])
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                        or len(lengths[0]) > 6 or self.headers.get("Transfer-Encoding")):
                    return self.send({"error": "Expected a fixed-length request"}, status=400)
                size = int(lengths[0])
                # Consume small request bodies even on early rejection. On Windows,
                # closing a socket with unread data can discard the error response.
                if 0 < size <= 65536:
                    raw = self.rfile.read(size)
                    if len(raw) != size:
                        raise Invalid("Incomplete request")
                if not 1 <= size <= 4096:
                    return self.send({"error": "Expected a small request"}, status=413)
            if self.headers.get_all("Host") != [self.server.authority]:
                return self.send({"error": "Use the printed local URL"}, status=403)
            if write and self.headers.get_all("Origin") != ["http://" + self.server.authority]:
                return self.send({"error": "Local origin required"}, status=403)
            path = urlsplit(self.path).path
            if not write and path in ASSETS:
                file, mime = ASSETS[path]
                return self.send((WEB / file).read_bytes(), mime)
            with store.session(self.server.path) as conn:
                if write:
                    return self.mutate(conn, path, raw)
                if path == "/api/cases":
                    return self.send(samples.public_data(conn))
                if path == "/api/report.csv":
                    return self.send(report.render(store.queue(conn)).encode("utf-8"), "text/csv")
                if path.startswith("/api/cases/"):
                    return self.send(samples.describe(store.snapshot(conn, path[11:])))
                return self.send({"error": "Unknown route"}, status=404)
        except Conflict:
            self.send({"error": "History changed. Refresh first."}, status=409)
        except (Invalid, ValueError):
            self.send({"error": "Check the request and current decision"}, status=400)
        except LookupError:
            self.send({"error": "Unknown order"}, status=404)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except (OSError, sqlite3.Error):
            self.send({"error": "Storage unavailable. Read the history before retrying."}, status=503)

    def mutate(self, conn, path, raw):
        if path not in ("/api/review", "/api/advance", "/api/check"):
            return self.send({"error": "Unknown route"}, status=404)
        if self.headers.get_content_type() != "application/json":
            return self.send({"error": "Expected JSON"}, status=415)
        payload = parse_json(raw)
        if not isinstance(payload, dict):
            raise Invalid("Expected object")
        order = code(payload.get("order"))
        if path == "/api/check":
            return self.send(evaluate(store.snapshot(conn, order), payload))
        fields = {"order", "policy", "revision"}
        if path == "/api/review":
            exact(payload, fields | {"action"})
            item = store.record(conn, order, payload["revision"], payload["policy"], payload["action"])
        else:
            exact(payload, fields)
            item = store.snapshot(conn, order)
            store.require_current(item, payload["revision"], payload["policy"])
            item = store.add_fact(conn, order, samples.next_event(item),
                                  payload["revision"], payload["policy"])["case"]
        return self.send(samples.describe(item))

    def do_GET(self):
        self.serve(False)

    def do_POST(self):
        self.serve(True)
