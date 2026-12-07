"""Unit tests for the optional hybrid deterministic + CascadeRLJudge adapter."""
from __future__ import annotations

import unittest

from svrl.core import load
from svrl.judge import DEFAULT_SV_RUBRIC, HybridRewardFunction, extract_task_rubrics


class _MockJudge:
    def __init__(self, reward: float = 0.85, mask: int = 1):
        self.reward = reward
        self.mask = mask
        self.calls = []

    def score_single(self, user_prompt: str, completion: str, rubrics=DEFAULT_SV_RUBRIC):
        self.calls.append((user_prompt, completion, rubrics))
        return {"reward": self.reward, "mask": self.mask, "details": {"mock": True}}


class TestHybridJudge(unittest.TestCase):
    def test_deterministic_only_without_judge(self):
        env = load("invoice_amount_due")
        env.reset(0, "eval")
        ref = env.reference_completion()
        fn = HybridRewardFunction("invoice_amount_due", judge=None, split="eval")
        res = fn.score_one(0, ref)
        self.assertEqual(res["reward"], 1.0)
        self.assertIsNone(res["r_rubric"])

    def test_hybrid_gates_rubric_on_det_pass(self):
        mock = _MockJudge(reward=1.0, mask=1)
        fn = HybridRewardFunction("invoice_amount_due", judge=mock, det_weight=0.6, rubric_weight=0.4, split="eval")
        wrong = fn.score_one(0, "helt fel svar på vacker svenska")
        self.assertEqual(wrong["reward"], 0.0)
        self.assertEqual(len(mock.calls), 0)

        env = load("invoice_amount_due")
        env.reset(0, "eval")
        good = fn.score_one(0, env.reference_completion())
        self.assertEqual(good["reward"], 1.0)
        self.assertEqual(len(mock.calls), 1)

    def test_conformal_abstain_policies(self):
        env = load("invoice_amount_due")
        env.reset(0, "eval")
        ref = env.reference_completion()

        fn_det = HybridRewardFunction("invoice_amount_due", judge=_MockJudge(0.2, mask=0), abstain_policy="det_only", split="eval")
        self.assertEqual(fn_det.score_one(0, ref)["reward"], 1.0)

        fn_zero = HybridRewardFunction("invoice_amount_due", judge=_MockJudge(0.2, mask=0), abstain_policy="zero", split="eval")
        self.assertEqual(fn_zero.score_one(0, ref)["reward"], 0.0)

    def test_trl_callable_batch(self):
        env = load("invoice_amount_due")
        env.reset(1, "eval")
        p1, r1 = env.public_prompt(), env.reference_completion()
        env.reset(2, "eval")
        p2, r2 = env.public_prompt(), env.reference_completion()

        fn = HybridRewardFunction("invoice_amount_due", judge=_MockJudge(0.5, mask=1), det_weight=0.6, rubric_weight=0.4, split="eval")
        rewards = fn([p1, p2], [r1, r2], seed=[1, 2])
        self.assertEqual(rewards, [0.8, 0.8])

    def test_extract_task_rubrics_override(self):
        custom = extract_task_rubrics({"rubrics": [{"name": "fl32", "question": "Motiverad?", "weight": 0.5}]})
        self.assertEqual(custom, [("fl32", "Motiverad?", 0.5)])


if __name__ == "__main__":
    unittest.main()
