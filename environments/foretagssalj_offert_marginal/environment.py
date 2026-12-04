"""B2B-offert, volymrabatt, bruttomarginal och chefsattest (SSYK 3322, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `3322-03` (Företagssäljare: "Utarbeta kundspecifika
offerter och lösningsförslag baserat på kundens behov") + `naiss-se/swedish-personas-v3`.
Computes net offer price (excl. VAT) after tiered volume discount, gross margin % (rounded
half-up to integer), and whether sales director approval is required (`margin < 25%` or
`net_price > 250 000 kr`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

B2B_RULES = """Regler för B2B-offert och attest:
1. Alla belopp är **exklusive moms**.
2. Volymrabatt på listpriset för hela offerten (baserat på totalt listpris före rabatt):
   - `< 100 000,00 kr`: 0 % rabatt
   - `100 000,00 – 249 999,99 kr`: 8 % rabatt
   - `>= 250 000,00 kr`: 15 % rabatt
   Avrunda rabatten till hela ören (0,5 öre uppåt). `nettopris = listpris - rabatt`.
3. Bruttomarginal i procent (`bruttomarginal_procent`) = `((nettopris - intern_kostnad) / nettopris) × 100`, avrundat till närmaste heltal (0,5 uppåt).
4. Chefsgodkännande (`chefgodkannande`): `"ja"` om avrundad `bruttomarginal_procent < 25` ELLER `nettopris > 250 000,00 kr`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"nettopris"` (kronor), `"bruttomarginal_procent"` (heltal) och `"chefgodkannande"` (`"ja"` eller `"nej"`).
"""


class ForetagssaljOffertMarginal(TypedEnvironment):
    id = "foretagssalj_offert_marginal"
    abstention = True

    def generate(self, rng):
        rep = sample_persona(rng, split=self._split, ssyk_prefix=("332", "243"))
        buyer = sample_persona(rng, split=self._split, exclude_uuids={rep.uuid})

        products = [
            ("Molnlicens Enterprise (årslicens)", rng.randint(4, 25), 950000, 520000),
            ("Implementeringspaket (dagar)", rng.randint(3, 15), 1150000, 740000),
            ("Hårdvaruterminal Pro", rng.randint(5, 30), 420000, 310000),
            ("Supportavtal SLA Guld (år)", rng.randint(1, 5), 2400000, 1450000),
        ]
        chosen = rng.sample(products, k=rng.randint(2, 3))
        list_total = sum(qty * lp for _, qty, lp, _ in chosen)
        cost_total = sum(qty * c for _, qty, _, c in chosen)

        if list_total >= 25000000:
            disc_pct = 15
        elif list_total >= 10000000:
            disc_pct = 8
        else:
            disc_pct = 0
        discount = round_half_up(list_total * disc_pct, 100)
        net_price = list_total - discount
        margin_pct = round_half_up((net_price - cost_total) * 100, net_price)
        needs_mgr = "ja" if (margin_pct < 25 or net_price > 25000000) else "nej"

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        rows = [
            f"| {name} | {qty} | {fmt.money(lp)} | {'inköpspris saknas' if i == omitted else fmt.money(c)} |"
            for i, (name, qty, lp, c) in enumerate(chosen)
        ]

        prompt = (
            f"Du arbetar som företagssäljare ({rep.name}) i {rep.kommun} ({rep.lan}) och tar fram en B2B-offert "
            f"till kontaktpersonen {buyer.name} ({buyer.workplace or 'svenskt företag'}).\n\n"
            "| Artikel | Antal | Listpris/st | Intern kostnad/st |\n|---|---:|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + B2B_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "nettopris": {"money": net_price},
                    "bruttomarginal_procent": margin_pct,
                    "chefgodkannande": needs_mgr,
                },
            }
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "3322",
                "isced_f": "0416",
                "task_catalogue_id": "3322-03",
                "persona_uuids": [rep.uuid, buyer.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return ForetagssaljOffertMarginal()
