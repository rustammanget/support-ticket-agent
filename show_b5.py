"""Human approval with the real agent. About 5 model calls. Run with: %run show_b5.py"""
import agent  # first: it puts Project A on the path
import approval
import shopdb

import audit
import llm
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

VERSION = "B-5.0"

llm.load_key()
name, raw = llm.probe()
model = audit.CountingModel(raw.bind_tools(agent.TOOLS))
app = agent.build_graph(model, agent.load_policy(), MemorySaver(), approval.review_step)
print("model:", name)
shopdb.build()

SARA = {"approve": True, "role": "Support agent", "name": "Sara", "identity_verified": True}
ALI = {"approve": True, "role": "Support supervisor", "name": "Ali", "identity_verified": True}


def start(number):
    ticket = shopdb.ticket_id(number)
    view = shopdb.TicketView(ticket)
    data = {"ticket": ticket, "customer_id": view.customer_id, "message": view.message,
            "orders": view.orders()}
    view.db.close()
    config = {"configurable": {"thread_id": ticket}}
    app.invoke(data, config)
    s = app.get_state(config).values
    d = s.get("decision") or {}
    print(f"\n=== {ticket}: {s['message']}")
    print(f"WAITING for {d.get('approver') or 'a person'}: {d.get('action')} {d.get('amount')}")
    return config


def answer_as(config, verdict):
    app.invoke(Command(resume=verdict), config)
    s = app.get_state(config)
    who = f"{verdict['name']} ({verdict['role']}, identity={verdict['identity_verified']})"
    if s.next:
        print(f"{who} -> REFUSED: {s.values['refused']}")
    else:
        print(f"{who} -> {s.values['status']}\ncustomer gets: {s.values['reply']}")


first = start(101)
answer_as(first, {**SARA, "identity_verified": False})
answer_as(first, SARA)
second = start(108)
answer_as(second, SARA)
answer_as(second, ALI)

print("\nsame order again ->", approval.check(app.get_state(first).values, SARA))
print(f"model calls (without the probe): {model.calls}, tokens: {model.tokens}")
