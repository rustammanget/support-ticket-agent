"""Human approval. Nothing is written or promised before a person says yes (clause 8.9).

The graph stops with interrupt(); a person answers with a verdict:
{"approve": True, "role": "Support agent", "name": "Sara", "identity_verified": True}"""
import json
import sqlite3
import time

import shopdb

VERSION = "B-5.0"

RECORDS = "ticket_records.jsonl"
RANK = {"Support agent": 1, "Support supervisor": 2, "Finance Manager": 3}
MONEY_OR_GOODS = ("refund", "replacement")

APPROVED = {
    "refund": {
        "English": "Your refund of PKR {amount} is approved. It will be paid to the original "
                   "payment method within 7 working days.",
        "Urdu": "آپ کا {amount} روپے کا ریفنڈ منظور ہو گیا ہے۔ یہ 7 کاروباری دنوں میں اسی ذریعے "
                "سے ادا ہو گا جس سے ادائیگی کی گئی تھی۔",
        "Roman Urdu": "Aap ka PKR {amount} ka refund manzoor ho gaya hai. Yeh 7 working days mein "
                      "usi tareeqe se wapis hoga jis se payment ki thi."},
    "replacement": {
        "English": "Your replacement is approved. It will be sent within 5 working days.",
        "Urdu": "آپ کی متبادل چیز منظور ہو گئی ہے۔ یہ 5 کاروباری دنوں میں بھیجی جائے گی۔",
        "Roman Urdu": "Aap ka replacement manzoor ho gaya hai. Yeh 5 working days mein bheja "
                      "jayega."},
}


def already_done(db, order_id):
    row = db.execute("SELECT 1 FROM refunds WHERE order_id=? AND status='approved'",
                     (order_id,)).fetchone()
    return row is not None


def check(state, verdict, path=shopdb.DB_FILE):
    """Return why this verdict cannot be accepted, or "" if it can."""
    if not isinstance(verdict, dict) or not isinstance(verdict.get("approve"), bool):
        return "answer must have approve: true or false"
    role = verdict.get("role")
    if role not in RANK or not str(verdict.get("name", "")).strip():
        return "a name and a known role are required"
    if not verdict["approve"]:
        return ""
    decision = state.get("decision")
    if not decision:
        return "there is no recommendation to approve; reject it and handle it by hand"
    needed = decision["approver"]
    if needed and RANK[role] < RANK[needed]:
        return f"{needed} or higher must approve this"
    if decision["action"] in MONEY_OR_GOODS:
        if verdict.get("identity_verified") is not True and decision["action"] == "refund":
            return "identity is not verified (clause 8.19)"
        db = sqlite3.connect(path)
        try:
            if already_done(db, decision["order_id"]):
                return f"order {decision['order_id']} was already refunded"
        finally:
            db.close()
    return ""


def apply(state, verdict, path=shopdb.DB_FILE, records=RECORDS):
    """Write the result. Call only after check() returned ""."""
    decision, reading = state.get("decision") or {}, state.get("reading") or {}
    action = decision.get("action", "none")
    reply = ""
    if verdict["approve"]:
        outcome = "approved"
        reply = state.get("reply", "")
        if action in APPROVED:
            reply = APPROVED[action][reading["language"]].format(amount=f"{decision['amount']:,}")
    else:
        outcome = "rejected"

    db = sqlite3.connect(path)
    try:
        if outcome == "approved" and action == "refund":
            db.execute("INSERT INTO refunds(ticket_id, customer_id, order_id, amount, status, "
                       "approver) VALUES (?,?,?,?,?,?)",
                       (state["ticket"], state["customer_id"], decision["order_id"],
                        decision["amount"], "approved", verdict["name"]))
        if outcome == "approved" and action in MONEY_OR_GOODS:
            db.execute("UPDATE tickets SET status='resolved' WHERE ticket_id=?",
                       (state["ticket"],))
        db.commit()
    finally:
        db.close()

    record = {  # clause 8.22
        "time": time.strftime("%Y-%m-%d %H:%M:%S"), "ticket": state["ticket"],
        "customer": state["customer_id"], "category": decision.get("category"),
        "priority": decision.get("priority"), "summary": reading.get("summary"),
        "action": action, "amount": decision.get("amount", 0), "decision": outcome,
        "approver": verdict["name"], "role": verdict["role"]}
    with open(records, "a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"status": outcome, "outcome": outcome, "reply": reply, "refused": ""}


def what_the_person_sees(state):
    decision = state.get("decision") or {}
    return {"ticket": state.get("ticket"), "message": state["message"],
            "action": decision.get("action"), "amount": decision.get("amount"),
            "needed_role": decision.get("approver"), "draft": state.get("reply"),
            "flags": state.get("flags"), "why_asked_again": state.get("refused", "")}


def review_step(state):
    """The graph node. Nothing may be written before interrupt(): the node runs again on resume."""
    from langgraph.types import interrupt

    verdict = interrupt(what_the_person_sees(state))
    reason = check(state, verdict)
    if reason:
        return {"status": "waiting", "refused": reason}
    return apply(state, verdict)
