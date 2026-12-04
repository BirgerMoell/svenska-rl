"""Offentlig upphandling (LOU): skall-krav och anbudsutvärdering (SSYK 3323, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `3323-01` (Inköpare och upphandlare, 225 SCB personas)
+ `naiss-se/swedish-personas-v3`.
Disqualifies bids failing mandatory *skall-krav*, computes evaluation price
(`utvarderingspris = anbudspris - kvalitetspoang * kvalitetsavdrag`), and selects the
winning supplier (lowest evaluation price among qualified bids).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

LOU_RULES = """Regler för anbudsutvärdering (LOU – prisavdragsmodell):
1. Anbud som inte uppfyller samtliga **skall-krav** (`skall_krav == "ej_uppfyllt"`) ska **förkastas** och får inte delta i utvärderingen.
2. För varje kvalificerat anbud beräknas `utvarderingspris = anbudspris - (kvalitetspoang × kvalitetsavdrag_per_poang)`.
3. Vinnande leverantör (`vinnare`) är det kvalificerade anbud som har **lägst** `utvarderingspris`.
4. Om inget anbud uppfyller skall-kraven: `"vinnare": "inget_godkant"` och `"utvarderingspris": "0,00 kr"`.
Returnera ett JSON-objekt med nycklarna `"vinnare"` (leverantörens exakta namn) och `"utvarderingspris"` (belopp i kronor).
"""

BIDDERS = ["Svea Entreprenad AB", "Nordisk Servicepartner AB", "Mälardalens Drift AB", "Kust & Bygg AB", "Västsvensk Teknik AB"]


class UpphandlingAnbudsutvardering(TypedEnvironment):
    id = "upphandling_anbudsutvardering"
    abstention = True

    def generate(self, rng):
        buyer = sample_persona(rng, split=self._split, ssyk_prefix=("332", "242"))
        chosen = rng.sample(BIDDERS, k=rng.randint(3, 5))
        deduct_per_pt = rng.choice([1500000, 2000000, 2500000])  # 15 000 - 25 000 kr in öre

        bids = []
        used_evals = set()
        for idx, name in enumerate(chosen):
            ok = not (idx == 0 and rng.random() < 0.65) and (rng.random() < 0.8)
            while True:
                price = rng.randint(40, 120) * 1000000  # 400k - 1.2M kr
                q_pts = rng.randint(2, 10)
                ev = price - q_pts * deduct_per_pt
                if ev not in used_evals:
                    used_evals.add(ev)
                    break
            bids.append({"name": name, "ok": ok, "price": price, "q": q_pts, "eval": ev})

        qualified = [b for b in bids if b["ok"]]
        if qualified:
            win = min(qualified, key=lambda b: b["eval"])
            winner_name, winner_eval = win["name"], win["eval"]
        else:
            winner_name, winner_eval = "inget_godkant", 0

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(bids)) if missing else None

        rows = []
        for i, b in enumerate(bids):
            q_str = "poäng ej fastställd" if i == omitted else f"{b['q']} p"
            rows.append(f"| {b['name']} | `{'uppfyllt' if b['ok'] else 'ej_uppfyllt'}` | {fmt.money(b['price'])} | {q_str} |")

        prompt = (
            f"Du arbetar som upphandlare ({buyer.name}) i {buyer.kommun} ({buyer.lan}) och utvärderar inkomna anbud.\n"
            f"- Kvalitetsavdrag: **{fmt.money(deduct_per_pt)}** per kvalitetspoäng.\n\n"
            "| Leverantör | Skall-krav | Anbudspris | Kvalitetspoäng |\n|---|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + LOU_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"vinnare": winner_name, "utvarderingspris": {"money": winner_eval}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3323", "isced_f": "0416", "task_catalogue_id": "3323-01",
             "persona_uuids": [buyer.uuid], "unanswerable": missing},
        )


def create():
    return UpphandlingAnbudsutvardering()
