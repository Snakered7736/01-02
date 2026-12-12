"""Интеграционные HTTP-тесты: реальный сервер на свободном порту + временная БД."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ticketdesk.server import make_server
from ticketdesk.service import TicketService
from ticketdesk.storage import TicketRepository

STATIC = Path(__file__).resolve().parent.parent / "static"


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "api.sqlite3"
        self.start()

    def start(self):
        self.service = TicketService(TicketRepository(self.db))
        self.server = make_server(self.service, STATIC, "127.0.0.1", 0, "test")
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def tearDown(self):
        self.stop()
        self._tmp.cleanup()

    def call(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())

    def create(self, **kw):
        kw.setdefault("title", "Тестовая заявка")
        status, body = self.call("POST", "/api/tickets", kw)
        self.assertEqual(status, 201, body)
        return body["ticket"]


class TestApi(ApiTestCase):
    def test_health_and_meta(self):
        self.assertEqual(self.call("GET", "/api/health"), (200, {"ok": True}))
        s, b = self.call("GET", "/api/meta")
        self.assertEqual((s, b["name"]), (200, "TicketDesk"))

    def test_create_returns_201(self):  # FR-05
        t = self.create(title="Проектор", priority="high")
        self.assertEqual((t["status"], t["priority"]), ("new", "high"))

    def test_create_blank_title_400(self):  # FR-01, FR-22 (BUG-07)
        s, b = self.call("POST", "/api/tickets", {"title": "     "})
        self.assertEqual(s, 400)
        self.assertIn("error", b)

    def test_invalid_json_and_empty_body_400(self):  # FR-22
        self.assertEqual(self.call("POST", "/api/tickets", raw=b"{bad")[0], 400)
        self.assertEqual(self.call("POST", "/api/tickets", raw=b"")[0], 400)
        self.assertEqual(self.call("POST", "/api/tickets", raw=b"x" * 100_001)[0], 400)

    def test_patch_priority_persisted(self):  # FR-06 (BUG-02)
        t = self.create(priority="low")
        s, b = self.call("PATCH", f"/api/tickets/{t['id']}", {"priority": "high"})
        self.assertEqual((s, b["ticket"]["priority"]), (200, "high"))
        self.assertEqual(self.call("GET", f"/api/tickets/{t['id']}")[1]["ticket"]["priority"], "high")

    def test_patch_status_via_general_endpoint_400(self):  # FR-07
        t = self.create()
        self.assertEqual(self.call("PATCH", f"/api/tickets/{t['id']}", {"status": "done"})[0], 400)

    def test_status_flow_and_done_is_final(self):  # FR-08 (BUG-01)
        t = self.create()
        url = f"/api/tickets/{t['id']}/status"
        self.assertEqual(self.call("PATCH", url, {"status": "in_progress"})[0], 200)
        self.assertEqual(self.call("PATCH", url, {"status": "done"})[0], 200)
        s, b = self.call("PATCH", url, {"status": "in_progress"})
        self.assertEqual(s, 400)
        self.assertIn("error", b)
        self.assertEqual(self.call("GET", f"/api/tickets/{t['id']}")[1]["ticket"]["status"], "done")

    def test_history_endpoint(self):  # FR-10, FR-11 (BUG-06)
        t = self.create()
        url = f"/api/tickets/{t['id']}/status"
        self.call("PATCH", url, {"status": "in_progress"})
        self.call("PATCH", url, {"status": "done"})
        h = self.call("GET", f"/api/tickets/{t['id']}/history")[1]["history"]
        self.assertEqual([(x["previous_status"], x["new_status"]) for x in h],
                         [("in_progress", "done"), ("new", "in_progress")])

    def test_filters_and_search_over_http(self):  # FR-12..15 (BUG-03, 05)
        a = self.create(title="Не работает принтер", description="Кабинет 205", priority="high")
        self.create(title="Настроить почту", priority="low")
        ids = lambda q: {t["id"] for t in self.call("GET", "/api/tickets?" + urllib.parse.quote(q, safe="=&"))[1]["tickets"]}
        self.assertEqual(ids("priority=high"), {a["id"]})
        self.assertEqual(ids("query=ПРИН"), {a["id"]})
        self.assertEqual(ids("query=кабинет"), {a["id"]})
        self.assertEqual(ids("status=new&priority=high&query=принтер"), {a["id"]})
        self.assertEqual(self.call("GET", "/api/tickets?priority=zzz")[0], 400)

    def test_report_over_http(self):  # FR-17, FR-18 (BUG-04)
        t = self.create(priority="high")
        url = f"/api/tickets/{t['id']}/status"
        self.call("PATCH", url, {"status": "in_progress"})
        self.call("PATCH", url, {"status": "done"})
        r = self.call("GET", "/api/report")[1]
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["by_status"]["done"], 1)
        self.assertEqual(r["by_priority"], {"low": 0, "medium": 0, "high": 1})

    def test_delete_and_404(self):  # FR-19, FR-21
        t = self.create()
        self.assertEqual(self.call("DELETE", f"/api/tickets/{t['id']}"), (200, {"deleted": t["id"]}))
        for m, p, b in (("GET", "", None), ("PATCH", "", {"title": "abcd"}),
                        ("PATCH", "/status", {"status": "in_progress"}), ("DELETE", "", None),
                        ("GET", "/history", None)):
            self.assertEqual(self.call(m, f"/api/tickets/{t['id']}{p}", b)[0], 404, (m, p))
        self.assertEqual(self.call("GET", "/api/nothing")[0], 404)

    def test_persistence_after_restart(self):  # FR-20
        t = self.create(title="Переживёт перезапуск")
        self.stop()
        self.start()
        self.assertEqual(self.call("GET", f"/api/tickets/{t['id']}")[1]["ticket"]["title"], "Переживёт перезапуск")


class TestSeedDemo(unittest.TestCase):
    def test_seed_only_on_empty_db(self):  # FR-24
        import app
        with tempfile.TemporaryDirectory() as d:
            s = TicketService(TicketRepository(Path(d) / "s.sqlite3"))
            app.seed_demo(s)
            n = s.report()["total"]
            self.assertEqual(n, 5)
            app.seed_demo(s)
            self.assertEqual(s.report()["total"], n)


if __name__ == "__main__":
    unittest.main()
