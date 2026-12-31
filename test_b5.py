"""Tests for step 5. No API calls."""
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import agent
import approval
import shopdb
from test_b4 import POLICY, ROW, GOOD

VERSION = "B-8.0"

AGENT = {"approve": True, "role": "Support agent", "name": "Sara", "identity_verified": True}
BOSS = {**AGENT, "role": "Support supervisor", "name": "Ali"}


def state(action="refund", amount=18000, approver="Support supervisor"):
    return {"ticket": "TKT-2027-00103", "customer_id": "C003", "message": "m", "reply": "draft",
            "reading": {"language": "English", "summary": "s"},
            "decision": {"action": action, "amount": amount, "approver": approver,
                         "order_id": 1260, "category": "Billing", "priority": "Medium"}}


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / "shop.db")
        self.records = str(Path(self.folder.name) / "records.jsonl")
        shopdb.build(self.path)

    def tearDown(self):
        self.folder.cleanup()

    def refunds(self):
        db = sqlite3.connect(self.path)
        rows = db.execute("SELECT amount, approver FROM refunds").fetchall()
        db.close()
        return rows

    def test_role_too_low(self):
        self.assertIn("supervisor", approval.check(state(), AGENT, self.path))

    def test_identity_must_be_verified(self):
        verdict = {**BOSS, "identity_verified": False}
        self.assertIn("identity", approval.check(state(), verdict, self.path))

    def test_text_yes_is_not_approval(self):
        for bad in ("yes", {**BOSS, "approve": "yes"}, {**BOSS, "role": "CEO"}):
            self.assertTrue(approval.check(state(), bad, self.path))

    def test_approve_writes_refund_record_and_reply(self):
        self.assertEqual(approval.check(state(), BOSS, self.path), "")
        got = approval.apply(state(), BOSS, self.path, self.records)
        self.assertIn("18,000", got["reply"])
        self.assertEqual(self.refunds(), [(18000, "Ali")])
        with open(self.records) as f:
            self.assertEqual(json.loads(f.readline())["approver"], "Ali")

    def test_second_refund_of_same_order_is_refused(self):
        approval.apply(state(), BOSS, self.path, self.records)
        self.assertIn("already", approval.check(state(), BOSS, self.path))

    def test_reject_writes_no_refund_and_promises_nothing(self):
        no = {**AGENT, "approve": False}
        self.assertEqual(approval.check(state(), no, self.path), "")
        got = approval.apply(state(), no, self.path, self.records)
        self.assertEqual((got["reply"], self.refunds()), ("", []))

    def test_nothing_to_approve(self):
        blocked = {"message": "m", "decision": None}
        self.assertTrue(approval.check(blocked, BOSS, self.path))

    @unittest.skipUnless(importlib.util.find_spec("langgraph"), "langgraph not installed")
    def test_graph_stops_and_resumes(self):
        from langchain_core.messages import AIMessage
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.types import Command

        args = {"issue": "change_of_mind", "wants": "refund", "order_id": None,
                "language": "English", "summary": "Wants money back."}
        replies = [AIMessage(content="", tool_calls=[{"name": "check_rules", "args": args,
                                                      "id": "1"}]), AIMessage(content=f"<reply>{GOOD}</reply>")]
        model = type("Fake", (), {"invoke": lambda self, m: replies.pop(0)})()

        def review(s):  # the real node, but writing into the temporary folder
            from langgraph.types import interrupt
            verdict = interrupt(approval.what_the_person_sees(s))
            reason = approval.check(s, verdict, self.path)
            if reason:
                return {"status": "waiting", "refused": reason}
            return approval.apply(s, verdict, self.path, self.records)

        app = agent.build_graph(model, POLICY, MemorySaver(), review)
        config = {"configurable": {"thread_id": "t1"}}
        app.invoke({"ticket": "TKT-2027-00103", "customer_id": "C003",
                    "message": "I changed my mind.", "orders": [ROW]}, config)
        self.assertTrue(app.get_state(config).next)       # it is waiting
        self.assertEqual(self.refunds(), [])              # nothing written yet
        app.invoke(Command(resume=AGENT), config)         # role too low: asks again
        self.assertTrue(app.get_state(config).next)
        got = app.invoke(Command(resume=BOSS), config)
        self.assertEqual(got["status"], "approved")
        self.assertEqual(self.refunds(), [(18000, "Ali")])


if __name__ == "__main__":
    unittest.main()
