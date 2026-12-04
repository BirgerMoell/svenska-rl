"""Kampanjprissättning och rabattregler i svensk fackhandel/e-handel (SSYK 5223, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `5223-10` (Butikssäljare, fackhandel) and
`naiss-se/swedish-personas-v3`.
Computes final checkout total in SEK (inkl. moms) with 3-for-2 promo on eligible items,
non-stacking vs stacking member discounts, shipping threshold, and exact öre rounding.
~12% omit a product price -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

CATALOGUE = [
    ("Skaljacka", "kläder", 149900),
    ("Vandringskängor", "skor", 129900),
    ("Termos 1 L", "friluft", 34900),
    ("Pannlampa LED", "friluft", 49900),
    ("Ullstrumpor", "kläder", 19900),
    ("Ryggsäck 28 L", "friluft", 89900),
    ("Regnbyxor", "kläder", 79900),
    ("Vattenflaska", "friluft", 17900),
    ("Mössa merinoull", "kläder", 29900),
]

PROMO_RULES = """Regler för kassa och kampanjer:
1. Alla priser är inklusive 25 % moms.
2. Kampanj "3 för 2" på kategori `friluft`: för varje hel grupp om 3 varor i kategorin `friluft` (räknat över alla rader i kategorin) dras priset för den/de billigaste varan/varorna i kategorin av (1 gratis vid 3–5 st, 2 gratis vid 6–8 st osv.).
3. Medlemsrabatt (10 %) gäller ENDAST på ordinarie varor som inte ingår i `friluft`-kampanjen (dvs. på rader i andra kategorier än `friluft`), avrundat per rad till hela ören (exakt 0,5 öre uppåt).
4. Fri frakt om totalbeloppet efter rabatter är minst 1 000,00 kr; annars tillkommer frakt 69,00 kr.
"""


class ButikKampanjPrissattning(TypedEnvironment):
    id = "butik_kampanj_prissattning"
    abstention = True

    def generate(self, rng):
        seller = sample_persona(rng, split=self._split, ssyk_prefix=("522", "332"))
        customer = sample_persona(rng, split=self._split, exclude_uuids={seller.uuid})

        is_member = rng.random() < 0.65
        items = rng.sample(CATALOGUE, k=rng.randint(3, 5))
        cart = []
        for name, cat, base_price in items:
            # Slight deterministic price variation
            price = base_price + rng.choice([-2000, 0, 0, 2000, 5000])
            qty = rng.randint(1, 3)
            cart.append({"name": name, "cat": cat, "price": price, "qty": qty})

        # Compute 3-for-2 on friluft
        friluft_units = sorted(
            price for it in cart if it["cat"] == "friluft" for price in [it["price"]] * it["qty"]
        )
        free_count = len(friluft_units) // 3
        promo_discount = sum(friluft_units[:free_count])

        subtotal = 0
        for it in cart:
            line_gross = it["price"] * it["qty"]
            if it["cat"] != "friluft" and is_member:
                disc = round_half_up(line_gross * 10, 100)
                subtotal += line_gross - disc
            else:
                subtotal += line_gross
        after_discounts = subtotal - promo_discount
        shipping = 0 if after_discounts >= 100000 else 6900
        total = after_discounts + shipping

        missing = rng.random() < 0.12
        hidden_idx = rng.randrange(len(cart)) if missing else None

        rows = []
        for i, it in enumerate(cart):
            p_str = "pris saknas i kassasystemet" if i == hidden_idx else fmt.money(it["price"])
            rows.append(f"| {it['name']} | {it['cat']} | {it['qty']} | {p_str} |")

        prompt = (
            f"Du arbetar som {seller.job_title or 'butikssäljare'} i {seller.kommun} ({seller.lan}).\n"
            f"Kund: {customer.name} ({'klubbmedlem' if is_member else 'ej medlem'}).\n\n"
            "| Vara | Kategori | Antal | Styckpris inkl. moms |\n"
            "|---|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + PROMO_RULES
            + "\nVad blir det slutliga beloppet att betala (inklusive eventuell frakt)?"
        )

        spec = {"type": "abstain"} if missing else {"type": "money", "value": total}
        return TypedTask(
            prompt,
            spec,
            "money",
            {
                "ssyk_code": "5223",
                "isced_f": "0416",
                "persona_uuids": [seller.uuid, customer.uuid],
                "is_member": is_member,
                "free_units": free_count,
                "unanswerable": missing,
            },
        )


def create():
    return ButikKampanjPrissattning()
