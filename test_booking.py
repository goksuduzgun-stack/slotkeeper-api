from concurrent.futures import ThreadPoolExecutor
import http.client
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from booking import Bookings, Conflict, make_handler


class BookingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Bookings(Path(folder.name) / "test.sqlite3")

    def test_concurrent_conflicts(self):
        def reserve(_):
            try:
                self.store.reserve("studio", "2030-01-01T09:00Z", "2030-01-01T10:00Z")
                return True
            except Conflict:
                return False

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(reserve, range(12))), 1)

    def test_timezones_and_adjacent_slots(self):
        first = self.store.reserve("studio", "2030-01-01T12:00+03:00", "2030-01-01T13:00+03:00")
        with self.assertRaises(Conflict):
            self.store.reserve("studio", "2030-01-01T09:30Z", "2030-01-01T10:30Z")
        self.store.reserve("studio", "2030-01-01T10:00Z", "2030-01-01T11:00Z")
        self.assertTrue(self.store.cancel(first["id"]))
        self.assertFalse(self.store.cancel(first["id"]))
        self.assertEqual(len(self.store.list("studio")), 1)

    def test_http_lifecycle(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.store)) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                payload = json.dumps({"resource": "room-a", "starts_at": "2030-01-01T09:00Z", "ends_at": "2030-01-01T10:00Z"})
                connection.request("POST", "/bookings", payload)
                response = connection.getresponse()
                self.assertEqual(response.status, 201)
                booking = json.loads(response.read())
                connection.request("GET", "/bookings?resource=room-a")
                response = connection.getresponse()
                self.assertEqual(json.loads(response.read()), [booking])
                connection.request("DELETE", f'/bookings/{booking["id"]}')
                response = connection.getresponse()
                self.assertEqual(response.status, 204)
                response.read()
            finally:
                connection.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
