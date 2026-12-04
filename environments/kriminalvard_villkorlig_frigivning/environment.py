"""Strafftidsberäkning och villkorlig frigivning (SSYK 5412, ISCED-F 1032).

Grounded in `task_catalogue` blueprint `5412-03` (Kriminalvårdare, 144 SCB personas)
+ `naiss-se/swedish-personas-v3`.
Computes Swedish *villkorlig frigivning* (2/3 of sentence in days, minus *häktningstid*
credit, plus any postponed release days for misconduct -> exact release date `ÅÅÅÅ-MM-DD`
and remaining days to serve).
"""
from __future__ import annotations

import datetime as dt

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

KV_RULES = """Regler för strafftidsberäkning (Kriminalvården – villkorlig frigivning):
1. Grundläggande tid till villkorlig frigivning = exakt **2/3 av utdömd strafftid i dagar** (`utdomda_dagar × 2 / 3`, alltid heltal i dessa ärenden).
2. Dra av tillgodoräknad **häktningstid** (dagar) och lägg till eventuella **uppskjutna dagar** (beslut om uppskjuten villkorlig frigivning p.g.a. misskötsamhet):
   `kvar_att_avtjana = max(0, (utdomda_dagar × 2 / 3) - haktning_dagar + uppskjutna_dagar)`.
3. Datum för villkorlig frigivning (`frigivningsdatum`) = `verkstallighetsstart + kvar_att_avtjana` kalenderdagar.
Returnera ett JSON-objekt med nycklarna `"kvar_att_avtjana"` (heltal dagar) och `"frigivningsdatum"` (`ÅÅÅÅ-MM-DD`).
"""


class KriminalvardVillkorligFrigivning(TypedEnvironment):
    id = "kriminalvard_villkorlig_frigivning"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("541", "335"))
        start = dt.date(2026, 1, 1) + dt.timedelta(days=rng.randint(0, 300))
        # Multiples of 30 (and divisible by 3) so 2/3 is exact integer days
        sentence_days = rng.choice([90, 120, 180, 240, 270, 360, 450, 540, 720])
        two_thirds = (sentence_days * 2) // 3
        remand = rng.choice([0, 14, 21, 30, 45, 60, 75])
        postponed = rng.choice([0, 0, 0, 7, 14, 21, 30])

        to_serve = max(0, two_thirds - remand + postponed)
        release = (start + dt.timedelta(days=to_serve)).isoformat()

        missing = rng.random() < 0.12
        omitted = rng.choice(["remand", "start"]) if missing else None

        prompt = (
            f"Du arbetar inom Kriminalvården ({officer.name}) i {officer.kommun} ({officer.lan}) och gör en "
            "strafftidsberäkning för ett verkställighetsärende.\n\n"
            f"- Verkställighetsstart: {'datum saknas i domsbevis' if omitted == 'start' else start.isoformat()}\n"
            f"- Utdömd fängelsetid: {sentence_days} dagar\n"
            f"- Tillgodoräknad häktningstid: {'uppgift saknas från tingsrätten' if omitted == 'remand' else f'{remand} dagar'}\n"
            f"- Beslut om uppskjuten villkorlig frigivning: {postponed} dagar\n\n"
            + KV_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"kvar_att_avtjana": to_serve, "frigivningsdatum": release}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5412", "isced_f": "1032", "task_catalogue_id": "5412-03",
             "persona_uuids": [officer.uuid], "unanswerable": missing},
        )


def create():
    return KriminalvardVillkorligFrigivning()
