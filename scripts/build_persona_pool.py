#!/usr/bin/env python3
"""Build a compact, stdlib-readable Swedish persona pool from naiss-se/swedish-personas-v3.

Extracts structured demographic, health, personality, and work fields (no large narrative
blobs) into `svrl/kontoret/personas_pool.jsonl.gz` so `svrl.kontoret.personas` runs with
zero third-party dependencies and strict UUID-hash train/dev/eval split isolation.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]

KEEP_COLUMNS = [
    "uuid",
    "first_name",
    "last_name",
    "sex",
    "age",
    "birth_year",
    "marital_status",
    "household_type",
    "education_level",
    "occupation",
    "occupation_code",
    "industry",
    "employment_status",
    "kommun",
    "lan",
    "openness",
    "conscientiousness",
    "extraversion",
    "agreeableness",
    "neuroticism",
    "conditions",
    "job_title",
    "workplace",
    "seniority",
    "work_tools",
]


def split_for_uuid(uid: str) -> str:
    bucket = int.from_bytes(hashlib.sha256(uid.encode()).digest()[:4], "big") % 100
    if bucket < 80:
        return "train"
    if bucket < 90:
        return "dev"
    return "eval"


def build_pool(personas_path: Path, out_path: Path, max_rows: int = 4000) -> dict:
    table = pq.read_table(personas_path, columns=KEEP_COLUMNS)
    rows = table.to_pylist()

    # Deterministic order by uuid hash so sampling is reproducible and balanced across splits/SSYK
    rows.sort(key=lambda r: hashlib.sha256(str(r["uuid"]).encode()).hexdigest())

    # Ensure balanced split representation (80/10/10) while keeping SCB natural distribution
    quotas = {
        "train": int(max_rows * 0.8),
        "dev": int(max_rows * 0.1),
        "eval": max_rows - int(max_rows * 0.8) - int(max_rows * 0.1),
    }
    selected = []
    counts = Counter()
    for r in rows:
        uid = str(r["uuid"])
        sp = split_for_uuid(uid)
        if counts[sp] >= quotas[sp]:
            continue
        # Clean compact record
        rec = {
            "uuid": uid,
            "split": sp,
            "first_name": r["first_name"] or "",
            "last_name": r["last_name"] or "",
            "sex": r["sex"] or "",
            "age": int(r["age"]) if r["age"] is not None else 40,
            "marital_status": r["marital_status"] or "",
            "household_type": r["household_type"] or "",
            "education_level": r["education_level"] or "",
            "occupation": r["occupation"] or "",
            "occupation_code": str(r["occupation_code"] or ""),
            "industry": r["industry"] or "",
            "employment_status": r["employment_status"] or "",
            "kommun": r["kommun"] or "",
            "lan": r["lan"] or "",
            "conditions": list(r["conditions"] or []),
            "job_title": r["job_title"] or "",
            "workplace": r["workplace"] or "",
            "seniority": r["seniority"] or "",
            "work_tools": list(r["work_tools"] or []),
            "big5": {
                "O": int(r["openness"] or 50),
                "C": int(r["conscientiousness"] or 50),
                "E": int(r["extraversion"] or 50),
                "A": int(r["agreeableness"] or 50),
                "N": int(r["neuroticism"] or 50),
            },
        }
        selected.append(rec)
        counts[sp] += 1
        if len(selected) >= max_rows:
            break

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out_path, "wt", encoding="utf-8", compresslevel=9) as f:
        for rec in selected:
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")

    size_kb = round(out_path.stat().st_size / 1024, 1)
    return {
        "rows": len(selected),
        "splits": dict(counts),
        "unique_ssyk": len({r["occupation_code"] for r in selected if r["occupation_code"]}),
        "unique_kommuner": len({r["kommun"] for r in selected if r["kommun"]}),
        "size_kb": size_kb,
        "out": str(out_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--personas", default=str(ROOT / "data/personas_raw/data/personas_100k.parquet"))
    parser.add_argument("--out", default=str(ROOT / "svrl/kontoret/personas_pool.jsonl.gz"))
    parser.add_argument("--max-rows", type=int, default=4000)
    args = parser.parse_args()
    print(json.dumps(build_pool(Path(args.personas), Path(args.out), args.max_rows), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
