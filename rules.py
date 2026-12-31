"""Support rules from Section 8 of the handbook, in Python. No model, no API calls.

The model will later say WHAT the customer reports. This file decides what follows.
It only recommends: a human approves (clause 8.9)."""
from datetime import date

import shopdb

VERSION = "B-2.0"

ISSUES = ("safety_fault", "fault", "damaged_by_customer", "change_of_mind",
          "double_charge", "not_arrived", "account_hacked", "general")
WANTS = ("refund", "replacement", "unsure")

AGENT_LIMIT = 5000        # 8.5
SUPERVISOR_LIMIT = 25000  # 8.6, above it: Finance Manager (8.7)
REFUND_DAYS = 14          # 8.3
REPLACEMENT_DAYS = 60     # 8.3
LATE_DAYS = 7             # 8.20
BUSINESS_LIMIT = 100000   # 8.27

CATEGORY = {"safety_fault": "Product Fault", "fault": "Product Fault",
            "damaged_by_customer": "Product Fault", "change_of_mind": "Billing",
            "double_charge": "Billing", "not_arrived": "Delivery",
            "account_hacked": "Account", "general": "Other"}
TEAM = {"Billing": "billing@zarmeen.example", "Delivery": "delivery@zarmeen.example",
        "Product Fault": "faults@zarmeen.example", "Account": "accounts@zarmeen.example",
        "Other": "help@zarmeen.example"}                                    # Annex D
FIRST_RESPONSE = {"Urgent": "1 hour", "High": "4 hours", "Medium": "1 working day",
                  "Low": "3 working days"}                                  # 8.2


def approver_for(amount):
    if amount <= AGENT_LIMIT:
        return "Support agent"
    if amount <= SUPERVISOR_LIMIT:
        return "Support supervisor"
    return "Finance Manager"


def days_since(iso_day, today):
    return (today - date.fromisoformat(iso_day)).days


def decide(issue, wants, order, today=shopdb.TODAY):
    """issue: one of ISSUES. wants: one of WANTS. order: a row from the database, or None.

    action is one of: refund, replacement, refund_or_new_delivery, refuse,
    escalate, ask_customer, answer."""
    if issue not in ISSUES or wants not in WANTS:
        raise ValueError(f"unknown issue or wish: {issue!r}, {wants!r}")

    out = {"category": CATEGORY[issue], "priority": "Medium", "action": "ask_customer",
           "amount": 0, "approver": "", "clauses": ["8.1", "8.20"], "notes": [],
           "to_supervisor_now": False}

    def result(action, *clauses, note="", amount=0, approver=""):
        out["action"] = action
        out["clauses"] += clauses
        if note:
            out["notes"].append(note)
        if amount:
            out["amount"] = amount
            out["approver"] = approver or approver_for(amount)
            out["clauses"] += ["8.5" if amount <= AGENT_LIMIT else
                               "8.6" if amount <= SUPERVISOR_LIMIT else "8.7",
                               "8.9", "8.19"]
            if amount > SUPERVISOR_LIMIT and out["priority"] != "Urgent":
                out["priority"] = "High"
        elif approver:
            out["approver"] = approver
        out["needs_human"] = bool(out["approver"]) or out["to_supervisor_now"]
        out["needs_identity_check"] = out["amount"] > 0
        out["team"] = TEAM[out["category"]]
        out["first_response"] = FIRST_RESPONSE[out["priority"]]
        out["clauses"] = list(dict.fromkeys(out["clauses"]))
        return out

    # priority that does not depend on the order (8.20)
    if issue in ("safety_fault", "double_charge", "account_hacked"):
        out["priority"] = "Urgent"
    elif issue == "general":
        out["priority"] = "Low"
    if issue == "safety_fault":
        out["to_supervisor_now"] = True
        out["clauses"].append("8.10")

    if issue == "general":
        return result("answer", note="answer from the handbook")
    if issue == "account_hacked":
        return result("escalate", "6.7", note="account team must verify the customer")
    if order is None:
        return result("ask_customer", note="ask for the order number")
    if order["price"] > BUSINESS_LIMIT:
        return result("escalate", "8.27", note="business contract may apply",
                      approver="Support supervisor")

    price, fee = order["price"], order["delivery_fee"]

    if issue == "double_charge":
        if order["times_charged"] < 2:
            return result("escalate", "8.17", note="records show only one payment",
                          approver="Support supervisor")
        return result("refund", "8.17", "8.8", amount=price + fee,
                      note="duplicate payment")

    if issue == "not_arrived":
        if order["delivered_on"]:
            return result("escalate", "8.18", note="records say it was delivered",
                          approver="Support supervisor")
        late = days_since(order["expected_on"], today)
        if late <= 0:
            return result("answer", note="not late yet")
        if late >= LATE_DAYS:
            out["priority"] = "High"
        if late > REFUND_DAYS:
            return result("escalate", "8.18", note="more than 14 days after expected date",
                          approver="Support supervisor")
        if wants == "replacement":
            return result("replacement", "8.18", note="new delivery",
                          approver="Support agent")
        action = "refund" if wants == "refund" else "refund_or_new_delivery"
        return result(action, "8.18", "8.13", "8.8", amount=price,
                      note="delivery fee not included (8.13)")

    # the remaining issues are about a delivered item
    if not order["delivered_on"]:
        return result("escalate", "8.3", note="records say it was not delivered",
                      approver="Support supervisor")
    age = days_since(order["delivered_on"], today)

    if order["digital"] and order["activated"]:
        return result("refuse", "8.4", note="digital product already activated")

    if issue == "damaged_by_customer":
        most = price * 70 // 100
        return result("refund", "8.14", amount=most, note="partial refund, at most this amount",
                      approver="Support supervisor" if most <= SUPERVISOR_LIMIT else "")

    if issue == "change_of_mind":
        if wants == "replacement" or age > REFUND_DAYS:
            return result("refuse", "8.3", note=f"delivered {age} days ago, no fault reported")
        return result("refund", "8.3", "8.13", "8.16", "8.8", amount=price,
                      note="customer pays return shipping, delivery fee not refunded")

    # fault or safety_fault
    if age > REPLACEMENT_DAYS:
        return result("refuse", "8.3", note=f"delivered {age} days ago, over 60 days")
    if wants == "replacement" or (wants == "refund" and age > REFUND_DAYS):
        note = "" if wants == "replacement" else "refund window is over, replacement only"
        return result("replacement", "8.3", "8.15", "8.16", note=note, approver="Support agent")
    if wants == "unsure":
        return result("ask_customer", "8.3",
                      note="ask: refund or replacement?" if age <= REFUND_DAYS
                      else "offer a replacement")
    return result("refund", "8.3", "8.13", "8.16", "8.8", amount=price + fee,
                  note="delivery fee included (fault)")
