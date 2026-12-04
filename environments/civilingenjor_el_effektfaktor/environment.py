"""Effektfaktor och faskompensering i trefasnät (SSYK 2143, ISCED-F 0714).

Grounded in `task_catalogue` blueprint `2143-01` (Civilingenjörsyrken inom
elektroteknik: "Dimensionera elanläggningar, analysera skenbar effekt och
effektfaktor samt bedöma behov av reaktiv faskompensering") +
`naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

PF_RULES = """Beräkningsregler för elkraftsanläggning:
1. Skenbar effekt i kVA: `skenbar_effekt_kva = round(sqrt(aktiv_effekt_kw² + reaktiv_effekt_kvar²), 2)`.
2. Effektfaktor: `effektfaktor = round(aktiv_effekt_kw / skenbar_effekt_kva, 3)`.
3. `kompensering_kravs` (bool): `true` om `effektfaktor < 0.90`, annars `false` (nätägarens krav på cos φ >= 0.90).
Returnera ett JSON-objekt med nycklarna `"skenbar_effekt_kva"` (tal), `"effektfaktor"` (tal) och `"kompensering_kravs"` (bool).
"""


class CivilingenjorElEffektfaktor(TypedEnvironment):
    id = "civilingenjor_el_effektfaktor"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("214", "311"))
        p_kw = rng.choice([60, 80, 120, 150, 180, 240, 300, 400])
        q_kvar = rng.choice([25, 45, 60, 80, 100, 140, 180, 220])
        s_kva = round(math.hypot(p_kw, q_kvar), 2)
        pf = round(p_kw / s_kva, 3)
        need_comp = pf < 0.90

        missing = rng.random() < 0.12
        omitted = rng.choice(["p", "q"]) if missing else None

        prompt = (
            f"Du arbetar som civilingenjör inom elektroteknik ({eng.name}) i {eng.kommun} ({eng.lan}) "
            "och analyserar lastprofilen för en ny industrimatning.\n\n"
            f"- Aktiv effekt (P): {'mätvärde saknas' if omitted == 'p' else f'{p_kw} kW'}\n"
            f"- Reaktiv effekt (Q): {'mätvärde saknas' if omitted == 'q' else f'{q_kvar} kVAr'}\n\n"
            + PF_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"skenbar_effekt_kva": s_kva, "effektfaktor": pf, "kompensering_kravs": need_comp}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2143", "isced_f": "0714", "task_catalogue_id": "2143-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return CivilingenjorElEffektfaktor()
