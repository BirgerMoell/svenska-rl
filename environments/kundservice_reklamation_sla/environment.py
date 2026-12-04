"""Reklamation, ångerrätt och SLA-svarsfrist i svensk kundservice (SSYK 4222, ISCED-F 0415).

Grounded in `svenska-rl` support workflows, `svrl.kontoret.kalender` (Swedish holidays &
working days), and `naiss-se/swedish-personas-v3`.
Applies Swedish *Distansavtalslagen* (14-day withdrawal right for distance purchases,
excluding custom-made goods) and *Konsumentköplagen* (3-year complaint period for defects),
plus SLA response deadline in Swedish working days. ~12% omit purchase date -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

import datetime as dt

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import kalender
from svrl.kontoret.personas import sample_persona

SUPPORT_RULES = """Regler för retur, reklamation och SLA:
1. **Ångerrätt** (orsak `angrat_kop`): gäller ENDAST om köpet skedde på distans (`kanal == "distans"`), varan INTE är specialtillverkad (`specialtillverkad == "nej"`), och ärendet anmäls inom högst **14 kalenderdagar** från leveransdatum (`anmalningsdatum - leveransdatum <= 14`). Då: `"atgard": "godkann_retur"`. Annars: `"atgard": "avslag"`.
2. **Reklamation** (orsak `trasig_vara`): gäller för både butiks- och distansköp om felet anmäls inom högst **1095 kalenderdagar** (3 år) från leveransdatum och skadan inte är kundorsakad (`kundorsakad == "nej"`). Då: `"atgard": "godkann_reklamation"`. Annars: `"atgard": "avslag"`.
3. **Svarsfrist (SLA)**: kunden ska få svar inom exakt det angivna antalet **svenska arbetsdagar** (måndag–fredag exkl. svenska helgdagar samt midsommarafton, julafton och nyårsafton) räknat från anmälningsdatumet.
Returnera ett JSON-objekt med nycklarna `"atgard"` och `"svarsfrist"` (`ÅÅÅÅ-MM-DD`).
"""


class KundserviceReklamationSla(TypedEnvironment):
    id = "kundservice_reklamation_sla"
    abstention = True

    def generate(self, rng):
        agent = sample_persona(rng, split=self._split, ssyk_prefix=("422", "411", "522"))
        customer = sample_persona(rng, split=self._split, exclude_uuids={agent.uuid})

        report_date = dt.date(2026, 1, 5) + dt.timedelta(days=rng.randint(0, 350))
        while not kalender.is_working_day(report_date):
            report_date += dt.timedelta(days=1)

        reason = rng.choice(["angrat_kop", "trasig_vara"])
        channel = rng.choice(["distans", "butik"])
        custom = rng.random() < 0.25
        user_fault = rng.random() < 0.25
        sla_days = rng.choice([2, 3, 5])

        if reason == "angrat_kop":
            days_ago = rng.choice([3, 7, 14, 15, 22, 35])
        else:
            days_ago = rng.choice([30, 180, 500, 1095, 1120, 1300])
        delivery_date = report_date - dt.timedelta(days=days_ago)

        if reason == "angrat_kop":
            ok = channel == "distans" and not custom and days_ago <= 14
            action = "godkann_retur" if ok else "avslag"
        else:
            ok = days_ago <= 1095 and not user_fault
            action = "godkann_reklamation" if ok else "avslag"

        deadline = kalender.add_working_days(report_date, sla_days).isoformat()

        missing = rng.random() < 0.12
        prompt = (
            f"Du arbetar på kundservice ({agent.name}) i {agent.kommun} ({agent.lan}).\n"
            f"Kund: {customer.name} ({customer.kommun}).\n\n"
            "Ärendeuppgifter:\n"
            f"- Ärendetyp / orsak: `{reason}`\n"
            f"- Köpkanal: `{channel}`\n"
            f"- Specialtillverkad vara: `{'ja' if custom else 'nej'}`\n"
            f"- Kundorsakad skada: `{'ja' if user_fault else 'nej'}`\n"
            f"- Leveransdatum: {'kvitto/leveransdatum saknas' if missing else delivery_date.isoformat()}\n"
            f"- Anmälningsdatum: {report_date.isoformat()}\n"
            f"- Avtalad SLA-svarsfrist: {sla_days} svenska arbetsdagar\n\n"
            + SUPPORT_RULES
        )

        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": {"atgard": action, "svarsfrist": deadline}}
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "4222",
                "isced_f": "0415",
                "persona_uuids": [agent.uuid, customer.uuid],
                "reason": reason,
                "action": action,
                "unanswerable": missing,
            },
        )


def create():
    return KundserviceReklamationSla()
