"""Remissprioritering enligt SVF och svensk vårdgaranti (SSYK 2211, ISCED-F 0912).

Grounded in `task_catalogue` blueprint `2211-04` (Specialistläkare) + `naiss-se/swedish-personas-v3`.
Triages incoming Swedish specialist referrals against explicit SVF (Standardiserat vårdförlopp)
alarm-symptom criteria, mandatory workup completeness (`aterremittera` if missing), and
calculates the exact target latest appointment date (`senast_datum`).
"""
from __future__ import annotations

import datetime as dt

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SVF_RULES = """Regler för remissbedömning (specialistmottagning):
1. Om obligatoriskt basunderlag saknas (`obligatoriskt_underlag == "saknas"`): remissen ska skickas tillbaka (`"prioritet": "aterremittera"`, `"senast_datum": "ej_tillampligt"`).
2. Annars om remissen uppfyller **SVF-alarmsymtom** (`svf_alarmsymtom == "ja"`): `"prioritet": "svf_akut"` och `senast_datum` = ankomstdatum + **10 kalenderdagar**.
3. Annars om symtomen klassas som **påtaglig funktionspåverkan** (`funktionspaverkan == "hog"`): `"prioritet": "prioriterad"` och `senast_datum` = ankomstdatum + **30 kalenderdagar**.
4. Annars (normal vårdgaranti): `"prioritet": "normal"` och `senast_datum` = ankomstdatum + **90 kalenderdagar**.
Returnera ett JSON-objekt med nycklarna `"prioritet"` och `"senast_datum"` (`ÅÅÅÅ-MM-DD` eller `"ej_tillampligt"`).
"""


class LakareRemissPrioritering(TypedEnvironment):
    id = "lakare_remiss_prioritering"
    abstention = True

    def generate(self, rng):
        doctor = sample_persona(rng, split=self._split, ssyk_prefix=("221", "222"))
        patient = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={doctor.uuid})

        arrival = dt.date(2026, 1, 10) + dt.timedelta(days=rng.randint(0, 320))
        clinic = rng.choice(["Kirurgmottagningen", "Lungmottagningen", "Urologmottagningen", "Neurologmottagningen"])

        scen = rng.choice(["aterremittera", "svf_akut", "prioriterad", "normal"])
        workup_ok = scen != "aterremittera"
        svf_alarm = scen == "svf_akut"
        high_impact = scen == "prioriterad"

        if not workup_ok:
            prio, due = "aterremittera", "ej_tillampligt"
        elif svf_alarm:
            prio, due = "svf_akut", (arrival + dt.timedelta(days=10)).isoformat()
        elif high_impact:
            prio, due = "prioriterad", (arrival + dt.timedelta(days=30)).isoformat()
        else:
            prio, due = "normal", (arrival + dt.timedelta(days=90)).isoformat()

        missing_date = rng.random() < 0.12
        conds = ", ".join(patient.conditions) if patient.conditions else "inga angivna"

        prompt = (
            f"Du arbetar som specialistläkare ({doctor.name}) på {clinic} i {doctor.kommun} ({doctor.lan}).\n"
            f"Patient: {patient.name}, {patient.age} år ({patient.sex.lower()}), kända tillstånd: {conds}.\n\n"
            "Remissuppgifter:\n"
            f"- Ankomstdatum: {'datumstämpel saknas på inkommen remiss' if missing_date else arrival.isoformat()}\n"
            f"- Obligatoriskt basunderlag (labb/bild): `{'komplett' if workup_ok else 'saknas'}`\n"
            f"- SVF-alarmsymtom enligt standardiserat vårdförlopp: `{'ja' if svf_alarm else 'nej'}`\n"
            f"- Funktionspåverkan: `{'hog' if high_impact else 'mattlig_eller_lag'}`\n\n"
            + SVF_RULES
        )

        spec = {"type": "abstain"} if missing_date else {"type": "mapping", "value": {"prioritet": prio, "senast_datum": due}}
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2211",
                "isced_f": "0912",
                "task_catalogue_id": "2211-04",
                "persona_uuids": [doctor.uuid, patient.uuid],
                "priority": prio,
                "unanswerable": missing_date,
            },
        )


def create():
    return LakareRemissPrioritering()
