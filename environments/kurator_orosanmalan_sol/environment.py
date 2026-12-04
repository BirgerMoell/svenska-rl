"""Anmälningsskyldighet enligt SoL 14 kap. 1 § hos kurator (SSYK 2662, ISCED-F 0923).

Grounded in `task_catalogue` blueprint `2662-04` (Kuratorer, 106 SCB personas: "Skriver
yttranden och intyg till domstol, socialtjänst eller andra myndigheter") + `naiss-se/swedish-personas-v3`.
Classifies 4 school/healthcare cases for mandatory *orosanmälan* to social services:
`anmalan_skickas` (child < 18 with suspected abuse/neglect/substance risk) vs `internt_stod`
(no child-welfare risk or adult >= 18 without minor children at risk).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SOL_RULES = """Regler för anmälningsskyldighet (Socialtjänstlagen 14 kap. 1 §):
Skicka omedelbar orosanmälan (`"orosanmalan"`) OM OCH ENDAST OM ärendet rör ett **barn under 18 år** (`alder < 18`) ELLER en vuxen som har **minderåriga barn i hushållet** (`barn_i_hushallet == "ja"`), OCH det finns misstanke om våld, försummelse eller missbruk (`riskindikator == "ja"`).
I alla övriga fall (ingen riskindikator, eller vuxen utan minderåriga barn i hushållet): `"internt_stod"`.
Returnera ett JSON-objekt som mappar varje ärende-ID (t.ex. `"ÄR-01"`) till `"orosanmalan"` eller `"internt_stod"`.
"""


class KuratorOrosanmalanSol(TypedEnvironment):
    id = "kurator_orosanmalan_sol"
    abstention = True

    def generate(self, rng):
        counselor = sample_persona(rng, split=self._split, ssyk_prefix=("266", "224"))
        base = rng.randint(10, 70)
        n_cases = 4
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_cases) if missing else None

        rows, expected = [], {}
        for i in range(n_cases):
            cid = f"ÄR-{base + i:02d}"
            age = rng.choice([9, 13, 16, 17, 24, 38, 45])
            kids_home = False if age < 18 else (rng.random() < 0.45)
            risk = rng.random() < 0.55
            report = (age < 18 or kids_home) and risk
            expected[cid] = "orosanmalan" if report else "internt_stod"
            r_str = "ej utrett" if i == omitted else f"`{'ja' if risk else 'nej'}`"
            rows.append(f"| {cid} | {age} år | `{'ja' if kids_home else 'nej'}` | {r_str} |")

        prompt = (
            f"Du arbetar som kurator ({counselor.name}) i {counselor.kommun} ({counselor.lan}) och bedömer "
            "anmälningsskyldighet enligt SoL 14 kap. 1 § för fyra aktuella ärenden.\n\n"
            "| Ärende | Klientens ålder | Minderåriga barn i hushållet | Riskindikator (våld/försummelse/missbruk) |\n"
            "|---|---:|---|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + SOL_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2662", "isced_f": "0923", "task_catalogue_id": "2662-04",
             "persona_uuids": [counselor.uuid], "unanswerable": missing},
        )


def create():
    return KuratorOrosanmalanSol()
