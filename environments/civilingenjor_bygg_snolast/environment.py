"""Snölast på tak enligt Eurokod SS-EN 1991-1-3 (SSYK 2142, ISCED-F 0714).

Grounded in `task_catalogue` blueprint `2142-01` (Civilingenjörsyrken inom bygg
och anläggning: "Dimensionera bärande konstruktioner för snö- och vindlaster
enligt Eurokod och EKS") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SNOW_RULES = """Beräkningsregler för snölast på tak (Eurokod SS-EN 1991-1-3):
1. Karakteristisk snölast på taket per m²: `snolast_kn_m2 = round(formfaktor_mu × grundvarde_sk × exponeringsfaktor_ce × termisk_faktor_ct, 2)`.
2. Total karakteristisk snölast på hela takytan: `total_last_kn = round(snolast_kn_m2 × takyta_m2, 1)`.
Returnera ett JSON-objekt med nycklarna `"snolast_kn_m2"` (tal) och `"total_last_kn"` (tal).
"""


class CivilingenjorByggSnolast(TypedEnvironment):
    id = "civilingenjor_bygg_snolast"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("214", "311"))
        sk = rng.choice([1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5])
        mu = rng.choice([0.6, 0.8, 1.0])
        ce = rng.choice([0.8, 1.0, 1.2])
        ct = rng.choice([0.9, 1.0])
        area = rng.randint(120, 680)

        s_roof = round(mu * sk * ce * ct, 2)
        total_kn = round(s_roof * area, 1)

        missing = rng.random() < 0.12
        omitted = rng.choice(["sk", "area"]) if missing else None

        prompt = (
            f"Du arbetar som byggkonstruktör ({eng.name}) i {eng.kommun} ({eng.lan}) "
            "och beräknar karakteristisk snölast på ett nytt industritak enligt Eurokod.\n\n"
            f"- Grundvärde för snölast på mark (s_k): {'snözon ej angiven' if omitted == 'sk' else f'{sk} kN/m²'}\n"
            f"- Formfaktor för taklutning (μ_1): {mu}\n"
            f"- Exponeringsfaktor (C_e): {ce}\n"
            f"- Termisk faktor (C_t): {ct}\n"
            f"- Horisontell takyta: {'saknas i ritningen' if omitted == 'area' else f'{area} m²'}\n\n"
            + SNOW_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"snolast_kn_m2": s_roof, "total_last_kn": total_kn}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2142", "isced_f": "0714", "task_catalogue_id": "2142-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return CivilingenjorByggSnolast()
