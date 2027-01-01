"""Run with: python3 -m unittest"""
import http.client, json, tempfile, threading, unittest
from pathlib import Path

import server


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.start()

    def start(self):
        s = self.srv = server.make(self.data, "127.0.0.1", 0)
        self.host = "127.0.0.1:%d" % s.server_address[1]
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)

    def call(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection(self.host, timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, None if body is None else json.dumps(body), headers)
        r = c.getresponse()
        return r.status, r.read()

    def rows(self):
        return json.loads(self.call("GET", "/api/stock")[1])["rows"]

    def test_add_change_delete_and_restart(self):
        self.assertEqual(self.call("PUT", "/api/stock/A001", {"len": 300, "note": "Ø"})[0], 200)
        self.assertEqual(self.call("PATCH", "/api/stock/A001", {"len": 200})[0], 200)
        self.assertEqual(self.call("PUT", "/api/stock/B001", {"len": 5})[0], 200)
        self.assertEqual(self.call("DELETE", "/api/stock/B001")[0], 200)
        self.start()  # a second server reads what the first one saved
        self.assertEqual(self.rows(), {"A001": {"len": 200, "note": "Ø"}})

    def test_refuses_bad_requests(self):
        ok = {"len": 1}
        self.assertEqual(self.call("PATCH", "/api/stock/A001", ok)[0], 404)
        self.assertEqual(self.call("PUT", "/api/stock/..%2Fx", ok)[0], 400)
        self.assertEqual(self.call("PUT", "/api/stock/A001", [1])[0], 400)
        self.assertEqual(self.call("PUT", "/api/stock/A001", {"n": "x" * server.MAX_BODY})[0], 413)
        self.assertEqual(self.call("PUT", "/api/stock/A001", ok, Origin="https://example.com")[0], 403)
        self.assertEqual(self.call("GET", "/api/stock", Host="example.com")[0], 403)
        self.assertEqual(self.call("GET", "/server.py")[0], 404)
        self.assertEqual(self.rows(), {})
        self.assertEqual(self.call("PUT", "/api/stock/A001", ok, Origin="http://" + self.host)[0], 200)

    def test_local_names(self):
        for h in ("garage.local:8321", "garage", "192.168.1.5:8321", "10.0.0.2", "localhost:8321", "[::1]:8321"):
            self.assertTrue(server.local_host(h), h)
        for h in ("example.com", "8.8.8.8", "", None, "192.168.1.5.example.com"):
            self.assertFalse(server.local_host(h), h)

    def test_events_reach_an_open_page(self):
        c = http.client.HTTPConnection(self.host, timeout=10)
        self.addCleanup(c.close)
        c.request("GET", "/api/events")
        r = c.getresponse()

        def event():
            while True:
                line = r.readline()
                self.assertTrue(line, "stream ended")
                if line.startswith(b"data: {"):
                    return json.loads(line[6:])["rows"]

        self.assertEqual(event(), {})
        self.call("PUT", "/api/stock/A001", {"len": 1})
        self.assertEqual(event(), {"A001": {"len": 1}})

    def test_writes_at_once_are_all_kept(self):
        ts = [threading.Thread(target=self.call, args=("PUT", f"/api/stock/A{i:03}", {"len": i})) for i in range(30)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.rows()), 30)
        self.assertEqual(len(json.loads((self.data / "stock.json").read_text("utf-8"))), 30)

    def test_backup_holds_the_list_before_the_days_first_change(self):
        (self.data / "stock.json").write_text('{"OLD": {"len": 9}}')
        self.start()
        self.call("DELETE", "/api/stock/OLD")
        self.call("PUT", "/api/stock/NEW", {"len": 1})
        [b] = (self.data / "backups").glob("stock-*.json")
        self.assertEqual(json.loads(b.read_text()), {"OLD": {"len": 9}})

    def test_damaged_file_is_not_overwritten(self):
        (self.data / "stock.json").write_text("{broken")
        with self.assertRaises(ValueError):
            server.make(self.data, "127.0.0.1", 0)
        self.assertEqual((self.data / "stock.json").read_text(), "{broken")

    def test_page_uses_local_files(self):
        status, page = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'<script src="/local.js"></script></head>', page)
        self.assertNotRegex(page, rb"(src|href)=.https?:")  # works without internet
        self.assertEqual(self.call("GET", "/local.js")[0], 200)


if __name__ == "__main__":
    unittest.main()
