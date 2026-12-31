"""One ticket through the API with the real model. About 3 calls. Run with: %run show_b7.py"""
import secrets

import agent  # first: it puts Project A on the path
import api
import approval
import shopdb

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

VERSION = "B-7.0"

name, model = agent.make_live_model()
print("model:", name)
shopdb.build()
sara, ali = secrets.token_hex(16), secrets.token_hex(16)  # new keys every run, never printed
desk = api.Desk(agent.build_graph(model, agent.load_policy(), MemorySaver(), approval.review_step),
                {sara: ("Sara", "Support agent"), ali: ("Ali", "Support supervisor")})
web = TestClient(api.create_app(desk))
ticket = shopdb.ticket_id(103)


def post(label, path, key, body=None):
    r = web.post(f"/tickets/{ticket}/{path}", headers={"x-api-key": key}, json=body)
    print(f"\n{label} -> {r.status_code} {r.json()}")


yes = {"approve": True, "identity_verified": True}
post("run without key", "run", "")
post("run as Sara", "run", sara)
post("Sara approves 18,000", "review", sara, yes)
post("Ali approves", "review", ali, yes)
post("Ali approves again", "review", ali, yes)
