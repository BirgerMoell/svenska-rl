"""Skiftrapport: godkända enheter, kassationsandel och skiftmål (SSYK 8213, ISCED-F 0729).

Grounded in `task_catalogue` blueprint `8213-07` (Montörer, metall-, gummi- och
plastprodukter, 157 SCB personas: "Dokumenterar utfört arbete och registrerar tidsåtgång
i företagets produktionssystem") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

SHIFT_RULES = """Regler för monteringslinjens skiftrapport:
1. `godkanda_totalt` = summan av producerade godkända enheter över alla stationer/timmar.
2. `kasserade_totalt` = summan av kasserade enheter.
3. `kassation_procent` = `(kasserade_totalt / (godkanda_totalt + kasserade_totalt)) × 100`, avrundat till 1 decimal med punkt (0,05 uppåt).
4. `mal_uppfyllt`: `"ja"` om `godkanda_totalt >= skiftmal` OCH avrundad `kassation_procent <= 3.0`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"godkanda_totalt"` (heltal), `"kassation_procent"` (sträng med 1 decimal) och `"mal_uppfyllt"` (`"ja"` eller `"nej"`).
"""


class MontorTaktOee(TypedEnvironment):
    id = "montor_takt_oee"
    abstention = True

    def generate(self, rng):
        op = sample_persona(rng, split=self._split, ssyk_prefix=("821", "722"))
        target = rng.choice([240, 280, 320, 360])
        blocks = ["07:00–09:00", "09:00–11:00", "11:30–13:30", "13:30–15:30"]

        tot_ok, tot_scrap = 0, 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(blocks)) if missing else None

        for i, b in enumerate(blocks):
            ok = rng.randint(55, 98)
            scrap = rng.randint(0, 6)
            tot_ok += ok
            tot_scrap += scrap
            s_str = "ej avräknat" if i == omitted else f"{scrap} st"
            rows.append(f"| {b} | {ok} st | {s_str} |")

        scrap_x10 = round_half_up(tot_scrap * 1000, tot_ok + tot_scrap)
        met = "ja" if (tot_ok >= target and scrap_x10 <= 30) else "nej"

        prompt = (
            f"Du arbetar som montör ({op.name}) på en monteringslinje i {op.kommun} ({op.lan}) "
            f"och fyller i skiftrapporten (skiftmål: **{target} godkända enheter**, max 3,0 % kassation).\n\n"
            "| Tidsblock | Godkända | Kasserade |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + SHIFT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"godkanda_totalt": tot_ok, "kassation_procent": f"{scrap_x10 / 10:.1f}", "mal_uppfyllt": met}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "8213", "isced_f": "0729", "task_catalogue_id": "8213-07",
             "persona_uuids": [op.uuid], "unanswerable": missing},
        )


def create():
    return MontorTaktOee()
