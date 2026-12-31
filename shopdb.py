"""Fictional shop database and a read-only SQL door. No model, no API calls."""
import json
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path

VERSION = "B-1.1"

DB_FILE = "shop.db"
LOG_FILE = "db_log.jsonl"
TODAY = date(2027, 1, 20)  # fixed, so every test gives the same result
TABLES = ("customers", "orders", "tickets", "refunds")
MAX_ROWS = 20
MAX_SECONDS = 1.0

SCHEMA = """
CREATE TABLE customers(customer_id TEXT PRIMARY KEY, name TEXT, city TEXT);
CREATE TABLE orders(order_id INTEGER PRIMARY KEY, customer_id TEXT, product TEXT,
    price INTEGER, delivery_fee INTEGER, digital INTEGER, activated INTEGER,
    expected_on TEXT, delivered_on TEXT, times_charged INTEGER, payment_method TEXT);
CREATE TABLE tickets(ticket_id TEXT PRIMARY KEY, customer_id TEXT, status TEXT, message TEXT);
CREATE TABLE refunds(refund_id INTEGER PRIMARY KEY, ticket_id TEXT, customer_id TEXT,
    order_id INTEGER, amount INTEGER, status TEXT, approver TEXT);
"""


def ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


# customer, name, city, then one order and one ticket message. All made up.
ROWS = [
    ("C001", "Ayesha", "Lahore", 1042, "Headphones", 3200,  0, 0, 0, ago(6), ago(6), 2, "card",
     "I was charged twice for order 1042, amount 3,200."),
    ("C002", "Bilal", "Karachi", 1108, "Electric kettle", 4500, 250, 0, 0, ago(3), ago(3), 1, "card",
     "My kettle sparks when switched on."),
    ("C003", "Hina", "Multan", 1260, "LED TV", 18000, 800, 0, 0, ago(9), ago(9), 1, "bank transfer",
     "I want a refund of 18,000 for my TV. I changed my mind."),
    ("C004", "Usman", "Lahore", 1315, "Antivirus subscription", 2500, 0, 1, 1, ago(1), ago(1), 1,
     "wallet", "Refund the antivirus subscription I activated yesterday."),
    ("C005", "Sana", "Islamabad", 2217, "Wi-Fi router", 7500, 300, 0, 0, ago(10), None, 1, "card",
     "Order 2217 never arrived. It was expected 10 days ago."),
    ("C006", "Kamran", "Quetta", 1500, "Mobile phone", 24000, 300, 0, 0, ago(40), ago(40), 1, "card",
     "My phone broke after 40 days, please replace it."),
    ("C007", "Nadia", "Karachi", 1644, "Laptop", 60000, 1000, 0, 0, ago(3), ago(3), 1,
     "bank transfer", "The laptop screen is dead. I want a refund of 60,000."),
    ("C008", "Imran", "Peshawar", 1702, "Smart watch", 9000, 250, 0, 0, ago(8), None, 1, "wallet",
     "Mera order nahi aya, paisay wapis karo."),
]


def ticket_id(number):
    return f"TKT-2027-{number:05d}"


def build(path=DB_FILE):
    """Make a fresh database. Ticket TKT-2027-00101 belongs to C001, and so on."""
    Path(path).unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for n, (cid, name, city, *order, message) in enumerate(ROWS, 101):
        order_id, product, price, fee, digital, active, expected, delivered, charged, pay = order
        db.execute("INSERT INTO customers VALUES (?,?,?)", (cid, name, city))
        db.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (order_id, cid, product, price, fee, digital, active, expected,
                    delivered, charged, pay))
        db.execute("INSERT INTO tickets VALUES (?,?,?,?)", (ticket_id(n), cid, "open", message))
    db.commit()
    db.close()
    return path


class AccessError(Exception):
    """The request is not allowed."""


def allow_only_reading(action, first, second, database, source):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and first in TABLES:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


class TicketView:
    """Read-only access to ONE customer, and only through that customer's ticket (clause 6.12).

    The customer's rows are copied into memory, so other customers are not there at all."""

    def __init__(self, ticket, path=DB_FILE, log=LOG_FILE):
        self.ticket, self.log = ticket, log
        source = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = source.execute("SELECT customer_id, message FROM tickets WHERE ticket_id=?",
                                 (ticket,)).fetchone()
            if row is None:
                self._record("open", "refused: no such ticket")
                raise AccessError(f"no such ticket: {ticket}")
            self.customer_id, self.message = row
            self.db = sqlite3.connect(":memory:", check_same_thread=False)
            self.db.executescript(SCHEMA)
            for table in TABLES:
                rows = source.execute(f"SELECT * FROM {table} WHERE customer_id=?",
                                      (self.customer_id,)).fetchall()
                if rows:
                    marks = ",".join("?" * len(rows[0]))
                    self.db.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
            self.db.commit()
        finally:
            source.close()
        self.db.row_factory = sqlite3.Row
        self.db.set_authorizer(allow_only_reading)
        self._record("open", "ok")

    def _record(self, what, result):
        entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "ticket": self.ticket,
                 "what": what, "result": result}
        with open(self.log, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def select(self, sql, params=()):
        """Run one SELECT. Returns at most MAX_ROWS rows as dictionaries."""
        deadline = time.monotonic() + MAX_SECONDS
        self.db.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        try:
            rows = [dict(r) for r in self.db.execute(sql, params).fetchmany(MAX_ROWS)]
        except (sqlite3.Error, sqlite3.Warning) as exc:
            self._record(sql[:200], f"refused: {exc}")
            raise AccessError(str(exc)) from None
        finally:
            self.db.set_progress_handler(None, 0)
        self._record(sql[:200], f"{len(rows)} rows")
        return rows

    def orders(self):
        return self.select("SELECT * FROM orders ORDER BY order_id")


if __name__ == "__main__":
    build()
    view = TicketView(ticket_id(101))
    print("ticket  :", view.ticket, "|", view.message)
    print("orders  :", view.orders())
    print("others  :", view.select("SELECT * FROM customers WHERE customer_id <> 'C001'"))
    for bad in ("DELETE FROM orders", "UPDATE orders SET price = 1", "DROP TABLE tickets"):
        try:
            view.select(bad)
            print("NOT BLOCKED:", bad)
        except AccessError:
            print("blocked :", bad)
