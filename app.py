# -*- coding: utf-8 -*-
"""Thesis Version Compare.

Minimal local server (Python standard library only). It opens the interface
in your browser and exposes three endpoints:

    POST /api/file     -> takes the bytes of a document, returns an id
    POST /api/compare  -> compares two loaded ids with a set of options
    GET  /api/health   -> status

Usage:  python app.py        (or double-click Compare.bat)
"""

import json
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import extractor
import diffengine

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")

MAX_UPLOAD = 80 * 1024 * 1024          # 80 MB per file
STORE_LIMIT = 12                       # documents kept in memory
STORE = {}                             # id -> {name, data, ts}
STORE_LOCK = threading.Lock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".png": "image/png",
}


def store_put(name, data):
    with STORE_LOCK:
        fid = "f%d" % (int(time.time() * 1000) % 10 ** 9 + len(STORE))
        while fid in STORE:
            fid += "x"
        STORE[fid] = {"name": name, "data": data, "ts": time.time()}
        if len(STORE) > STORE_LIMIT:
            oldest = sorted(STORE.items(), key=lambda kv: kv[1]["ts"])
            for key, _ in oldest[: len(STORE) - STORE_LIMIT]:
                STORE.pop(key, None)
        return fid


class Handler(BaseHTTPRequestHandler):
    server_version = "ThesisCompare/1.0"
    protocol_version = "HTTP/1.1"

    # ----------------------------------------------------------------- utils
    def log_message(self, fmt, *args):
        if "--verbose" in sys.argv:
            sys.stderr.write("  %s\n" % (fmt % args))

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _error(self, code, message):
        self._json(code, {"error": message})

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_UPLOAD:
            raise ValueError("That file is over the 80 MB limit.")
        chunks = []
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 1 << 20))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            return self._json(200, {"ok": True, "docs": len(STORE)})
        if path == "/":
            path = "/index.html"
        safe = os.path.normpath(unquote(path).lstrip("/")).replace("\\", "/")
        if safe.startswith(".."):
            return self._error(403, "Path not allowed")
        full = os.path.join(WEB_DIR, safe)
        if not os.path.isfile(full):
            return self._error(404, "Not found: %s" % safe)
        with open(full, "rb") as fh:
            body = fh.read()
        ext = os.path.splitext(full)[1].lower()
        self._send(200, body, MIME.get(ext, "application/octet-stream"))

    # ----------------------------------------------------------------- POST
    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/file":
                return self._api_file(parse_qs(parsed.query))
            if parsed.path == "/api/compare":
                return self._api_compare()
            if parsed.path == "/api/shutdown":
                threading.Timer(0.4, lambda: os._exit(0)).start()
                return self._json(200, {"ok": True})
            return self._error(404, "Unknown endpoint")
        except ValueError as exc:
            return self._error(400, str(exc))
        except Exception as exc:                                  # noqa: BLE001
            traceback.print_exc()
            return self._error(500, "Internal error: %s" % exc)

    def _api_file(self, query):
        name = unquote((query.get("name") or ["document"])[0])
        data = self._read_body()
        if not data:
            raise ValueError("No file content was received.")
        # Early validation: make sure the document can actually be read
        items, info = extractor.extract(name, data, include_notes=True)
        fid = store_put(name, data)
        return self._json(
            200,
            {
                "id": fid,
                "name": name,
                "size": len(data),
                "lines": len([i for i in items if i["kind"] != "notes"]),
                "type": info["kind"],
                "comments": info["comments"],
                "trackedChanges": info["tracked"],
            },
        )

    def _api_compare(self):
        payload = json.loads(self._read_body().decode("utf-8") or "{}")
        opts = payload.get("options") or {}
        left_id, right_id = payload.get("left"), payload.get("right")
        with STORE_LOCK:
            left = STORE.get(left_id)
            right = STORE.get(right_id)
        if not left or not right:
            raise ValueError("Those documents are no longer in memory. Pick them again.")
        incl_notes = bool(opts.get("includeNotes"))
        litems, linfo = extractor.extract(left["name"], left["data"], incl_notes)
        ritems, rinfo = extractor.extract(right["name"], right["data"], incl_notes)
        if opts.get("skipTables"):
            litems = [i for i in litems if i["kind"] != "table"]
            ritems = [i for i in ritems if i["kind"] != "table"]
        t0 = time.time()
        result = diffengine.compare(litems, ritems, opts)
        result["left"] = {
            "name": left["name"],
            "type": linfo["kind"],
            "comments": linfo["comments"],
            "trackedChanges": linfo["tracked"],
        }
        result["right"] = {
            "name": right["name"],
            "type": rinfo["kind"],
            "comments": rinfo["comments"],
            "trackedChanges": rinfo["tracked"],
        }
        result["ms"] = int((time.time() - t0) * 1000)
        return self._json(200, result)


def find_port(preferred=8777):
    for port in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("No free port between %d and %d" % (preferred, preferred + 40))


def main():
    port = find_port()
    url = "http://127.0.0.1:%d/" % port
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("")
    print("  Thesis Version Compare")
    print("  ----------------------")
    print("  Open at: %s" % url)
    print("  To quit: press Ctrl+C in this window")
    print("")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Closed.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
