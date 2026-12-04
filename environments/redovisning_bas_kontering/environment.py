"""Löpande bokföring enligt svensk BAS-kontoplan (SSYK 3313, ISCED-F 0412).

Grounded in `task_catalogue` blueprint `3313-01` (Redovisningsekonomer, 293 SCB personas:
"Bokför löpande transaktioner såsom kund- och leverantörsfakturor i företagets redovisningssystem")
+ `naiss-se/swedish-personas-v3`.
Maps a Swedish supplier invoice to its exact BAS-kontoplan debit account, net expense,
input VAT (`2641`), and credit account (`2440` for invoice or `1930` for direct bank payment).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

BAS_TABLE = [
    ("5010", "Lokalhyra", 25, "Kvartalshyra för kontorslokal (frivilligt skattskyldig hyresvärd)"),
    ("5410", "Förbrukningsinventarier", 25, "Inköp av ergonomiska kontorsstolar och bildskärmar"),
    ("5800", "Resekostnader (tåg/flyg inrikes)", 6, "Tågbiljetter för tjänsteresa Stockholm–Göteborg"),
    ("6110", "Kontorsmaterial", 25, "Kopieringspapper, pärmar och pennor till kontoret"),
    ("6212", "Mobiltelefon", 25, "Månadsabonnemang för företagets mobiltelefoner"),
    ("6540", "IT-tjänster", 25, "Månadslicens för molnbaserat affärs- och lönesystem"),
]

BAS_RULES = """Utdrag ur svensk BAS-kontoplan:
- `5010`: Lokalhyra | `5410`: Förbrukningsinventarier | `5800`: Resekostnader (inrikes persontransport, 6 % moms)
- `6110`: Kontorsmaterial | `6212`: Mobiltelefon | `6540`: IT-tjänster
- `2641`: Debiterad ingående moms | `2440`: Leverantörsskulder (obetald faktura) | `1930`: Företagskonto (betald direkt från bankkonto)

Regler för kontering:
1. Välj rätt kostnadskonto (`kostnadskonto`) ur listan ovan.
2. Beloppet på underlaget är **inklusive moms**: beräkna `moms_belopp = brutto × momssats / (100 + momssats)` (avrundat till hela ören, 0,5 öre uppåt) och `kostnad_belopp = brutto - moms_belopp`.
3. Välj `kreditkonto`: `"2440"` om fakturan betalas senare (leverantörsskuld), eller `"1930"` om utgiften betalats direkt från företagskontot.
Returnera ett JSON-objekt med nycklarna `"kostnadskonto"`, `"kostnad_belopp"`, `"moms_belopp"` och `"kreditkonto"`.
"""


class RedovisningBasKontering(TypedEnvironment):
    id = "redovisning_bas_kontering"
    abstention = True

    def generate(self, rng):
        acc = sample_persona(rng, split=self._split, ssyk_prefix=("331", "241", "411"))
        konto, label, rate, desc = rng.choice(BAS_TABLE)
        direct_paid = rng.random() < 0.4
        gross = rng.randint(15, 240) * 10000 + rng.choice([0, 2500, 5000])

        vat = round_half_up(gross * rate, 100 + rate)
        net = gross - vat
        credit = "1930" if direct_paid else "2440"

        missing = rng.random() < 0.12
        omitted = rng.choice(["amount", "pay_mode"]) if missing else None

        pay_text = (
            "betalsätt saknas på verifikationen"
            if omitted == "pay_mode"
            else ("betald direkt via företagskonto (bank)" if direct_paid else "leverantörsfaktura med 30 dagars betalningstid (obetald)")
        )
        amt_text = "belopp oläsligt på kvittot" if omitted == "amount" else fmt.money(gross)

        prompt = (
            f"Du arbetar som redovisningsekonom ({acc.name}) i {acc.kommun} ({acc.lan}) och bokför en affärshändelse i Fortnox.\n\n"
            f"- Beskrivning: {desc}\n"
            f"- Totalbelopp inklusive {rate} % moms: {amt_text}\n"
            f"- Betalningsstatus: {pay_text}\n\n"
            + BAS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "kostnadskonto": konto,
                    "kostnad_belopp": {"money": net},
                    "moms_belopp": {"money": vat},
                    "kreditkonto": credit,
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3313", "isced_f": "0412", "task_catalogue_id": "3313-01",
             "persona_uuids": [acc.uuid], "konto": konto, "unanswerable": missing},
        )


def create():
    return RedovisningBasKontering()
