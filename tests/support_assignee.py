"""EX-01..EX-06: расширение «Исполнитель заявки» (unit + HTTP + миграция БД)."""
import sqlite3
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from tests.support_api import ApiTestCase
from tests.support_service import ServiceTestCase
from ticketdesk.service import TicketService, ValidationError
from ticketdesk.storage import TicketRepository


class TestAssigneeService(ServiceTestCase):
    def test_default_empty(self):  # EX-01
        self.assertEqual(self.make()["assignee"], "")

    def test_create_with_assignee_trimmed(self):  # EX-02
        self.assertEqual(self.make(assignee="  Иванов И.  ")["assignee"], "Иванов И.")

    def test_length_boundaries(self):  # EX-01
        self.assertEqual(len(self.make(assignee="а" * 80)["assignee"]), 80)
        self.assertEqual(len(self.make(assignee=" " + "а" * 80 + " ")["assignee"]), 80)
        with self.assertRaises(ValidationError):
            self.make(assignee="а" * 81)

    def test_type_validation(self):  # EX-01
        with self.assertRaises(ValidationError):
            self.make(assignee=123)

    def test_update_and_clear(self):  # EX-02
        t = self.make(assignee="Петров")
        self.assertEqual(self.service.update_ticket(t["id"], {"assignee": "Сидоров"})["assignee"], "Сидоров")
        self.assertEqual(self.service.update_ticket(t["id"], {"assignee": ""})["assignee"], "")
        self.service.update_ticket(t["id"], {"assignee": "Сидоров"})
        self.assertEqual(self.service.update_ticket(t["id"], {"assignee": None})["assignee"], "")

    def test_update_other_fields_keeps_assignee(self):  # EX-02 / FR-06
        t = self.make(assignee="Петров")
        self.assertEqual(self.service.update_ticket(t["id"], {"priority": "high"})["assignee"], "Петров")

    def test_filter_exact(self):  # EX-04
        a = self.make(assignee="Иванов")
        self.make(assignee="Иванов И.")
        self.make()
        self.assertEqual([t["id"] for t in self.service.list_tickets(assignee="Иванов")], [a["id"]])
        self.assertEqual(len(self.service.list_tickets()), 3)       # без фильтра — все
        self.assertEqual(len(self.service.list_tickets(assignee="")), 3)
        self.assertEqual(self.service.list_tickets(assignee="иванов"), [])  # точное значение

    def test_filter_combined(self):  # EX-04 / FR-15
        a = self.make("Принтер", assignee="Иванов", priority="high")
        self.make("Принтер 2", assignee="Иванов", priority="low")
        res = self.service.list_tickets(assignee="Иванов", priority="high", query="принтер")
        self.assertEqual([t["id"] for t in res], [a["id"]])


class TestMigration(unittest.TestCase):
    OLD_SCHEMA = """
        CREATE TABLE tickets (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '', priority TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE ticket_history (id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL,
            previous_status TEXT NOT NULL, new_status TEXT NOT NULL, changed_at TEXT NOT NULL,
            FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE CASCADE);
    """

    def test_old_db_is_migrated_and_data_kept(self):  # EX-05
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "old.sqlite3"
            c = sqlite3.connect(db)
            c.executescript(self.OLD_SCHEMA)
            c.execute("INSERT INTO tickets VALUES (1,'Старая заявка','описание','high','new','2026-01-01','2026-01-01')")
            c.execute("INSERT INTO ticket_history VALUES (1,1,'new','in_progress','2026-01-02')")
            c.commit(); c.close()
            s = TicketService(TicketRepository(db))
            t = s.get_ticket(1)
            self.assertEqual((t["title"], t["priority"], t["assignee"]), ("Старая заявка", "high", ""))
            self.assertEqual(len(s.ticket_history(1)), 1)
            self.assertEqual(s.update_ticket(1, {"assignee": "Новый"})["assignee"], "Новый")

    def test_migration_is_idempotent(self):  # EX-05
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "x.sqlite3"
            TicketRepository(db)
            s = TicketService(TicketRepository(db))
            t = s.create_ticket({"title": "Заявка", "assignee": "А"})
            s2 = TicketService(TicketRepository(db))
            self.assertEqual(s2.get_ticket(t["id"])["assignee"], "А")


class TestAssigneeApi(ApiTestCase):
    def test_http_create_update_filter(self):  # EX-02, EX-04
        t = self.create(assignee="Иванов")
        self.assertEqual(t["assignee"], "Иванов")
        self.create(assignee="Петров")
        q = urllib.parse.quote("Иванов")
        res = self.call("GET", f"/api/tickets?assignee={q}")[1]["tickets"]
        self.assertEqual([x["id"] for x in res], [t["id"]])
        self.assertEqual(len(self.call("GET", "/api/tickets")[1]["tickets"]), 2)
        s, b = self.call("PATCH", f"/api/tickets/{t['id']}", {"assignee": ""})
        self.assertEqual((s, b["ticket"]["assignee"]), (200, ""))

    def test_http_too_long_assignee_400(self):  # EX-01
        s, b = self.call("POST", "/api/tickets", {"title": "Заявка", "assignee": "я" * 81})
        self.assertEqual(s, 400)
        self.assertIn("error", b)


if __name__ == "__main__":
    unittest.main()
