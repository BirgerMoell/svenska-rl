"""Kompatibel paketversion och CVE-kontroll i mjukvaruutveckling (SSYK 2512, ISCED-F 0613).

Grounded in `task_catalogue` blueprint `2512-01` (Mjukvaru- och systemutvecklare m.fl.,
1,159 SCB personas) + `naiss-se/swedish-personas-v3`.
Resolves the highest safe Semantic Versioning (SemVer) release satisfying two services'
version range constraints while excluding releases affected by a listed CVE.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SEMVER_RULES = """Regler för versionsval (SemVer):
- En version `X.Y.Z` uppfyller `>=A.B.C` om `(X,Y,Z) >= (A,B,C)`, och `<D.E.F` om `(X,Y,Z) < (D,E,F)`.
- Versioner listade som **sårbara (CVE)** får INTE väljas.
- Välj den **högsta** (nyaste) tillgängliga version som uppfyller BÅDA tjänsternas krav och inte är sårbar.
- Om ingen sådan version finns i listan: svara `SVAR: ingen_kompatibel`.
"""

PKGS = ["pydantic", "fastapi", "urllib3", "cryptography", "sqlalchemy", "httpx"]


def _ver_str(t: tuple[int, int, int]) -> str:
    return f"{t[0]}.{t[1]}.{t[2]}"


class MjukvaraSemverBeroenden(TypedEnvironment):
    id = "mjukvara_semver_beroenden"
    abstention = True

    def generate(self, rng):
        dev = sample_persona(rng, split=self._split, ssyk_prefix=("251", "351"))
        pkg = rng.choice(PKGS)
        major = rng.choice([1, 2, 3])
        # Build 7-9 candidate versions across minor/patch
        pool = sorted({
            (major, m, p)
            for m in range(0, 5)
            for p in (0, 1, 2, 3)
        })
        avail = sorted(rng.sample(pool, k=rng.randint(7, 9)))

        lo_a = rng.choice(avail[:3])
        hi_a = (major, lo_a[1] + rng.choice([2, 3, 4]), 0)
        lo_b = rng.choice(avail[1:4])
        hi_b = (major, lo_b[1] + rng.choice([2, 3]), 0)

        vuln = set(rng.sample(avail, k=rng.randint(1, 3)))
        valid = [v for v in avail if lo_a <= v < hi_a and lo_b <= v < hi_b and v not in vuln]
        best = _ver_str(max(valid)) if valid else "ingen_kompatibel"

        missing = rng.random() < 0.12
        vuln_str = "sårbarhetslista saknas från säkerhetsscannern" if missing else ", ".join(_ver_str(v) for v in sorted(vuln))

        prompt = (
            f"Du arbetar som systemutvecklare ({dev.name}) i {dev.kommun} ({dev.lan}) och ska uppgradera "
            f"beroendet **`{pkg}`** i ett monorepo.\n\n"
            f"- Tillgängliga versioner i registret: {', '.join(_ver_str(v) for v in avail)}\n"
            f"- Krav från `tjanst-api`: `>={_ver_str(lo_a)}, <{_ver_str(hi_a)}`\n"
            f"- Krav från `tjanst-worker`: `>={_ver_str(lo_b)}, <{_ver_str(hi_b)}`\n"
            f"- Kända sårbara versioner (CVE, förbjudna): {vuln_str}\n\n"
            + SEMVER_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "text", "value": best}
        return TypedTask(
            prompt, spec, "text",
            {"ssyk_code": "2512", "isced_f": "0613", "task_catalogue_id": "2512-01",
             "persona_uuids": [dev.uuid], "pkg": pkg, "unanswerable": missing},
        )


def create():
    return MjukvaraSemverBeroenden()
