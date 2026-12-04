"""Seeded Swedish persona sampler backed by `naiss-se/swedish-personas-v3`.

Pure Python standard library (reads `svrl/kontoret/personas_pool.jsonl.gz` or a custom
JSONL/JSONL.gz file via `SVRL_PERSONAS_PATH`). Every persona belongs to exactly one of
`train` (80%), `dev` (10%), or `eval` (10%) by SHA-256 hash of its UUID, preventing any
persona leakage across splits.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DEFAULT_POOL = Path(__file__).resolve().parent / "personas_pool.jsonl.gz"

_ASCII_MAP = str.maketrans("åäöéèüÅÄÖÉÈÜ", "aaoeeuaaoeeu")


@dataclass(frozen=True)
class Persona:
    uuid: str
    split: str
    first_name: str
    last_name: str
    sex: str
    age: int
    marital_status: str
    household_type: str
    education_level: str
    occupation: str
    occupation_code: str
    industry: str
    employment_status: str
    kommun: str
    lan: str
    conditions: tuple[str, ...] = ()
    job_title: str = ""
    workplace: str = ""
    seniority: str = ""
    work_tools: tuple[str, ...] = ()
    big5: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def email(self, domain: str = "exempel.se") -> str:
        local = f"{self.first_name}.{self.last_name}".translate(_ASCII_MAP).lower().replace(" ", "-")
        return f"{local}@{domain}"


def split_for_uuid(uid: str) -> str:
    bucket = int.from_bytes(hashlib.sha256(uid.encode()).digest()[:4], "big") % 100
    if bucket < 80:
        return "train"
    if bucket < 90:
        return "dev"
    return "eval"


@lru_cache(maxsize=4)
def load_pool(path: str | None = None) -> tuple[Persona, ...]:
    target = Path(path or os.environ.get("SVRL_PERSONAS_PATH") or DEFAULT_POOL)
    opener = gzip.open if target.suffix == ".gz" else open
    items = []
    with opener(target, "rt", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            uid = str(r["uuid"])
            items.append(Persona(
                uuid=uid,
                split=r.get("split") or split_for_uuid(uid),
                first_name=r.get("first_name", ""),
                last_name=r.get("last_name", ""),
                sex=r.get("sex", ""),
                age=int(r.get("age", 40)),
                marital_status=r.get("marital_status", ""),
                household_type=r.get("household_type", ""),
                education_level=r.get("education_level", ""),
                occupation=r.get("occupation", ""),
                occupation_code=str(r.get("occupation_code", "")),
                industry=r.get("industry", ""),
                employment_status=r.get("employment_status", ""),
                kommun=r.get("kommun", ""),
                lan=r.get("lan", ""),
                conditions=tuple(r.get("conditions") or ()),
                job_title=r.get("job_title", ""),
                workplace=r.get("workplace", ""),
                seniority=r.get("seniority", ""),
                work_tools=tuple(r.get("work_tools") or ()),
                big5=dict(r.get("big5") or {}),
            ))
    return tuple(items)


def sample_persona(
    rng,
    *,
    split: str | None = None,
    ssyk_prefix: str | tuple[str, ...] | None = None,
    lan: str | None = None,
    has_condition: bool | str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
    employed_only: bool = False,
    exclude_uuids: set[str] | None = None,
) -> Persona:
    """Sample one SCB-grounded Swedish persona deterministically from `rng`.

    Split isolation is strictly enforced whenever `split` is provided; optional domain
    filters gracefully relax (preserving split isolation) only if no persona matches all
    narrow filters simultaneously.
    """
    pool = load_pool()
    if split is not None:
        if split not in ("train", "dev", "eval"):
            raise ValueError("split must be train, dev, or eval")
        base = [p for p in pool if p.split == split]
    else:
        base = list(pool)

    if exclude_uuids:
        filtered_base = [p for p in base if p.uuid not in exclude_uuids]
        if filtered_base:
            base = filtered_base

    prefixes = (ssyk_prefix,) if isinstance(ssyk_prefix, str) else tuple(ssyk_prefix or ())

    def _matches(p: Persona, use_ssyk: bool = True, use_extra: bool = True) -> bool:
        if use_ssyk and prefixes and not any(p.occupation_code.startswith(pr) for pr in prefixes):
            return False
        if use_extra:
            if lan and p.lan.lower() != lan.lower():
                return False
            if min_age is not None and p.age < min_age:
                return False
            if max_age is not None and p.age > max_age:
                return False
            if employed_only and not p.occupation_code:
                return False
            if has_condition is True and not p.conditions:
                return False
            if has_condition is False and p.conditions:
                return False
            if isinstance(has_condition, str) and has_condition.lower() not in [c.lower() for c in p.conditions]:
                return False
        return True

    candidates = [p for p in base if _matches(p, True, True)]
    if not candidates:
        candidates = [p for p in base if _matches(p, True, False)]
    if not candidates:
        candidates = [p for p in base if _matches(p, False, True)]
    if not candidates:
        candidates = base
    return rng.choice(candidates)


def sample_personas(rng, count: int, **kwargs) -> list[Persona]:
    """Sample `count` distinct personas (with split isolation)."""
    used: set[str] = set(kwargs.pop("exclude_uuids", set()) or set())
    result = []
    for _ in range(count):
        p = sample_persona(rng, exclude_uuids=used, **kwargs)
        used.add(p.uuid)
        result.append(p)
    return result
