"""Faktura med svenskt ROT-avdrag för snickare/byggföretag (SSYK 7111, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7111-10` (Träarbetare, snickare m.fl.:
"Dokumentera utfört arbete och rapportera tid samt materialåtgång") + `naiss-se/swedish-personas-v3`.
Computes Swedish ROT-avdrag (30% of labor cost incl. 25% VAT, never on material/travel,
capped at the customer's remaining annual ROT allowance) and net amount for the customer to pay.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

ROT_RULES = """Regler för faktura med ROT-avdrag (Skatteverket):
1. Samtliga priser i underlaget är angivna **exklusive moms**; 25 % moms läggs på alla poster (arbete, material och resa/servicebil).
2. **ROT-avdraget** är **30 % av arbetskostnaden inklusive moms** (avrundat till hela ören, 0,5 öre uppåt). Material och resa/servicebil ger INTE rätt till ROT-avdrag.
3. ROT-avdraget kan dock aldrig överstiga kundens **kvarvarande ROT-utrymme** för året.
4. Belopp för kunden att betala (`att_betala`) = totalbelopp inklusive moms (arbete + material + resa) minus beviljat ROT-avdrag.
Returnera ett JSON-objekt med nycklarna `"rot_avdrag"` och `"att_betala"` (belopp i kronor).
"""


class SnickareRotAvdrag(TypedEnvironment):
    id = "snickare_rot_avdrag"
    abstention = True

    def generate(self, rng):
        carpenter = sample_persona(rng, split=self._split, ssyk_prefix=("711", "712", "741"))
        customer = sample_persona(rng, split=self._split, min_age=28, exclude_uuids={carpenter.uuid})

        hours = rng.randint(12, 65)
        hourly_ex = rng.choice([52000, 56000, 62000, 68000])  # öre excl VAT
        material_ex = rng.randint(40, 280) * 10000
        travel_ex = rng.choice([120000, 180000, 240000, 320000])

        labor_ex = hours * hourly_ex
        labor_inc = labor_ex + round_half_up(labor_ex * 25, 100)
        mat_inc = material_ex + round_half_up(material_ex * 25, 100)
        travel_inc = travel_ex + round_half_up(travel_ex * 25, 100)

        raw_rot = round_half_up(labor_inc * 30, 100)
        # Sometimes customer has limited remaining ROT cap
        if rng.random() < 0.35:
            rot_cap = max(100000, raw_rot - rng.randint(1500, 8000) * 100)
        else:
            rot_cap = 5000000  # 50 000 kr
        rot = min(raw_rot, rot_cap)
        to_pay = labor_inc + mat_inc + travel_inc - rot

        missing = rng.random() < 0.12
        omitted = rng.choice(["hours", "rot_cap"]) if missing else None

        job = rng.choice(["köksrenovering", "altanbygge i anslutning till bostadshus", "fönsterbyte", "tilläggsisolering"])
        prompt = (
            f"Du arbetar som {carpenter.job_title or 'snickare'} ({carpenter.name}) i {carpenter.kommun} ({carpenter.lan}) "
            f"och sammanställer kundfakturan för **{job}** åt husägaren {customer.name}.\n\n"
            "Fakturaunderlag (belopp exkl. 25 % moms):\n"
            f"- Arbetstid: {'tidrapport saknas' if omitted == 'hours' else f'{hours} timmar'} à {fmt.money(hourly_ex)}/tim\n"
            f"- Byggmaterial: {fmt.money(material_ex)}\n"
            f"- Resa och servicebil: {fmt.money(travel_ex)}\n"
            f"- Kundens kvarvarande ROT-utrymme i år: {'ej kontrollerat hos Skatteverket' if omitted == 'rot_cap' else fmt.money(rot_cap)}\n\n"
            + ROT_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"rot_avdrag": {"money": rot}, "att_betala": {"money": to_pay}}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "7111",
                "isced_f": "0732",
                "task_catalogue_id": "7111-10",
                "persona_uuids": [carpenter.uuid, customer.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return SnickareRotAvdrag()
