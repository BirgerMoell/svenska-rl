"""Restaurangkassa med svensk mat- och alkoholmoms (SSYK 9412/5131, ISCED-F 1013).

Grounded in `task_catalogue` blueprint `9412-03` (Restaurang- och köksbiträden: "Hanterar
betalningar och utför försäljning av mat och dryck i kassan") + `naiss-se/swedish-personas-v3`.
Computes total bill (inkl. moms), exact 12% food/non-alc VAT and 25% alcohol VAT components
extracted from gross prices (`moms = brutto * rate / (100 + rate)` rounded half-up per category),
and per-guest split if requested.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

REST_RULES = """Regler för kassakvitto (svensk restaurangmoms):
1. Alla priser på menyn är angivna **inklusive moms**.
2. Kategori `mat_alkoholfritt` har **12 % moms** (`moms_12 = brutto_12 × 12 / 112`, avrundat till hela ören, 0,5 öre uppåt).
3. Kategori `alkohol` har **25 % moms** (`moms_25 = brutto_25 × 25 / 125`, avrundat till hela ören, 0,5 öre uppåt).
4. `total_att_betala` = summan av alla beställda rader.
Returnera ett JSON-objekt med nycklarna `"total_att_betala"`, `"moms_12"` och `"moms_25"` (belopp i kronor).
"""

MENU = [
    ("Köttbullar med potatismos", "mat_alkoholfritt", 18900),
    ("Räkmacka på rågbröd", "mat_alkoholfritt", 21500),
    ("Vegetarisk risotto", "mat_alkoholfritt", 17500),
    ("Kolsyrat vatten / läsk", "mat_alkoholfritt", 3900),
    ("Husets öl 40 cl", "alkohol", 7900),
    ("Glas husets vin", "alkohol", 11500),
]


class RestaurangKassaMoms(TypedEnvironment):
    id = "restaurang_kassa_moms"
    abstention = True

    def generate(self, rng):
        staff = sample_persona(rng, split=self._split, ssyk_prefix=("941", "513", "512"))
        chosen = rng.sample(MENU, k=rng.randint(3, 5))

        brutto_12 = 0
        brutto_25 = 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        for i, (name, cat, price) in enumerate(chosen):
            qty = rng.randint(1, 5)
            if cat == "mat_alkoholfritt":
                brutto_12 += price * qty
            else:
                brutto_25 += price * qty
            p_str = "pris ej inlagt i kassa" if i == omitted else fmt.money(price)
            rows.append(f"| {name} | `{cat}` | {qty} | {p_str} |")

        moms_12 = round_half_up(brutto_12 * 12, 112)
        moms_25 = round_half_up(brutto_25 * 25, 125)
        total = brutto_12 + brutto_25

        prompt = (
            f"Du arbetar i kassan på en restaurang ({staff.name}) i {staff.kommun} ({staff.lan}) "
            "och tar fram ett specificerat kvitto för ett sällskap.\n\n"
            "| Artikel | Kategori | Antal | Pris inkl. moms |\n|---|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + REST_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_att_betala": {"money": total}, "moms_12": {"money": moms_12}, "moms_25": {"money": moms_25}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "9412", "isced_f": "1013", "task_catalogue_id": "9412-03",
             "persona_uuids": [staff.uuid], "unanswerable": missing},
        )


def create():
    return RestaurangKassaMoms()
