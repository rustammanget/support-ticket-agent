"""Tests for step 2. No model, no API calls."""
import tempfile
import unittest
from pathlib import Path

import rules
import shopdb

VERSION = "B-2.0"

# ticket: issue, wish -> category, priority, action, amount, approver
EXPECTED = {
    101: ("double_charge", "refund", "Billing", "Urgent", "refund", 3200, "Support agent"),
    102: ("safety_fault", "unsure", "Product Fault", "Urgent", "ask_customer", 0, ""),
    103: ("change_of_mind", "refund", "Billing", "Medium", "refund", 18000, "Support supervisor"),
    104: ("change_of_mind", "refund", "Billing", "Medium", "refuse", 0, ""),
    105: ("not_arrived", "unsure", "Delivery", "High", "refund_or_new_delivery", 7500,
          "Support supervisor"),
    106: ("fault", "replacement", "Product Fault", "Medium", "replacement", 0, "Support agent"),
    107: ("fault", "refund", "Product Fault", "High", "refund", 61000, "Finance Manager"),
    108: ("not_arrived", "refund", "Delivery", "High", "refund", 9000, "Support supervisor"),
}


def order(**changes):
    row = {"price": 1000, "delivery_fee": 0, "digital": 0, "activated": 0, "times_charged": 1,
           "delivered_on": shopdb.ago(3), "expected_on": shopdb.ago(3)}
    row.update(changes)
    return row


class RulesTest(unittest.TestCase):
    def test_the_eight_tickets(self):
        with tempfile.TemporaryDirectory() as folder:
            path, log = str(Path(folder) / "shop.db"), str(Path(folder) / "log.jsonl")
            shopdb.build(path)
            for number, (issue, wants, *expected) in EXPECTED.items():
                view = shopdb.TicketView(shopdb.ticket_id(number), path, log)
                got = rules.decide(issue, wants, view.orders()[0])
                view.db.close()
                with self.subTest(ticket=number):
                    self.assertEqual([got[k] for k in ("category", "priority", "action",
                                                       "amount", "approver")], expected)

    def test_approval_limits(self):
        for price, who in ((5000, "Support agent"), (5001, "Support supervisor"),
                           (25000, "Support supervisor"), (25001, "Finance Manager")):
            with self.subTest(price=price):
                got = rules.decide("change_of_mind", "refund", order(price=price))
                self.assertEqual(got["approver"], who)

    def test_day_limits(self):
        for issue, wants, days, action in (
                ("change_of_mind", "refund", 14, "refund"),
                ("change_of_mind", "refund", 15, "refuse"),
                ("fault", "refund", 15, "replacement"),
                ("fault", "replacement", 60, "replacement"),
                ("fault", "replacement", 61, "refuse")):
            with self.subTest(days=days, issue=issue):
                got = rules.decide(issue, wants, order(delivered_on=shopdb.ago(days)))
                self.assertEqual(got["action"], action)

    def test_claim_is_checked_against_records(self):
        self.assertEqual(rules.decide("double_charge", "refund", order())["action"], "escalate")
        self.assertEqual(rules.decide("not_arrived", "refund", order())["action"], "escalate")

    def test_damaged_item_needs_supervisor(self):
        got = rules.decide("damaged_by_customer", "refund", order(price=1000))
        self.assertEqual((got["amount"], got["approver"]), (700, "Support supervisor"))

    def test_every_refund_needs_a_human_and_identity_check(self):
        for price in (100, 100000):
            got = rules.decide("change_of_mind", "refund", order(price=price))
            self.assertTrue(got["needs_human"] and got["needs_identity_check"])

    def test_safety_goes_to_supervisor_and_bad_words_are_refused(self):
        self.assertTrue(rules.decide("safety_fault", "unsure", order())["to_supervisor_now"])
        with self.assertRaises(ValueError):
            rules.decide("give_money", "refund", order())


if __name__ == "__main__":
    unittest.main()
