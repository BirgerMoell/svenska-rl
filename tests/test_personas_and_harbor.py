"""Tests for persona pool split isolation, persona-grounded environments, and Harbor export/audit."""
from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from svrl.core import load, manifests
from svrl.harbor import audit_harbor_env, export_harbor_env
from svrl.kontoret.personas import load_pool, sample_persona


def _persona_env_ids() -> list[str]:
    return [m["id"] for m in manifests() if "swedish-personas" in m.get("data_source", "")]


class PersonaPoolTests(unittest.TestCase):
    def test_persona_pool_has_strict_split_isolation(self):
        pool = load_pool()
        self.assertGreaterEqual(len(pool), 1000)
        by_split = {sp: {p.uuid for p in pool if p.split == sp} for sp in ("train", "dev", "eval")}
        for sp, ids in by_split.items():
            self.assertGreater(len(ids), 100, f"empty split {sp}")
        self.assertFalse(by_split["train"] & by_split["dev"])
        self.assertFalse(by_split["train"] & by_split["eval"])
        self.assertFalse(by_split["dev"] & by_split["eval"])

    def test_sample_persona_respects_split_even_with_narrow_filter(self):
        rng = random.Random(123)
        for sp in ("train", "dev", "eval"):
            p = sample_persona(rng, split=sp, ssyk_prefix="9999", lan="Finns Inte")
            self.assertEqual(p.split, sp)

    def test_persona_envs_never_leak_uuids_across_splits(self):
        env_ids = _persona_env_ids()
        self.assertGreaterEqual(len(env_ids), 40)
        for eid in env_ids:
            env = load(eid)
            seen = {}
            for sp in ("train", "dev", "eval"):
                uuids = set()
                for seed in range(15):
                    env.reset(seed, sp)
                    uuids.update(env._task.meta["persona_uuids"])
                seen[sp] = uuids
            self.assertFalse(seen["train"] & seen["eval"], f"persona UUID leak in {eid}")
            self.assertFalse(seen["train"] & seen["dev"], f"persona UUID leak in {eid}")
            self.assertFalse(seen["dev"] & seen["eval"], f"persona UUID leak in {eid}")


class HarborExportAuditTests(unittest.TestCase):
    def test_harbor_export_and_grader_audit_pass(self):
        typed_ids = [
            m["id"] for m in manifests()
            if m.get("interaction") == "typed_answer" and "swedish-personas" in m.get("data_source", "")
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for eid in typed_ids:
                res = export_harbor_env(eid, root, train_count=2, eval_count=4)
                self.assertFalse(res["skipped"])
                audit = audit_harbor_env(root / "tasks" / eid, max_tasks=4)
                self.assertTrue(audit["passed"], f"audit failed for {eid}: {audit}")
                self.assertEqual(audit["oracle_rate"], 1.0)
                self.assertEqual(audit["adversarial_crashes"], 0)
                self.assertLessEqual(audit["trivial_mean_reward"], 0.1)


if __name__ == "__main__":
    unittest.main()
