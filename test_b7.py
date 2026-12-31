"""Tests for step 7: the API. No API calls to a model."""
import importlib.util
import os
import tempfile
import unittest

import agent
import api
import approval
import shopdb
from test_b4 import POLICY

VERSION = "B-8.0"

KEYS = {"k-agent": ("Sara", "Support agent"), "k-boss": ("Ali", "Support supervisor")}
TICKET = "TKT-2027-00103"
WEB = all(importlib.util.find_spec(m) for m in ("fastapi", "httpx", "langgraph"))


class Snapshot:
    def __init__(self, next_nodes=(), values=None):
        self.next, self.values = next_nodes, values or {}


class FakeGraph:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    def get_state(self, config):
        return self.snapshot


class DeskTest(unittest.TestCase):
    def code(self, function, *args):
        with self.assertRaises(api.ApiError) as caught:
            function(*args)
        return caught.exception.code

    def test_no_key_no_entry(self):
        desk = api.Desk(FakeGraph(Snapshot()), KEYS)
        self.assertEqual(self.code(desk.run, "", TICKET), 401)
        self.assertEqual(self.code(desk.review, "wrong", TICKET, True, True), 401)

    def test_states_that_must_not_run_again(self):
        for snapshot in (Snapshot(("review",)), Snapshot(values={"outcome": "approved"})):
            desk = api.Desk(FakeGraph(snapshot), KEYS)
            self.assertEqual(self.code(desk.run, "k-agent", TICKET), 409)

    def test_review_needs_a_waiting_ticket(self):
        desk = api.Desk(FakeGraph(Snapshot()), KEYS)
        self.assertEqual(self.code(desk.review, "k-boss", TICKET, True, True), 409)

    def test_role_comes_from_the_key_and_refusal_is_403(self):
        seen = []
        snapshot = Snapshot(("review",), {"refused": "supervisor needed"})
        desk = api.Desk(FakeGraph(snapshot), KEYS,
                        resume=lambda graph, verdict, config: seen.append(verdict))
        self.assertEqual(self.code(desk.review, "k-agent", TICKET, True, True), 403)
        self.assertEqual(seen[0]["role"], "Support agent")


@unittest.skipUnless(WEB, "fastapi or langgraph not installed")
class WebTest(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from langchain_core.messages import AIMessage
        from langgraph.checkpoint.memory import MemorySaver

        self.old, self.folder = os.getcwd(), tempfile.TemporaryDirectory()
        os.chdir(self.folder.name)  # database and logs are written here
        shopdb.build()
        args = {"issue": "change_of_mind", "wants": "refund", "order_id": None,
                "language": "English", "summary": "Wants money back."}
        replies = [AIMessage(content="", tool_calls=[{"name": "check_rules", "args": args,
                                                      "id": "1"}]),
                   AIMessage(content="<reply>Your refund request is under review.</reply>")]
        model = type("Fake", (), {"invoke": lambda s, m: replies.pop(0)})()
        graph = agent.build_graph(model, POLICY, MemorySaver(), approval.review_step)
        self.web = TestClient(api.create_app(api.Desk(graph, KEYS)))

    def tearDown(self):
        os.chdir(self.old)
        self.folder.cleanup()

    def post(self, path, key, body=None):
        return self.web.post(f"/tickets/{path}", headers={"x-api-key": key}, json=body)

    def test_whole_flow(self):
        yes = {"approve": True, "identity_verified": True}
        self.assertEqual(self.web.get("/health").status_code, 200)
        self.assertEqual(self.post(f"{TICKET}/run", "").status_code, 401)
        self.assertEqual(self.post("TKT-2027-99999/run", "k-agent").status_code, 404)
        self.assertEqual(self.post(f"{TICKET}/run", "k-agent").json()["amount"], 18000)
        self.assertEqual(self.post(f"{TICKET}/review", "k-agent", yes).status_code, 403)
        text = {"approve": "yes", "identity_verified": True}
        self.assertEqual(self.post(f"{TICKET}/review", "k-boss", text).status_code, 422)
        self.assertEqual(self.post(f"{TICKET}/review", "k-boss", yes).json()["status"], "approved")
        self.assertEqual(self.post(f"{TICKET}/review", "k-boss", yes).status_code, 409)


if __name__ == "__main__":
    unittest.main()
