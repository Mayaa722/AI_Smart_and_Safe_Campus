"""Rules and router tests with a fake model (no Cloudflare calls). Run: python test_orchestrator.py"""
import unittest

from llm_client import CloudflareError
from orchestrator import PLANNING, SUPPORT, apply_rules, route


class Fake:
    def __init__(self, answer="PLAN"):
        self.answer, self.calls = answer, 0

    def reply(self, *args, **kwargs):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Rules(unittest.TestCase):
    def check(self, message, agent, rule, last=""):
        self.assertEqual(apply_rules(message, last), (agent, rule), message)

    def test_clear(self):
        self.check("Help me make a study plan", PLANNING, 4)
        self.check("Help me prepare for my Deep Learning quiz on Wednesday", PLANNING, 4)
        self.check("I feel lonely lately", SUPPORT, 5)
        self.check("I'm stressed about my deadline", SUPPORT, 5)

    def test_no_plan(self):
        self.check("I don't want a plan", SUPPORT, 2, PLANNING)
        self.check("stop planning please", SUPPORT, 2, PLANNING)
        self.check("just listen to me", SUPPORT, 2)

    def test_unclear(self):
        self.check("I'm so stressed, help me plan", None, 3)
        self.check("I don’t know how to plan my life anymore", None, 3)
        self.check("my group project is a mess", None, 7)
        self.check("my dog died", None, 7, PLANNING)
        self.check("the planet is big", None, 7)

    def test_short_answer(self):
        self.check("yes", PLANNING, 6, PLANNING)
        self.check("2 hours", PLANNING, 6, PLANNING)
        self.check("tomorrow", SUPPORT, 6)


class Router(unittest.TestCase):
    def test_model_only_when_unclear(self):
        fake = Fake()
        route(fake, "I feel sad")
        self.assertEqual(fake.calls, 0)
        self.assertEqual(route(fake, "my group project is a mess")[0], PLANNING)
        self.assertEqual(fake.calls, 1)

    def test_bad_answer_or_error_means_support(self):
        for answer in ("maybe both", CloudflareError("HTTP 429")):
            self.assertEqual(route(Fake(answer), "hmm what now friend of mine")[0], SUPPORT)


if __name__ == "__main__":
    unittest.main()
