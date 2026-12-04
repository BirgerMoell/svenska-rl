"""Kassalikviditet och bankkovenant för ekonomichef (SSYK 1212, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `1212-01` (Ekonomi- och finanschefer:
"Analysera bolagets likviditet, beräkna kassalikviditet och följa upp
bankkovenanter i månadsbokslutet") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

LIQ_RULES = """Finansiella beräkningsregler (månadsbokslut):
1. `kassalikviditet_pct = round(100 × (kassa_och_bank_tkr + kundfordringar_tkr) / kortfristiga_skulder_tkr, 1)` (varulager ingår INTE i kassalikviditet).
2. `balanslikviditet_pct = round(100 × (kassa_och_bank_tkr + kundfordringar_tkr + varulager_tkr) / kortfristiga_skulder_tkr, 1)`.
3. `kovenant_uppfylld` (bool): `true` om `kassalikviditet_pct >= kovenant_grans_pct`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"kassalikviditet_pct"` (tal), `"balanslikviditet_pct"` (tal) och `"kovenant_uppfylld"` (bool).
"""


class EkonomichefLikviditetKassalikviditet(TypedEnvironment):
    id = "ekonomichef_likviditet_kassalikviditet"
    abstention = True

    def generate(self, rng):
        cfo = sample_persona(rng, split=self._split, ssyk_prefix=("121", "241"))
        cash = rng.randint(800, 4500)
        ar = rng.randint(1200, 6200)
        inv = rng.randint(900, 4800)
        cl = rng.randint(2500, 9500)
        covenant = rng.choice([90.0, 100.0, 110.0])

        quick = round(100.0 * (cash + ar) / cl, 1)
        curr = round(100.0 * (cash + ar + inv) / cl, 1)
        ok = quick >= covenant

        missing = rng.random() < 0.12
        omitted = rng.choice(["cl", "ar"]) if missing else None

        prompt = (
            f"Du arbetar som ekonomichef ({cfo.name}) i {cfo.kommun} ({cfo.lan}) "
            "och kontrollerar bolagets likviditet mot bankens lånekovenant vid månadsbokslutet.\n\n"
            f"- Kassa och bank: {cash} tkr\n"
            f"- Kundfordringar: {'reskontra ej avstämd' if omitted == 'ar' else f'{ar} tkr'}\n"
            f"- Varulager: {inv} tkr\n"
            f"- Kortfristiga skulder: {'saknas i balansrapporten' if omitted == 'cl' else f'{cl} tkr'}\n"
            f"- Bankens kovenantkrav på kassalikviditet: minst {covenant} %\n\n"
            + LIQ_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "kassalikviditet_pct": quick,
                    "balanslikviditet_pct": curr,
                    "kovenant_uppfylld": ok,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1212", "isced_f": "0413", "task_catalogue_id": "1212-01",
             "persona_uuids": [cfo.uuid], "unanswerable": missing},
        )


def create():
    return EkonomichefLikviditetKassalikviditet()
