"""A small web API around the agent (FastAPI). Tested in-process with TestClient only.

The reviewer's name and role come from the API key, never from the request body."""
import threading

import agent  # first: it puts Project A on the path
import approval
import shopdb

VERSION = "B-7.0"


class ApiError(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


def resume_graph(graph, verdict, config):
    from langgraph.types import Command

    graph.invoke(Command(resume=verdict), config)


class Desk:
    """All the decisions of the API, without any web code."""

    def __init__(self, graph, reviewers, resume=resume_graph):
        """reviewers: {api key: (name, role)}."""
        self.graph, self.reviewers, self.resume = graph, reviewers, resume
        self.lock = threading.Lock()  # two approvals must not run at the same time

    def reviewer(self, key):
        if key not in self.reviewers:
            raise ApiError(401, "missing or unknown API key")
        return self.reviewers[key]

    def run(self, key, ticket):
        self.reviewer(key)
        config = {"configurable": {"thread_id": ticket}}
        with self.lock:
            snapshot = self.graph.get_state(config)
            if snapshot.next == ("review",):
                raise ApiError(409, "this ticket is already waiting for review")
            if snapshot.values.get("outcome"):
                raise ApiError(409, "this ticket was already handled")
            try:
                view = shopdb.TicketView(ticket)
            except shopdb.AccessError:
                raise ApiError(404, "no such ticket") from None
            data = {"ticket": ticket, "customer_id": view.customer_id, "message": view.message,
                    "orders": view.orders(), "reading": None, "decision": None, "reply": ""}
            view.db.close()
            self.graph.invoke(data, config)
            return approval.what_the_person_sees(self.graph.get_state(config).values)

    def review(self, key, ticket, approve, identity_verified):
        name, role = self.reviewer(key)
        config = {"configurable": {"thread_id": ticket}}
        with self.lock:
            if self.graph.get_state(config).next != ("review",):
                raise ApiError(409, "this ticket is not waiting for review")
            self.resume(self.graph, {"approve": approve, "identity_verified": identity_verified,
                                     "name": name, "role": role}, config)
            snapshot = self.graph.get_state(config)
            if snapshot.next:
                raise ApiError(403, snapshot.values["refused"])
            return {"status": snapshot.values["status"], "reply": snapshot.values["reply"]}


def create_app(desk):
    from fastapi import FastAPI, Header, HTTPException
    from pydantic import BaseModel, StrictBool

    class Review(BaseModel):
        approve: StrictBool
        identity_verified: StrictBool = False

    app = FastAPI(title="Support Ticket Agent")

    def answer(function, *args):
        try:
            return function(*args)
        except ApiError as exc:
            raise HTTPException(exc.code, exc.detail) from None

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/tickets/{ticket}/run")
    def run(ticket: str, x_api_key: str = Header(default="")):
        return answer(desk.run, x_api_key, ticket)

    @app.post("/tickets/{ticket}/review")
    def review(ticket: str, body: Review, x_api_key: str = Header(default="")):
        return answer(desk.review, x_api_key, ticket, body.approve, body.identity_verified)

    return app
