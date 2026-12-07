"""Optional hybrid deterministic + CascadeRLJudge reward adapter for GRPO / RLVR.

Keeps core `svenska-rl` 100% Python stdlib with zero mandatory ML dependencies.
At training time (e.g. TRL `GRPOTrainer` on Berzelius Hopper), plug in a calibrated
`CascadeRLJudge` (from `sv-decision/models/rl_judge.py`) to combine:
  1. Exact deterministic environment reward (`r_det` in [0, 1]) from `svenska-rl`.
  2. Dense conformal-gated Swedish rubric reward (`r_rubric` in [0, 1]) evaluating
     atomic `q:noul` criteria (factual grounding, klarspråk, FL 32 § motivation).

Anti-reward-hacking safeguards:
  - By default (`require_det_pass_for_rubric=True`), fluent prose with a wrong
    deterministic answer receives `r_rubric = 0.0` so models cannot hack style
    without getting the facts/decision right.
  - When `CascadeRLJudge` abstains (`mask == 0`), the adapter either falls back
    to `r_det` (`abstain_policy="det_only"`) or zeroes the reward (`"zero"`).
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any, Callable

from svrl.core import load

DEFAULT_SV_RUBRIC: list[tuple[str, str, float]] = [
    ("saklig_och_korrekt", "Är svaret sakligt korrekt och helt grundat i underlaget utan påhittade fakta eller lagrum?", 0.40),
    ("naturlig_svenska", "Är svaret skrivet på naturlig, idiomatisk svenska (klarspråk) utan anglicismer eller översättningssvenska?", 0.30),
    ("tydlig_motivering", "Är beslutet eller svaret tydligt motiverat enligt svensk förvaltningspraxis (FL 32 §)?", 0.30),
]

DEFAULT_JUDGE_SEARCH_PATHS = [
    "/proj/sellma/users/x_birmo/experiments/sv-decision/models/rl_judge.py",
    "/Users/birger/NAISS/sv-decision/models/rl_judge.py",
]


def load_cascade_judge(
    judge_module_path: str | None = None,
    **judge_kwargs: Any,
) -> Any:
    """Dynamically import and instantiate `CascadeRLJudge` from `sv-decision`."""
    candidates = []
    if judge_module_path:
        candidates.append(judge_module_path)
    env_path = os.environ.get("SV_DECISION_JUDGE_PATH")
    if env_path:
        candidates.append(env_path)
    candidates.extend(DEFAULT_JUDGE_SEARCH_PATHS)

    target = next((Path(p) for p in candidates if Path(p).exists()), None)
    if target is None:
        raise FileNotFoundError(
            "Could not locate `rl_judge.py`. Pass `judge_module_path` or set SV_DECISION_JUDGE_PATH."
        )

    spec = importlib.util.spec_from_file_location("sv_decision_rl_judge", str(target))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load module spec from {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CascadeRLJudge(**judge_kwargs)


def extract_task_rubrics(meta: dict[str, Any] | None) -> list[tuple[str, str, float]]:
    """Return environment-specific `(name, question, weight)` rubrics from task metadata, if any."""
    if not meta or not meta.get("rubrics"):
        return list(DEFAULT_SV_RUBRIC)
    out: list[tuple[str, str, float]] = []
    for item in meta["rubrics"]:
        if isinstance(item, dict):
            out.append((str(item["name"]), str(item["question"]), float(item.get("weight", 1.0))))
        elif isinstance(item, (list, tuple)) and len(item) == 3:
            out.append((str(item[0]), str(item[1]), float(item[2])))
    return out or list(DEFAULT_SV_RUBRIC)


class HybridRewardFunction:
    """TRL GRPOTrainer-compatible hybrid deterministic + CascadeRLJudge reward callable."""

    def __init__(
        self,
        environment_id: str,
        judge: Any | None = None,
        det_weight: float = 0.65,
        rubric_weight: float = 0.35,
        rubrics: list[tuple[str, str, float]] | None = None,
        require_det_pass_for_rubric: bool = True,
        abstain_policy: str = "det_only",
        split: str = "train",
    ):
        if abstain_policy not in ("det_only", "zero"):
            raise ValueError("abstain_policy must be 'det_only' or 'zero'")
        if det_weight < 0 or rubric_weight < 0 or (det_weight + rubric_weight) <= 0:
            raise ValueError("det_weight and rubric_weight must be non-negative with positive sum")
        self.environment_id = environment_id
        self.judge = judge
        self.det_weight = float(det_weight)
        self.rubric_weight = float(rubric_weight)
        self.rubrics = rubrics
        self.require_det_pass_for_rubric = require_det_pass_for_rubric
        self.abstain_policy = abstain_policy
        self.split = split

    def score_one(
        self,
        seed: int,
        completion: str,
        split: str | None = None,
        prompt_override: str | None = None,
    ) -> dict[str, Any]:
        env = load(self.environment_id)
        env.reset(int(seed), split or self.split)
        prompt = prompt_override if prompt_override is not None else env.public_prompt()
        det_res = env.step(completion)
        r_det = float(det_res["reward"])
        meta = det_res.get("info", {}).get("meta", {}) if isinstance(det_res.get("info"), dict) else {}

        if self.judge is None:
            return {
                "reward": round(r_det, 4),
                "r_det": round(r_det, 4),
                "r_rubric": None,
                "mask": 1,
                "judge_details": None,
            }

        if self.require_det_pass_for_rubric and r_det <= 0.0:
            return {
                "reward": 0.0,
                "r_det": round(r_det, 4),
                "r_rubric": 0.0,
                "mask": 1,
                "judge_details": {"skipped": "deterministic_failed"},
            }

        active_rubrics = self.rubrics or extract_task_rubrics(meta)
        j_res = self.judge.score_single(prompt, completion, rubrics=active_rubrics)
        r_rubric = float(j_res.get("reward", 0.0))
        mask = int(j_res.get("mask", 1))

        total_w = self.det_weight + self.rubric_weight
        if mask == 0:
            final_reward = r_det if self.abstain_policy == "det_only" else 0.0
        else:
            final_reward = (self.det_weight * r_det + self.rubric_weight * r_rubric) / total_w

        return {
            "reward": round(final_reward, 4),
            "r_det": round(r_det, 4),
            "r_rubric": round(r_rubric, 4),
            "mask": mask,
            "judge_details": j_res.get("details"),
        }

    def score_batch(
        self,
        prompts: list[str],
        completions: list[str],
        seeds: list[int],
        split: str | None = None,
    ) -> list[dict[str, Any]]:
        return [
            self.score_one(seed=s, completion=c, split=split, prompt_override=p)
            for p, c, s in zip(prompts, completions, seeds)
        ]

    def __call__(
        self,
        prompts: list[str],
        completions: list[str],
        seed: list[int] | None = None,
        seeds: list[int] | None = None,
        split: str | None = None,
        **kwargs: Any,
    ) -> list[float]:
        """TRL GRPOTrainer-compatible reward function returning `list[float]`."""
        seed_list = seeds if seeds is not None else seed
        if seed_list is None:
            raise ValueError("TRL batch must pass `seed` or `seeds` column from svenska-rl dataset")
        return [
            row["reward"]
            for row in self.score_batch(prompts, completions, seed_list, split=split)
        ]
