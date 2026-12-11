"""Transactional booking storage and a small HTTP API."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit


class Conflict(Exception):
    """The requested resource is busy."""


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Expected an ISO 8601 timestamp with a timezone.")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("A timezone is required.")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def resource_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value):
        raise ValueError("Resource must be a lowercase slug of up to 64 characters.")
    return value


class Bookings:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS bookings (
                    id INTEGER PRIMARY KEY, resource TEXT NOT NULL,
                    starts_at TEXT NOT NULL, ends_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS booking_window ON bookings(resource, starts_at);
            """)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def reserve(self, resource, start, end):
        resource = resource_name(resource)
        start, end = timestamp(start), timestamp(end)
        if start >= end:
            raise ValueError("starts_at must precede ends_at.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            overlap = db.execute(
                "SELECT 1 FROM bookings WHERE resource=? AND starts_at<? AND ends_at>? LIMIT 1",
                (resource, end, start),
            ).fetchone()
            if overlap:
                raise Conflict("The requested time overlaps an existing booking.")
            cursor = db.execute(
                "INSERT INTO bookings(resource, starts_at, ends_at) VALUES (?, ?, ?)",
                (resource, start, end),
            )
            return {"id": cursor.lastrowid, "resource": resource, "starts_at": start, "ends_at": end}

    def list(self, resource):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM bookings WHERE resource=? ORDER BY starts_at, id",
                (resource_name(resource),),
            )]

    def cancel(self, booking_id):
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM bookings WHERE id=?", (booking_id,)).rowcount == 1


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, body):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(status)
            if data:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if data:
                self.wfile.write(data)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/health":
                self.send_json(200, {"status": "ok"})
            elif url.path == "/bookings":
                try:
                    resource = parse_qs(url.query).get("resource", [""])[0]
                    self.send_json(200, store.list(resource))
                except ValueError as error:
                    self.send_json(400, {"error": str(error)})
            else:
                self.send_json(404, {"error": "Route not found."})

        def do_POST(self):
            if urlsplit(self.path).path != "/bookings":
                self.send_json(404, {"error": "Route not found."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1:
                    raise ValueError("Expected a JSON request body.")
                if length > 8192:
                    self.send_json(413, {"error": "Request exceeds 8192 bytes."})
                    return
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("Expected a JSON object.")
                reservation = store.reserve(body.get("resource"), body.get("starts_at"), body.get("ends_at"))
                self.send_json(201, reservation)
            except Conflict as error:
                self.send_json(409, {"error": str(error)})
            except (ValueError, OverflowError) as error:
                self.send_json(400, {"error": str(error)})

        def do_DELETE(self):
            match = re.fullmatch(r"/bookings/([1-9][0-9]{0,17})", urlsplit(self.path).path)
            if match and store.cancel(int(match[1])):
                self.send_json(204, None)
            else:
                self.send_json(404, {"error": "Booking not found."})

    return Handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="bookings.sqlite3")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Bookings(args.database))) as server:
        print(f"Listening on http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
