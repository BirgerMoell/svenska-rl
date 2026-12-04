"""Tidsredovisning med OB-tillägg och förbrukningsmaterial i lokalvård (SSYK 9111, ISCED-F 1011).

Grounded in `task_catalogue` blueprint `9111-08` (Städare: "Rapporterar utfört arbete,
tidsredovisning och behov av material i digitala system") + `naiss-se/swedish-personas-v3`.
Computes gross shift pay (base hourly wage + evening OB + weekend OB in öre) and exact
reorder packs of consumables needed across premises.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

STAD_RULES = """Regler för tidsredovisning och materialbeställning (kollektivavtal Serviceentreprenad):
1. Bruttolön för veckan (`bruttolon`) = `(totala_timmar × grundtimlon) + (ob_kvall_timmar × ob_kvall_tillagg) + (ob_helg_timmar × ob_helg_tillagg)`.
2. För varje objekt som städats har ett antal pappersrullar förbrukats. Antal hela förpackningar som måste beställas (`bestall_forpackningar`) = `ceil(max(0, total_forbrukning - nuvarande_lager) / rullar_per_forpackning)`.
Returnera ett JSON-objekt med nycklarna `"bruttolon"` (belopp i kronor) och `"bestall_forpackningar"` (heltal).
"""


class StadTidMaterialRapport(TypedEnvironment):
    id = "stad_tid_material_rapport"
    abstention = True

    def generate(self, rng):
        cleaner = sample_persona(rng, split=self._split, ssyk_prefix=("911", "515"))
        base_wage = rng.choice([15200, 15850, 16400, 17100])  # öre/tim
        ob_eve = rng.choice([2850, 3100, 3450])
        ob_wknd = rng.choice([5400, 5900, 6250])

        shifts = [
            ("Måndag (kontor)", rng.randint(5, 8), rng.randint(0, 2), 0, rng.randint(4, 14)),
            ("Onsdag (skola)", rng.randint(5, 8), rng.randint(1, 3), 0, rng.randint(6, 18)),
            ("Fredag (vårdcentral)", rng.randint(4, 8), rng.randint(0, 2), 0, rng.randint(5, 16)),
            ("Lördag (butik)", rng.randint(4, 7), 0, rng.randint(4, 7), rng.randint(8, 20)),
        ]
        # Ensure weekend OB hours <= shift hours
        shifts = [(n, h, min(h, oe), min(h, ow), r) for n, h, oe, ow, r in shifts]

        tot_h = sum(s[1] for s in shifts)
        tot_oe = sum(s[2] for s in shifts)
        tot_ow = sum(s[3] for s in shifts)
        gross_pay = tot_h * base_wage + tot_oe * ob_eve + tot_ow * ob_wknd

        tot_rolls = sum(s[4] for s in shifts)
        stock = rng.randint(0, tot_rolls // 2 + 6)
        pack_size = rng.choice([6, 8, 12])
        packs = math.ceil(max(0, tot_rolls - stock) / pack_size)

        missing = rng.random() < 0.12
        omitted = rng.choice(["wage", "stock"]) if missing else None

        rows = [f"| {n} | {h} h | {oe} h | {ow} h | {r} st |" for n, h, oe, ow, r in shifts]
        prompt = (
            f"Du arbetar som lokalvårdare ({cleaner.name}) i {cleaner.kommun} ({cleaner.lan}) och skickar in "
            "veckans tid- och materialrapport.\n\n"
            f"- Grundtimlön: {'saknas i lönesystemet' if omitted == 'wage' else fmt.money(base_wage) + '/tim'}\n"
            f"- OB-tillägg kväll: {fmt.money(ob_eve)}/tim\n"
            f"- OB-tillägg helg: {fmt.money(ob_wknd)}/tim\n"
            f"- Nuvarande lager pappersrullar i städförrådet: {'ej inventerat' if omitted == 'stock' else f'{stock} st'}\n"
            f"- Förpackningsstorlek vid beställning: {pack_size} rullar per förpackning\n\n"
            "| Pass | Totala timmar | Varav OB kväll | Varav OB helg | Förbrukade rullar |\n"
            "|---|---:|---:|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + STAD_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"bruttolon": {"money": gross_pay}, "bestall_forpackningar": packs}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "9111",
                "isced_f": "1011",
                "task_catalogue_id": "9111-08",
                "persona_uuids": [cleaner.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return StadTidMaterialRapport()
