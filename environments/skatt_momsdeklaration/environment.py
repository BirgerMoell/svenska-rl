"""Momsdeklaration till Skatteverket (SSYK 2411, ISCED-F 0411).

Grounded in `naiss-se/swedish-personas-v3`.
Computes Swedish VAT return figures: `utgaende_moms` (25%, 12%, 6% on taxable sales,
excluding 0% VAT-exempt sales), `ingaende_moms` (deductible input VAT on purchases,
excluding non-deductible representation/personal expenses), and net `att_betala`
(can be negative if refund). ~12% omit a sales/purchase figure -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

MOMS_RULES = """Regler för momsdeklaration (Skatteverket):
- Utgående moms beräknas per försäljningsrad på beloppet exklusive moms med respektive momssats (25 %, 12 %, 6 %; momsfri försäljning = 0 %). Avrunda varje rad till hela ören (0,5 öre uppåt).
- Ingående moms är summan av avdragsgill moms på inköp. Inköp märkta `ej avdragsgill` (t.ex. privat kostnad eller ej avdragsgill representation) får INTE räknas med i ingående moms.
- Moms att betala eller få tillbaka = `utgaende_moms` - `ingaende_moms` (negativt belopp betyder moms att få tillbaka).
- Returnera ett JSON-objekt med nycklarna `"utgaende_moms"`, `"ingaende_moms"` och `"att_betala"` (belopp i kronor).
"""


class SkattMomsdeklaration(TypedEnvironment):
    id = "skatt_momsdeklaration"
    abstention = True

    def generate(self, rng):
        accountant = sample_persona(rng, split=self._split, ssyk_prefix=("241", "331", "431"))
        sales_items = [
            ("Konsulttjänster", 25, rng.randint(40, 220) * 10000),
            ("Livsmedelsleverans", 12, rng.randint(15, 90) * 10000),
            ("Fackböcker och tidskrifter", 6, rng.randint(8, 55) * 10000),
            ("Momsfri utbildningstjänst", 0, rng.randint(10, 60) * 10000),
        ]
        chosen_sales = rng.sample(sales_items, k=rng.randint(3, 4))

        purchase_items = [
            ("IT-utrustning och licenser", True, rng.randint(5, 45) * 10000),
            ("Kontorshyra (frivillig skattskyldighet)", True, rng.randint(8, 35) * 10000),
            ("Inköp handelsvaror", True, rng.randint(12, 80) * 10000),
            ("Ej avdragsgill extern representation", False, rng.randint(2, 12) * 10000),
            ("Privat utlägg (ej verksamhet)", False, rng.randint(1, 8) * 10000),
        ]
        chosen_purchases = rng.sample(purchase_items, k=rng.randint(3, 4))

        utgaende = sum(round_half_up(amt * rate, 100) for _, rate, amt in chosen_sales)
        ingaende = sum(vat for _, ded, vat in chosen_purchases if ded)
        net = utgaende - ingaende

        missing = rng.random() < 0.12
        omitted_sale = rng.randrange(len(chosen_sales)) if missing else None

        s_rows = [
            f"| {desc} | {'underlag saknas' if i == omitted_sale else fmt.money(amt)} | {rate} % |"
            for i, (desc, rate, amt) in enumerate(chosen_sales)
        ]
        p_rows = [
            f"| {desc} | {fmt.money(vat)} | {'avdragsgill' if ded else 'ej avdragsgill'} |"
            for desc, ded, vat in chosen_purchases
        ]

        prompt = (
            f"Du arbetar som redovisningsekonom ({accountant.name}) i {accountant.kommun} ({accountant.lan}) "
            f"och sammanställer kvartalets momsdeklaration för {accountant.workplace or 'ett svenskt aktiebolag'}.\n\n"
            "**Försäljning (belopp exkl. moms):**\n"
            "| Post | Belopp exkl. moms | Momssats |\n|---|---:|---:|\n"
            + "\n".join(s_rows)
            + "\n\n**Moms på inköp (angiven moms på leverantörsfakturor):**\n"
            "| Post | Momsbelopp | Avdragsrätt |\n|---|---:|---|\n"
            + "\n".join(p_rows)
            + "\n\n"
            + MOMS_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "utgaende_moms": {"money": utgaende},
                    "ingaende_moms": {"money": ingaende},
                    "att_betala": {"money": net},
                },
            }
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2411",
                "isced_f": "0411",
                "persona_uuids": [accountant.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return SkattMomsdeklaration()
