"""Statligt LOK-stöd i svensk idrottsförening (SSYK 3422, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `3422-08` (Idrottstränare och instruktörer m.fl.,
148 SCB personas: "Administrera medlemsregister, närvarolistor och bokningar")
+ `naiss-se/swedish-personas-v3`.
Applies Riksidrottsförbundet LOK-stöd rules: eligible sessions require duration >= 60 min,
>= 3 participants aged 7–25, and >= 1 leader; calculates eligible sessions and total LOK grant.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

LOK_RULES = """Regler för LOK-stöd (Riksidrottsförbundet):
1. En sammankomst är **LOK-berättigad** OM OCH ENDAST OM: längd `>= 60 min`, antal deltagare i åldern 7–25 år `>= 3`, OCH ledare närvarande (`ledare == "ja"`).
2. För varje LOK-berättigad sammankomst erhåller föreningen:
   - **Ledarstöd**: `24,00 kr` per sammankomst, PLUS
   - **Deltagarstöd**: `8,00 kr` per deltagare (7–25 år, högst 30 deltagare per sammankomst).
3. Beräkna `godkanda_sammankomster` (heltal) och `totalt_lok_stod` (kronor).
Returnera ett JSON-objekt med nycklarna `"godkanda_sammankomster"` (heltal) och `"totalt_lok_stod"` (kronor).
"""


class IdrottstranareLokStod(TypedEnvironment):
    id = "idrottstranare_lok_stod"
    abstention = True

    def generate(self, rng):
        coach = sample_persona(rng, split=self._split, ssyk_prefix=("342", "234"))
        n_sess = rng.randint(5, 6)
        ok_cnt = 0
        tot_ore = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_sess) if missing else None

        for i in range(1, n_sess + 1):
            dur = rng.choice([45, 60, 75, 90])
            part = rng.choice([2, 6, 12, 18, 24, 34])
            leader = rng.random() < 0.85
            if dur >= 60 and part >= 3 and leader:
                ok_cnt += 1
                tot_ore += 2400 + min(30, part) * 800
            p_str = "närvarolista saknas" if (i - 1) == omitted else f"{part} st"
            rows.append(f"| Träning {i} | {dur} min | {p_str} | `{'ja' if leader else 'nej'}` |")

        sport = rng.choice(["fotboll", "innebandy", "friidrott", "handboll", "simning"])
        prompt = (
            f"Du är ungdomstränare i {sport} ({coach.name}) i {coach.kommun} ({coach.lan}) och sammanställer "
            "närvarokorten inför LOK-stödsansökan.\n\n"
            "| Pass | Längd | Deltagare (7–25 år) | Ledare närvarande |\n|---|---:|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + LOK_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"godkanda_sammankomster": ok_cnt, "totalt_lok_stod": {"money": tot_ore}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3422", "isced_f": "0415", "task_catalogue_id": "3422-08",
             "persona_uuids": [coach.uuid], "unanswerable": missing},
        )


def create():
    return IdrottstranareLokStod()
