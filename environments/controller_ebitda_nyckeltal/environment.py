"""Månadsbokslut: EBITDA, EBIT och rörelsemarginal (SSYK 2412, ISCED-F 0411).

Grounded in `task_catalogue` blueprint `2412-01` (Controller, 224 SCB personas: "Upprätta
och konsolidera månads- och delårsbokslut") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

CTRL_RULES = """Regler för resultaträkning (svenskt månadsbokslut):
1. `ebitda` = `nettoomsattning - varukostnad - ovriga_externa_kostnader - personalkostnader`.
2. `ebit` (rörelseresultat) = `ebitda - avskrivningar`.
3. `rorelsemarginal_procent` = `(ebit / nettoomsattning) × 100`, avrundat till 1 decimal med punkt (t.ex. `"12.4"`, 0,05 uppåt).
Returnera ett JSON-objekt med nycklarna `"ebitda"`, `"ebit"` (kronor) och `"rorelsemarginal_procent"` (sträng med 1 decimal).
"""


class ControllerEbitdaNyckeltal(TypedEnvironment):
    id = "controller_ebitda_nyckeltal"
    abstention = True

    def generate(self, rng):
        ctrl = sample_persona(rng, split=self._split, ssyk_prefix=("241", "331"))
        rev = rng.randint(150, 900) * 1000000  # 1.5M - 9M kr in öre
        cogs = rev * rng.randint(25, 45) // 100
        opex = rev * rng.randint(12, 22) // 100
        staff = rev * rng.randint(18, 30) // 100
        depr = rng.randint(4, 35) * 1000000

        ebitda = rev - cogs - opex - staff
        ebit = ebitda - depr
        margin_x10 = round_half_up(ebit * 1000, rev)

        missing = rng.random() < 0.12
        omitted = rng.choice(["staff", "depr"]) if missing else None

        prompt = (
            f"Du arbetar som controller ({ctrl.name}) i {ctrl.kommun} ({ctrl.lan}) och sammanställer "
            "månadens resultaträkning.\n\n"
            f"- Nettoomsättning: {fmt.money(rev)}\n"
            f"- Handelsvaror / direkt varukostnad: {fmt.money(cogs)}\n"
            f"- Övriga externa kostnader: {fmt.money(opex)}\n"
            f"- Personalkostnader: {'lönekörning ej bokförd' if omitted == 'staff' else fmt.money(staff)}\n"
            f"- Avskrivningar: {'anläggningsregister ej avstämt' if omitted == 'depr' else fmt.money(depr)}\n\n"
            + CTRL_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"ebitda": {"money": ebitda}, "ebit": {"money": ebit}, "rorelsemarginal_procent": f"{margin_x10 / 10:.1f}"}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2412", "isced_f": "0411", "task_catalogue_id": "2412-01",
             "persona_uuids": [ctrl.uuid], "unanswerable": missing},
        )


def create():
    return ControllerEbitdaNyckeltal()
