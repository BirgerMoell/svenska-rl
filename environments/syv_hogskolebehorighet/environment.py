"""Grundläggande högskolebehörighet hos studie- och yrkesvägledare (SSYK 2352, ISCED-F 0111).

Grounded in `task_catalogue` blueprint `2352-04` (Studie- och yrkesvägledare, 53 SCB
personas: "Dokumenterar vägledningsinsatser och registrerar elevkontakter")
+ `naiss-se/swedish-personas-v3`.
Checks all Swedish UHR requirements for *grundläggande behörighet* to university:
total passed gymnasiepoäng >= 2250, Svenska 1–3 >= E, Engelska 5–6 >= E, Matematik 1 >= E,
and Gymnasiearbete == E.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SYV_RULES = """Regler för grundläggande högskolebehörighet (UHR / gymnasieexamen):
Eleven har grundläggande behörighet (`"behorig": "ja"`) OM OCH ENDAST OM samtliga 5 krav uppfylls:
1. `godkanda_poang >= 2250` (minst 2 250 godkända gymnasiepoäng).
2. `svenska_1_3 == "godkand"` (Svenska 1, 2 och 3 minst E).
3. `engelska_5_6 == "godkand"` (Engelska 5 och 6 minst E).
4. `matematik_1 == "godkand"` (Matematik 1 minst E).
5. `gymnasiearbete == "E"` (godkänt gymnasiearbete).
Om något krav brister: `"behorig": "nej"` och `"antal_brister"` = antalet av de 5 kraven som inte uppfylls (`0` om behörig).
Returnera ett JSON-objekt med nycklarna `"behorig"` (`"ja"` eller `"nej"`) och `"antal_brister"` (heltal).
"""


class SyvHogskolebehorighet(TypedEnvironment):
    id = "syv_hogskolebehorighet"
    abstention = True

    def generate(self, rng):
        syv = sample_persona(rng, split=self._split, ssyk_prefix=("235", "233", "234"))
        student = sample_persona(rng, split=self._split, exclude_uuids={syv.uuid})

        pts = rng.choice([2100, 2200, 2250, 2350, 2500])
        sv = rng.choices(["godkand", "ej_godkand"], weights=[8, 2])[0]
        en = rng.choices(["godkand", "ej_godkand"], weights=[8, 2])[0]
        ma = rng.choices(["godkand", "ej_godkand"], weights=[8, 2])[0]
        ga = rng.choices(["E", "F"], weights=[8, 2])[0]

        fails = (
            (1 if pts < 2250 else 0)
            + (1 if sv != "godkand" else 0)
            + (1 if en != "godkand" else 0)
            + (1 if ma != "godkand" else 0)
            + (1 if ga != "E" else 0)
        )
        ok = "ja" if fails == 0 else "nej"

        missing = rng.random() < 0.12
        omitted = rng.choice(["pts", "ga"]) if missing else None

        prompt = (
            f"Du arbetar som studie- och yrkesvägledare ({syv.name}) i {syv.kommun} ({syv.lan}) och kontrollerar "
            f"grundläggande högskolebehörighet för {student.name}.\n\n"
            f"- Godkända gymnasiepoäng: {'betygsutdrag saknas' if omitted == 'pts' else f'{pts} p'}\n"
            f"- Svenska 1–3: `{sv}`\n"
            f"- Engelska 5–6: `{en}`\n"
            f"- Matematik 1: `{ma}`\n"
            f"- Gymnasiearbete: {'ej bedömt ännu' if omitted == 'ga' else f'`{ga}`'}\n\n"
            + SYV_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"behorig": ok, "antal_brister": fails}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2352", "isced_f": "0111", "task_catalogue_id": "2352-04",
             "persona_uuids": [syv.uuid, student.uuid], "unanswerable": missing},
        )


def create():
    return SyvHogskolebehorighet()
