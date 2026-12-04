"""Generiskt utbyte (TLV periodens vara) hos receptarie (SSYK 3213, ISCED-F 0914).

Grounded in `task_catalogue` blueprint `3213-06` (Receptarier, 50 SCB personas:
"Kvalitetssäkra processer och dokumentation inom läkemedelstillverkning eller apotek")
+ `naiss-se/swedish-personas-v3`.
Applies Swedish TLV generic-substitution rules: if doctor marked `utbyte_forbjudet == "ja"`,
dispense prescribed brand (covered by high-cost protection); if allowed and patient accepts,
dispense cheapest bioequivalent (`periodens vara`); if patient declines, patient pays
price difference outside high-cost protection!
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

TLV_RULES = """Regler för generiskt utbyte (TLV – Periodens vara på svenskt apotek):
1. Om förskrivaren har kryssat i `utbyte_forbjudet == "ja"`: expediera förskrivet preparat (`expedierat = forskrivet_namn`), patientens extra merkostnad = `0,00 kr`.
2. Annars om `patient_godkanner_utbyte == "ja"`: expediera **billigaste** utbytbara alternativet (Periodens vara), patientens extra merkostnad = `0,00 kr`.
3. Annars (`utbyte_forbjudet == "nej"` OCH `patient_godkanner_utbyte == "nej"`): expediera förskrivet preparat, och patienten betalar hela mellanskillnaden utanför högkostnadsskyddet: `merkostnad = max(0, forskrivet_pris - billigaste_pris)`.
Returnera ett JSON-objekt med nycklarna `"expedierat"` (preparatets exakta namn) och `"merkostnad"` (kronor).
"""

SUBST = [
    ("Atorvastatin", [("Lipitor 20 mg", 24900), ("Atorvastatin Krka 20 mg", 7900), ("Atorvastatin Teva 20 mg", 9400)]),
    ("Omeprazol", [("Losec 20 mg", 21500), ("Omeprazol Sandoz 20 mg", 6800), ("Omeprazol Actavis 20 mg", 8200)]),
    ("Losartan", [("Cozaar 50 mg", 19800), ("Losartan Bluefish 50 mg", 7400), ("Losartan Accord 50 mg", 8900)]),
]


class ReceptarieUtbyteGenerika(TypedEnvironment):
    id = "receptarie_utbyte_generika"
    abstention = True

    def generate(self, rng):
        pharm = sample_persona(rng, split=self._split, ssyk_prefix=("321", "228"))
        patient = sample_persona(rng, split=self._split, min_age=30, exclude_uuids={pharm.uuid})

        _, brands = rng.choice(SUBST)
        # Slight price jitter keeping cheapest distinct
        priced = [(n, p + rng.choice([-500, 0, 500, 1200])) for n, p in brands]
        prescribed_name, prescribed_price = priced[0]
        cheapest_name, cheapest_price = min(priced, key=lambda x: x[1])

        doc_block = rng.random() < 0.3
        pat_accept = rng.random() < 0.55

        if doc_block:
            disp, extra = prescribed_name, 0
        elif pat_accept:
            disp, extra = cheapest_name, 0
        else:
            disp, extra = prescribed_name, max(0, prescribed_price - cheapest_price)

        missing = rng.random() < 0.12
        omitted = rng.choice(["block", "price"]) if missing else None

        rows = [
            f"| {n} | {'pris saknas i TLV-listan' if (i == 1 and omitted == 'price') else fmt.money(p)} |"
            for i, (n, p) in enumerate(priced)
        ]
        prompt = (
            f"Du arbetar som receptarie ({pharm.name}) på apotek i {pharm.kommun} ({pharm.lan}) och expedierar "
            f"recept åt {patient.name}.\n\n"
            f"- Förskrivet läkemedel: **{prescribed_name}**\n"
            f"- Läkaren har angett `utbyte_forbjudet`: "
            f"{'fält saknas på recept' if omitted == 'block' else ('`ja`' if doc_block else '`nej`')}\n"
            f"- Patienten godkänner utbyte (`patient_godkanner_utbyte`): `{'ja' if pat_accept else 'nej'}`\n\n"
            "| Utbytbara preparat | Apotekens försäljningspris |\n|---|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + TLV_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"expedierat": disp, "merkostnad": {"money": extra}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3213", "isced_f": "0914", "task_catalogue_id": "3213-06",
             "persona_uuids": [pharm.uuid, patient.uuid], "unanswerable": missing},
        )


def create():
    return ReceptarieUtbyteGenerika()
