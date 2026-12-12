"""Модульные тесты бизнес-логики TicketService (временная БД на каждый тест)."""
import tempfile
import unittest
from pathlib import Path

from ticketdesk.service import TicketService, TicketNotFound, ValidationError
from ticketdesk.storage import TicketRepository


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "t.sqlite3"
        self.service = TicketService(TicketRepository(self.db))

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, title="Заявка тест", **kw):
        return self.service.create_ticket({"title": title, **kw})


class TestCreate(ServiceTestCase):
    def test_create_defaults(self):  # FR-04, FR-05
        t = self.make()
        self.assertEqual(t["status"], "new")
        self.assertEqual(t["priority"], "medium")
        self.assertEqual(t["description"], "")
        self.assertTrue(t["created_at"] and t["updated_at"])

    def test_title_trimmed(self):  # FR-02
        self.assertEqual(self.make("  Принтер  ")["title"], "Принтер")

    def test_title_only_spaces_rejected(self):  # FR-01 (BUG-07)
        with self.assertRaises(ValidationError):
            self.make("     ")

    def test_title_short_after_trim_rejected(self):  # FR-01 (BUG-07)
        with self.assertRaises(ValidationError):
            self.make("  ab  ")

    def test_title_boundaries(self):  # FR-01
        self.assertEqual(len(self.make("abc")["title"]), 3)
        self.assertEqual(len(self.make("a" * 100)["title"]), 100)
        with self.assertRaises(ValidationError):
            self.make("ab")
        with self.assertRaises(ValidationError):
            self.make("a" * 101)

    def test_title_100_with_padding_accepted(self):  # FR-01/02: проверка после trim
        self.assertEqual(len(self.make("  " + "a" * 100 + "  ")["title"]), 100)

    def test_title_not_string(self):  # FR-01
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": 123})

    def test_description_rules(self):  # FR-03
        self.assertEqual(self.make(description="  текст  ")["description"], "текст")
        self.assertEqual(len(self.make(description="x" * 500)["description"]), 500)
        with self.assertRaises(ValidationError):
            self.make(description="x" * 501)
        with self.assertRaises(ValidationError):
            self.make(description=5)

    def test_priority_validation(self):  # FR-04
        with self.assertRaises(ValidationError):
            self.make(priority="urgent")

    def test_unknown_fields_rejected(self):  # FR-07
        with self.assertRaises(ValidationError):
            self.make(status="done")


class TestUpdate(ServiceTestCase):
    def test_priority_is_saved(self):  # FR-06 (BUG-02)
        t = self.make(priority="low")
        for p in ("high", "medium", "low"):
            self.assertEqual(self.service.update_ticket(t["id"], {"priority": p})["priority"], p)
            self.assertEqual(self.service.get_ticket(t["id"])["priority"], p)

    def test_partial_update_keeps_other_fields(self):  # FR-06
        t = self.make("Заголовок", description="Описание", priority="high")
        u = self.service.update_ticket(t["id"], {"description": "Новое"})
        self.assertEqual((u["title"], u["description"], u["priority"]), ("Заголовок", "Новое", "high"))

    def test_update_rejects_empty_unknown_status(self):  # FR-07
        t = self.make()
        for bad in ({}, {"foo": 1}, {"status": "done"}):
            with self.assertRaises(ValidationError):
                self.service.update_ticket(t["id"], bad)

    def test_update_invalid_priority(self):
        t = self.make()
        with self.assertRaises(ValidationError):
            self.service.update_ticket(t["id"], {"priority": "x"})

    def test_update_missing_ticket(self):  # FR-21
        with self.assertRaises(TicketNotFound):
            self.service.update_ticket(999, {"title": "abcd"})


class TestStatus(ServiceTestCase):
    def test_valid_chain(self):  # FR-08, FR-09
        t = self.make()
        self.assertEqual(self.service.change_ticket_status(t["id"], "in_progress")["status"], "in_progress")
        self.assertEqual(self.service.change_ticket_status(t["id"], "done")["status"], "done")

    def test_full_transition_matrix(self):  # раздел 5 (BUG-01)
        allowed = {("new", "in_progress"), ("new", "cancelled"),
                   ("in_progress", "done"), ("in_progress", "cancelled")}
        path = {"new": [], "in_progress": ["in_progress"], "done": ["in_progress", "done"],
                "cancelled": ["cancelled"]}
        for src in ("new", "in_progress", "done", "cancelled"):
            for dst in ("new", "in_progress", "done", "cancelled"):
                t = self.make()
                for step in path[src]:
                    self.service.change_ticket_status(t["id"], step)
                if (src, dst) in allowed:
                    self.assertEqual(self.service.change_ticket_status(t["id"], dst)["status"], dst)
                else:
                    with self.assertRaises(ValidationError, msg=f"{src}->{dst}"):
                        self.service.change_ticket_status(t["id"], dst)
                    self.assertEqual(self.service.get_ticket(t["id"])["status"], src)  # FR-09

    def test_done_to_in_progress_forbidden(self):  # BUG-01
        t = self.make()
        self.service.change_ticket_status(t["id"], "in_progress")
        self.service.change_ticket_status(t["id"], "done")
        with self.assertRaises(ValidationError):
            self.service.change_ticket_status(t["id"], "in_progress")

    def test_unknown_status(self):
        t = self.make()
        with self.assertRaises(ValidationError):
            self.service.change_ticket_status(t["id"], "closed")

    def test_history_previous_status(self):  # FR-10, FR-11 (BUG-06)
        t = self.make()
        self.assertEqual(self.service.ticket_history(t["id"]), [])
        self.service.change_ticket_status(t["id"], "in_progress")
        self.service.change_ticket_status(t["id"], "done")
        h = self.service.ticket_history(t["id"])
        self.assertEqual([(x["previous_status"], x["new_status"]) for x in h],
                         [("in_progress", "done"), ("new", "in_progress")])

    def test_failed_transition_adds_no_history(self):  # FR-09
        t = self.make()
        with self.assertRaises(ValidationError):
            self.service.change_ticket_status(t["id"], "done")
        self.assertEqual(self.service.ticket_history(t["id"]), [])

    def test_status_updates_updated_at(self):  # FR-09
        t = self.make()
        u = self.service.change_ticket_status(t["id"], "in_progress")
        self.assertGreater(u["updated_at"], t["updated_at"])


class TestSearchFilterReport(ServiceTestCase):
    def setUp(self):
        super().setUp()
        self.a = self.make("Не работает принтер", description="Кабинет 205", priority="high")
        self.b = self.make("Настроить почту", description="Профиль ПРИНТЕР не нужен", priority="low")
        self.c = self.make("Проверить Wi-Fi", priority="medium")
        self.service.change_ticket_status(self.c["id"], "in_progress")

    def ids(self, **kw):
        return {t["id"] for t in self.service.list_tickets(**kw)}

    def test_priority_filter(self):  # FR-13 (BUG-03)
        self.assertEqual(self.ids(priority="high"), {self.a["id"]})
        self.assertEqual(self.ids(priority="low"), {self.b["id"]})

    def test_status_filter(self):  # FR-12
        self.assertEqual(self.ids(status="in_progress"), {self.c["id"]})

    def test_search_substring_title_case_insensitive(self):  # FR-14 (BUG-05)
        self.assertIn(self.a["id"], self.ids(query="ПРИН"))
        self.assertIn(self.a["id"], self.ids(query="принтер"))

    def test_search_in_description(self):  # FR-14 (BUG-05)
        self.assertEqual(self.ids(query="кабинет"), {self.a["id"]})
        self.assertEqual(self.ids(query="принтер"), {self.a["id"], self.b["id"]})

    def test_combined_filters(self):  # FR-15
        self.assertEqual(self.ids(query="принтер", priority="high"), {self.a["id"]})
        self.assertEqual(self.ids(status="new", priority="high", query="принтер"), {self.a["id"]})
        self.assertEqual(self.ids(status="done", query="принтер"), set())

    def test_invalid_filters(self):  # FR-22
        with self.assertRaises(ValidationError):
            self.service.list_tickets(status="bad")
        with self.assertRaises(ValidationError):
            self.service.list_tickets(priority="bad")
        with self.assertRaises(ValidationError):
            self.service.list_tickets(query="x" * 201)

    def test_order_newest_first(self):  # FR-16
        ids = [t["id"] for t in self.service.list_tickets()]
        self.assertEqual(ids, sorted(ids, reverse=True))

    def test_report_counts(self):  # FR-17, FR-18 (BUG-04)
        self.service.change_ticket_status(self.c["id"], "done")
        r = self.service.report()
        self.assertEqual(r["total"], 3)
        self.assertEqual(r["by_status"], {"new": 2, "in_progress": 0, "done": 1, "cancelled": 0})
        self.assertEqual(r["by_priority"], {"low": 1, "medium": 1, "high": 1})
        self.assertEqual(sum(r["by_status"].values()), r["total"])
        self.assertEqual(sum(r["by_priority"].values()), r["total"])

    def test_report_empty_has_zeros(self):  # FR-17, FR-18
        s = TicketService(TicketRepository(Path(self._tmp.name) / "empty.sqlite3"))
        r = s.report()
        self.assertEqual(r["total"], 0)
        self.assertEqual(set(r["by_status"]), {"new", "in_progress", "done", "cancelled"})
        self.assertEqual(set(r["by_priority"]), {"low", "medium", "high"})


class TestDeleteAndPersistence(ServiceTestCase):
    def test_delete_removes_ticket_and_history(self):  # FR-19
        t = self.make()
        self.service.change_ticket_status(t["id"], "in_progress")
        self.service.delete_ticket(t["id"])
        with self.assertRaises(TicketNotFound):
            self.service.get_ticket(t["id"])
        with self.assertRaises(TicketNotFound):
            self.service.ticket_history(t["id"])
        import sqlite3
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM ticket_history").fetchone()[0], 0)
        c.close()

    def test_persistence_between_restarts(self):  # FR-20
        t = self.make("Сохранить меня")
        s2 = TicketService(TicketRepository(self.db))
        self.assertEqual(s2.get_ticket(t["id"])["title"], "Сохранить меня")

    def test_not_found(self):  # FR-21
        for call in (lambda: self.service.get_ticket(1), lambda: self.service.delete_ticket(1),
                     lambda: self.service.change_ticket_status(1, "done"),
                     lambda: self.service.ticket_history(1)):
            with self.assertRaises(TicketNotFound):
                call()


if __name__ == "__main__":
    unittest.main()
