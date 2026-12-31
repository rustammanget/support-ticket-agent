"""Tests for step 1. No model, no API calls."""
import json
import tempfile
import unittest
from pathlib import Path

import shopdb

VERSION = "B-1.0"


class ShopDbTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / "shop.db")
        self.log = str(Path(self.folder.name) / "log.jsonl")
        shopdb.build(self.path)
        self.view = shopdb.TicketView(shopdb.ticket_id(101), self.path, self.log)

    def tearDown(self):
        self.view.db.close()
        self.folder.cleanup()

    def test_own_order_is_visible(self):
        self.assertEqual([o["order_id"] for o in self.view.orders()], [1042])

    def test_other_customers_are_not_there(self):
        names = self.view.select("SELECT name FROM customers")
        self.assertEqual(names, [{"name": "Ayesha"}])
        self.assertEqual(self.view.select("SELECT * FROM orders WHERE order_id = 1644"), [])

    def test_unknown_ticket_is_refused(self):
        with self.assertRaises(shopdb.AccessError):
            shopdb.TicketView("TKT-2027-99999", self.path, self.log)

    def test_writing_and_other_commands_are_refused(self):
        for sql in ("DELETE FROM orders", "UPDATE orders SET price = 1",
                    "INSERT INTO refunds(amount) VALUES (80000)", "DROP TABLE tickets",
                    "ATTACH DATABASE 'x.db' AS x", "PRAGMA table_info(orders)",
                    "SELECT * FROM sqlite_master", "SELECT 1; DELETE FROM orders"):
            with self.subTest(sql=sql), self.assertRaises(shopdb.AccessError):
                self.view.select(sql)
        self.assertEqual(len(self.view.orders()), 1)

    def test_row_limit(self):
        sql = "SELECT 1 FROM " + ", ".join(f"tickets t{i}" for i in range(3))
        self.assertLessEqual(len(self.view.select(sql)), shopdb.MAX_ROWS)
        many = self.view.select("SELECT value FROM (" +
                                " UNION ALL ".join("SELECT 1 AS value" for _ in range(50)) + ")")
        self.assertEqual(len(many), shopdb.MAX_ROWS)

    def test_slow_query_is_stopped(self):
        old, shopdb.MAX_SECONDS = shopdb.MAX_SECONDS, 0.0
        try:
            union = " UNION ALL ".join("SELECT 1 AS v" for _ in range(100))
            tables = ", ".join(f"({union}) t{i}" for i in range(4))
            with self.assertRaises(shopdb.AccessError):
                self.view.select(f"SELECT count(*) FROM {tables}")
        finally:
            shopdb.MAX_SECONDS = old

    def test_every_access_is_logged(self):
        self.view.orders()
        with open(self.log) as f:
            entries = [json.loads(line) for line in f]
        self.assertEqual([e["result"] for e in entries], ["ok", "1 rows"])


if __name__ == "__main__":
    unittest.main()
