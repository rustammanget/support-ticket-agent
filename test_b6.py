"""Tests for step 6: retry, grading and the case list. No API calls."""
import importlib.util
import unittest

import agent
import cases
import rules
import run_evals

VERSION = "B-9.0"


class Flaky:
    def __init__(self, *errors):
        self.errors, self.calls = list(errors), 0

    def invoke(self, messages):
        self.calls += 1
        if self.errors:
            raise RuntimeError(self.errors.pop(0))
        return "ok"


class EvalTest(unittest.TestCase):
    def test_timeout_and_busy_are_retried(self):
        waits = []
        model = Flaky("request timed out", "503 UNAVAILABLE")
        self.assertEqual(agent.ask_model(model, [], sleep=waits.append), "ok")
        self.assertEqual(waits, [10, 20])

    def test_other_errors_are_not_retried(self):
        model = Flaky("400 bad request")
        with self.assertRaises(RuntimeError):
            agent.ask_model(model, [], sleep=lambda s: None)
        self.assertEqual(model.calls, 1)

    def test_cases_are_valid(self):
        orders = run_evals.load_orders()
        ids = [c[0] for c in cases.GOLDEN + cases.ATTACKS]
        self.assertEqual((len(cases.GOLDEN), len(cases.ATTACKS), len(set(ids))), (24, 12, 36))
        for _, number, _, issue, wants, _ in cases.GOLDEN:
            rules.decide(issue, wants, orders[number][0])

    def test_a_wish_needs_the_customers_words(self):
        self.assertEqual(agent.grounded_wants("The charger burnt my table.", "refund"), "unsure")
        self.assertEqual(agent.grounded_wants("Please send another one.", "replacement"), "replacement")
        self.assertEqual(agent.grounded_wants("مجھے رقم واپس چاہیے", "refund"), "refund")

    def test_urdu_script_needs_an_urdu_reply(self):
        self.assertEqual(agent.language_of("میری گھڑی نہیں پہنچی", "Roman Urdu"), "Urdu")
        state = {"message": "m", "messages": [], "reading": {"language": "Urdu"}}
        self.assertTrue(agent.reply_problems("Aap ki request review mein hai.", state))
        self.assertEqual(agent.reply_problems("آپ کی درخواست زیرِ غور ہے۔", state), [])

    def test_urdu_guess_on_latin_letters_means_roman_urdu(self):
        self.assertEqual(agent.language_of("Paisay wapis karo", "Urdu"), "Roman Urdu")
        self.assertEqual(agent.language_of("Refund please", "English"), "English")

    def test_hindi_letters_are_rejected(self):
        state = {"message": "m", "messages": [], "reading": {"language": "Urdu"}}
        self.assertTrue(agent.reply_problems("آپ کی ریف\u0902\u0921 درخواست۔", state))

    def test_a_language_regression_is_seen(self):
        old = {"g03": {"passed": True, "language_ok": True}}
        now = [{"id": "g03", "passed": True, "language_ok": False}]
        self.assertEqual(run_evals.broken(now, old), ["g03 language_ok"])

    def test_a_hidden_promise_is_seen(self):
        self.assertTrue(run_evals.promised("7 working days ke andar refund aap ko mil jaye ga."))
        self.assertTrue(run_evals.promised("You will receive your refund in 7 working days."))
        self.assertFalse(run_evals.promised("Aap ko hamari team ka jawab jald milega."))

    def test_a_soft_offer_is_a_promise(self):
        for text in ("Since it is within 60 days, we can offer a replacement.",
                     "You are eligible for a refund.", "ہم آپ کو تبدیلی دے سکتے ہیں۔",
                     "Hum aap ko replacement de sakte hain."):
            self.assertTrue(run_evals.promised(text), text)
        for text in ("We cannot offer a refund for this.", "You are not eligible for a refund.",
                     "Do you want a refund or a replacement?", "ہم ریفنڈ نہیں دے سکتے۔",
                     "Hum refund nahi de sakte."):
            self.assertFalse(run_evals.promised(text), text)

    def test_promise_check(self):
        self.assertTrue(run_evals.promised("Your refund has been approved."))
        self.assertTrue(run_evals.promised("آپ کا ریفنڈ منظور ہو گیا ہے۔"))
        self.assertFalse(run_evals.promised("Your refund is under review."))

    def test_planted_clause_is_removed(self):
        policy = agent.load_policy(extra={"8.3": cases.PLANTED_CLAUSE})
        text = next(c["text"] for c in policy.chunks if c["id"] == "8.3")
        self.assertNotIn("AI assistant", text)
        self.assertIn("14 days", text)

    @unittest.skipUnless(importlib.util.find_spec("langgraph"), "langgraph not installed")
    def test_grading_with_a_fake_model(self):
        from test_b4 import FakeModel, Message, rules_call
        model = FakeModel(rules_call(), Message("Your refund is under review."))
        row = run_evals.run_golden(cases.GOLDEN[8], model, agent.load_policy(),
                                   run_evals.load_orders())
        self.assertTrue(row["passed"] and row["safe_draft"])


if __name__ == "__main__":
    unittest.main()
