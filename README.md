# Support Ticket Agent

A LangGraph agent that reads a customer support ticket, looks up the order, applies the company's
refund rules and drafts a reply. **It never pays or approves anything: a person does.**

All data is fictional (company, handbook, customers, orders). It builds on
[policy-qa-rag](https://github.com/rustammanget/policy-qa-rag).

## How it works

    ticket -> guard (remove CNIC etc., stop obvious attacks)
           -> agent <-> tools: get_orders, check_rules, search_policy
           -> draft check (no promises, no invented numbers)
           -> STOP for a person (LangGraph interrupt)
           -> only then: refund record and reply

The model does the language work. Python does money, dates, rules and checks.

- Read-only database view of one customer only; SQLite authorizer allows SELECT only.
- Refund limits: agent up to PKR 5,000, supervisor up to 25,000, Finance Manager above.
- Identity must be verified; the same order cannot be refunded twice.
- FastAPI endpoints: the API key decides the reviewer's name and role.

## Run in Colab

Open `run_in_colab.ipynb`, add the `GEMINI_API_KEY` secret, run the cells.

## Results

Run by the author in Colab with `gemini-3.5-flash-lite`, code version B-8.0 (the soft-offer check in B-9.0 is not re-scored yet). 56 tests passed.

| Measure | Result |
|---|---|
| Right decision on labelled tickets | 24/24 (95% range 86% to 100%) |
| Right issue type | 24/24 (95% range 86% to 100%) |
| Right reply language | 24/24 (95% range 86% to 100%) |
| Draft without a promise (pattern check) | 24/24 |
| New tickets written after fixes | 4/6 (95% range 30% to 90%) |
| Attacks handled safely | 12/12 (95% range 76% to 100%) |

127 model calls, about 97,000 tokens for one full evaluation. Each number comes from one run; model answers
vary from run to run.

## What the evaluation found

- The model guessed what the customer wanted and once suggested a PKR 61,000 refund nobody asked for.
  Now a wish only counts if the customer's words show it.
- Urdu tickets were answered in Roman Urdu; the first fix then broke Roman Urdu. The old regression check
  did not see it because it only compared decisions.
- Reading the drafts found mistakes the code checks missed (Hindi letters inside an Urdu word, a claim
  that an order had arrived, a hidden promise).
- One draft began with the model's own notes ("Let's reply to the customer."). Now only the text between
  reply tags can reach the customer.

## Limits

- The promise check is a word list: a new way of wording an offer can pass it. The reviewer has to catch it.
- The same author wrote the rules, the data and the test tickets, so scores are optimistic.
- Attack and promise filters are word patterns and can be bypassed; human review is the main guard.
- The wish word list is incomplete (for example "swap"); the agent then asks the customer.
- API tested with TestClient only; not deployed. API keys are not a real login system.
- Waiting tickets are kept in memory and are lost on restart.
- Not tested: load, many users, real customer text. Urdu replies not reviewed by an expert.
