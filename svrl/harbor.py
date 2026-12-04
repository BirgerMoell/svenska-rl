"""Harbor-compatible task exporter and offline grader-audit for svenska-rl.

Exports `TypedEnvironment` tasks into the Harbor container layout used by
`practice.renaissancelabs.eu` (`RenaissanceLabsEU/practice`):

    tasks/<env_id>/<task_id>/
        task.toml
        instruction.md
        environment/
            Dockerfile
            prompt.txt
        solution/
            solve.sh
        tests/
            test.sh
            verify.py
            ground_truth.json

Agents run offline in `/app` and write `/app/answer.json` (with `{"answer": "SVAR: ..."}`
or a raw JSON/text value). `tests/test.sh` executes `tests/verify.py` and writes a graded
reward in `[0.0, 1.0]` to `/logs/verifier/reward.txt`.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from svrl.core import load, manifests

DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
COPY prompt.txt /app/prompt.txt
"""

TASK_TOML = """version = "1.0"

[metadata]
env = "{env_id}"
task_id = "{task_id}"
split = "{split}"
seed = {seed}
language = "sv"
isced_f = "{isced_f}"
ssyk_code = "{ssyk_code}"

[verifier]
timeout_sec = 30.0

[agent]
timeout_sec = 300.0
"""

VERIFY_PY = '''#!/usr/bin/env python3
"""Standalone Harbor verifier for svenska-rl typed tasks (pure stdlib)."""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ABSTAIN = "INFORMATION SAKNAS"


def norm(text: str) -> str:
    return re.sub(r"\\s+", " ", unicodedata.normalize("NFKC", text or "").casefold()).strip()


def key_norm(key) -> str:
    text = unicodedata.normalize("NFKD", str(key).strip().casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def parse_money(text: str):
    if not text:
        return None
    s = text.replace("\\u00a0", " ").replace("SEK", "kr").replace(":-", ",00")
    found = re.findall(r"-?\\d[\\d .]*(?:,\\d{1,2}|\\.\\d{2})?(?:\\s*kr)?", s, flags=re.I)
    if len(found) != 1:
        return None
    raw = re.sub(r"(?i)\\s*kr$", "", found[0]).strip().replace(" ", "")
    if "," in raw:
        whole, frac = raw.replace(".", "").split(",", 1)
        frac = (frac + "00")[:2]
    elif "." in raw and len(raw.rsplit(".", 1)[1]) == 2:
        whole, frac = raw.rsplit(".", 1)
        whole = whole.replace(".", "")
    else:
        whole, frac = raw.replace(".", ""), "00"
    sign = -1 if whole.startswith("-") else 1
    whole = whole.lstrip("-")
    if not whole.isdigit() or not frac.isdigit():
        return None
    return sign * (int(whole) * 100 + int(frac))


def parse_date(text: str):
    m = re.findall(r"\\b(\\d{4}-\\d{2}-\\d{2})\\b", text or "")
    return m[0] if len(m) == 1 else None


def parse_time(text: str):
    m = re.findall(r"\\b(\\d{2}:\\d{2})\\b", text or "")
    return m[0] if len(m) == 1 else None


def value_matches(expected, got) -> bool:
    if expected is None:
        return got is None
    if isinstance(expected, dict) and "money" in expected:
        return got is not None and parse_money(str(got)) == expected["money"]
    return got is not None and norm(str(got)) == norm(str(expected))


def extract_payload(answer_path: Path):
    if not answer_path.exists():
        return None, None
    raw = answer_path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return None, None
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict) and set(obj.keys()) == {"answer"}:
            return obj["answer"], str(obj["answer"])
        return obj, raw
    except json.JSONDecodeError:
        return raw, raw


def strip_svar(text: str) -> str:
    matches = list(re.finditer(r"(?im)^\\s*\\**\\s*svar\\s*\\**\\s*:\\s*", text))
    return text[matches[-1].end():].strip() if matches else text.strip()


def score(spec: dict, obj, raw_text: str) -> float:
    if obj is None:
        return 0.0
    text = strip_svar(raw_text) if isinstance(obj, str) else raw_text
    lines = text.splitlines() if isinstance(text, str) else []
    first = lines[0] if lines else ""
    is_abs = isinstance(text, str) and norm(text).strip(" .!") == norm(ABSTAIN)
    kind = spec["type"]
    if kind == "abstain":
        return 1.0 if is_abs else 0.0
    if is_abs:
        return 0.0
    if kind == "money":
        return 1.0 if first and parse_money(first) == spec["value"] else 0.0
    if kind == "date":
        return 1.0 if first and parse_date(first) == spec["value"] else 0.0
    if kind == "datetime":
        d = parse_date(first)
        t = parse_time(re.sub(r"\\d{4}-\\d{2}-\\d{2}", " ", first))
        return 1.0 if d == spec["date"] and t == spec["time"] else 0.0
    if kind == "integer":
        found = re.findall(r"-?\\d[\\d \\u00a0]*", first)
        val = int(re.sub(r"[ \\u00a0]", "", found[0])) if len(found) == 1 else None
        return 1.0 if val == spec["value"] else 0.0
    if kind == "text":
        targets = {norm(spec["value"]), *(norm(a) for a in spec.get("aliases", []))}
        return 1.0 if first and norm(first).strip(" .") in targets else 0.0
    if kind == "mapping":
        val = obj if isinstance(obj, dict) else None
        if val is None:
            try:
                val = json.loads(text)
            except Exception:
                return 0.0
        if not isinstance(val, dict):
            return 0.0
        expected = {key_norm(k): v for k, v in spec["value"].items()}
        got = {key_norm(k): v for k, v in val.items()}
        hits = sum(value_matches(v, got.get(k)) for k, v in expected.items())
        extra = len([k for k in got if k not in expected and got[k] is not None])
        s = max(0.0, (hits - extra) / len(expected))
        exact = hits == len(expected) and not extra
        return 1.0 if exact else (s if spec.get("partial") else 0.0)
    if kind == "strings":
        val = obj if isinstance(obj, list) else None
        if val is None:
            try:
                val = json.loads(text)
            except Exception:
                return 0.0
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            return 0.0
        got, expected = Counter(x.strip() for x in val), Counter(spec["value"])
        tp = sum((got & expected).values())
        total = sum(got.values()) + sum(expected.values())
        f1 = 2 * tp / total if total else 1.0
        exact = got == expected
        return 1.0 if exact else (f1 if spec.get("partial") else 0.0)
    return 0.0


def main() -> None:
    gt_path = Path(os.environ.get("SVRL_GT_PATH", "/tests/ground_truth.json"))
    ans_path = Path(os.environ.get("SVRL_ANSWER_PATH", "/app/answer.json"))
    reward_path = Path(os.environ.get("SVRL_REWARD_PATH", "/logs/verifier/reward.txt"))
    reward_path.parent.mkdir(parents=True, exist_ok=True)
    spec = json.loads(gt_path.read_text(encoding="utf-8"))
    obj, raw = extract_payload(ans_path)
    reward = score(spec, obj, raw or "")
    reward_path.write_text(f"{reward:.4f}\\n", encoding="utf-8")


if __name__ == "__main__":
    main()
'''

TEST_SH = """#!/usr/bin/env bash
set -euo pipefail
python3 "$(dirname "$0")/verify.py"
"""


def _make_executable(path: Path) -> None:
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _oracle_answer_payload(env) -> str:
    spec = env._task.spec
    ref = env.reference_completion()
    if spec["type"] in ("mapping", "strings"):
        # Write structured JSON directly for clean Harbor /app/answer.json consumption
        from svrl.answers import final_answer, parse_json
        parsed = parse_json(final_answer(ref))
        return json.dumps(parsed, ensure_ascii=False, indent=2)
    return json.dumps({"answer": ref}, ensure_ascii=False, indent=2)


def export_harbor_env(
    environment_id: str,
    out_dir: Path,
    *,
    train_count: int = 84,
    eval_count: int = 24,
) -> dict:
    """Export one TypedEnvironment into Harbor layout matching RenaissanceLabsEU/practice."""
    env = load(environment_id)
    if getattr(env, "interaction", "") != "typed_answer":
        return {"environment": environment_id, "skipped": True, "reason": "tool_episode (non-typed)"}

    manifest = next(m for m in manifests() if m["id"] == environment_id)
    isced_f = manifest.get("isced_f", "")
    ssyk_code = manifest.get("ssyk_code", "")

    env_root = Path(out_dir) / "tasks" / environment_id
    env_root.mkdir(parents=True, exist_ok=True)

    exported = 0
    for split, count in (("train", train_count), ("eval", eval_count)):
        for seed in range(count):
            env.reset(seed, split)
            task_id = f"{environment_id}-{split}-{seed:04d}"
            tdir = env_root / task_id
            (tdir / "environment").mkdir(parents=True, exist_ok=True)
            (tdir / "solution").mkdir(parents=True, exist_ok=True)
            (tdir / "tests").mkdir(parents=True, exist_ok=True)

            prompt = env.public_prompt()
            harbor_instruction = (
                f"{prompt}\n\n"
                "Skriv ditt slutliga svar till `/app/answer.json` "
                "(antingen `{\"answer\": \"SVAR: ...\"}` eller direkt som JSON-objekt/lista vid JSON-svar)."
            )
            (tdir / "instruction.md").write_text(harbor_instruction + "\n", encoding="utf-8")
            (tdir / "environment" / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
            (tdir / "environment" / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
            (tdir / "task.toml").write_text(
                TASK_TOML.format(
                    env_id=environment_id,
                    task_id=task_id,
                    split=split,
                    seed=seed,
                    isced_f=isced_f,
                    ssyk_code=ssyk_code,
                ),
                encoding="utf-8",
            )

            # Oracle solve.sh
            oracle_json = _oracle_answer_payload(env)
            solve_sh = (
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "cat <<'EOF' > \"${SVRL_ANSWER_PATH:-/app/answer.json}\"\n"
                f"{oracle_json}\n"
                "EOF\n"
            )
            solve_path = tdir / "solution" / "solve.sh"
            solve_path.write_text(solve_sh, encoding="utf-8")
            _make_executable(solve_path)

            # Verifier tests/
            (tdir / "tests" / "ground_truth.json").write_text(
                json.dumps(env._task.spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            verify_path = tdir / "tests" / "verify.py"
            verify_path.write_text(VERIFY_PY, encoding="utf-8")
            _make_executable(verify_path)
            test_sh_path = tdir / "tests" / "test.sh"
            test_sh_path.write_text(TEST_SH, encoding="utf-8")
            _make_executable(test_sh_path)
            exported += 1

    return {
        "environment": environment_id,
        "skipped": False,
        "exported": exported,
        "train": train_count,
        "eval": eval_count,
        "path": str(env_root),
    }


def audit_harbor_env(env_dir: Path, max_tasks: int = 24) -> dict:
    """Offline grader-audit: check oracle = 1.0, trivial/adversarial = 0.0, 0 crashes."""
    task_dirs = sorted(p for p in Path(env_dir).iterdir() if p.is_dir())
    eval_dirs = [p for p in task_dirs if "-eval-" in p.name][:max_tasks]
    sample_dirs = eval_dirs or task_dirs[:max_tasks]

    oracle_pass = 0
    adversarial_crashes = 0
    trivial_rewards = []

    adversarial_payloads = [
        "",
        "{}",
        "[]",
        "not json at all {{{",
        json.dumps({"answer": ""}),
        json.dumps({"answer": "SVAR: 0"}),
        json.dumps({"answer": "SVAR: " + "x" * 5000}),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for tdir in sample_dirs:
            ans_path = tmp_path / "answer.json"
            rew_path = tmp_path / "reward.txt"
            env_vars = {
                **os.environ,
                "SVRL_GT_PATH": str(tdir / "tests" / "ground_truth.json"),
                "SVRL_ANSWER_PATH": str(ans_path),
                "SVRL_REWARD_PATH": str(rew_path),
            }
            # 1. Run oracle
            subprocess.run(["bash", str(tdir / "solution" / "solve.sh")], env=env_vars, check=True)
            subprocess.run([sys.executable, str(tdir / "tests" / "verify.py")], env=env_vars, check=True)
            r = float(rew_path.read_text(encoding="utf-8").strip())
            if r == 1.0:
                oracle_pass += 1

            # 2. Run adversarial / trivial payloads
            for payload in adversarial_payloads:
                ans_path.write_text(payload, encoding="utf-8")
                proc = subprocess.run([sys.executable, str(tdir / "tests" / "verify.py")], env=env_vars)
                if proc.returncode != 0:
                    adversarial_crashes += 1
                else:
                    trivial_rewards.append(float(rew_path.read_text(encoding="utf-8").strip()))

    mean_trivial = sum(trivial_rewards) / len(trivial_rewards) if trivial_rewards else 0.0
    return {
        "tasks_checked": len(sample_dirs),
        "oracle_pass": oracle_pass,
        "oracle_rate": round(oracle_pass / max(1, len(sample_dirs)), 4),
        "adversarial_crashes": adversarial_crashes,
        "trivial_mean_reward": round(mean_trivial, 4),
        "passed": oracle_pass == len(sample_dirs) and adversarial_crashes == 0 and mean_trivial <= 0.1,
    }
