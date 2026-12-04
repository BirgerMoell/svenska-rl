"""Kör- och vilotider för yrkesförare i Sverige/EU (SSYK 8332, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `8332-02` (Lastbilsförare m.fl.: "Planerar rutter
och optimerar körscheman för effektiva leveranser") + `naiss-se/swedish-personas-v3`.
Evaluates a truck driver's daily driving/break log against EU Regulation 561/2006 rules:
max 270 min (4h30m) continuous driving without a qualifying 45 min break (or 15+30 split),
and max 540 min (9h) normal daily driving (or 600 min if extended day allowed).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

DRIVE_RULES = """Regler för kör- och vilotider (EU 561/2006 / Transportstyrelsen):
1. Sammanhängande körtid får vara högst **270 minuter** (4 h 30 min) innan en godkänd rast om minst **45 minuter** tas. (En kortare paus < 45 min nollställer INTE sammanhängande körtid i denna kontroll.)
2. Total daglig körtid får vara högst **540 minuter** (9 h) på en normaldag, eller **600 minuter** (10 h) om förlängd kördag är tillåten (`forlangd_kordag == "ja"`).
3. Beräkna:
   - `"total_kortid_min"`: summan av alla körpass i minuter (heltal).
   - `"regelbrott"`: `"ja"` om något sammanhängande körblock utan minst 45 min rast överstiger 270 min ELLER `total_kortid_min` överstiger dagens maxgräns; annars `"nej"`.
   - `"kvarvarande_kortid_min"`: `max(0, dagens_maxgrans - total_kortid_min)` (heltal).
Returnera ett JSON-objekt med nycklarna `"total_kortid_min"`, `"regelbrott"` och `"kvarvarande_kortid_min"`.
"""


class LastbilKorOchVilotid(TypedEnvironment):
    id = "lastbil_kor_och_vilotid"
    abstention = True

    def generate(self, rng):
        driver = sample_persona(rng, split=self._split, ssyk_prefix=("833", "832", "432"))
        extended = rng.random() < 0.35
        daily_cap = 600 if extended else 540

        n_legs = rng.randint(3, 5)
        legs = []
        breaks = []
        for i in range(n_legs):
            legs.append(rng.choice([90, 105, 120, 135, 150, 165, 180]))
            if i < n_legs - 1:
                breaks.append(rng.choice([15, 20, 30, 45, 45, 60]))

        total_drive = sum(legs)
        # Check continuous driving blocks separated by breaks >= 45
        cont = 0
        max_cont = 0
        for i, d in enumerate(legs):
            cont += d
            max_cont = max(max_cont, cont)
            if i < len(breaks) and breaks[i] >= 45:
                cont = 0

        violation = "ja" if (max_cont > 270 or total_drive > daily_cap) else "nej"
        remaining = max(0, daily_cap - total_drive)

        missing = rng.random() < 0.12
        omitted = rng.randrange(n_legs) if missing else None

        log_lines = []
        for i, d in enumerate(legs):
            d_str = "färdskrivardata saknas" if i == omitted else f"{d} min"
            log_lines.append(f"- Körpass {i + 1}: {d_str}")
            if i < len(breaks):
                log_lines.append(f"- Rast efter pass {i + 1}: {breaks[i]} min")

        prompt = (
            f"Du arbetar som lastbilsförare/transportledare ({driver.name}) med utgångspunkt i {driver.kommun} ({driver.lan}).\n"
            f"Förlängd kördag tillåten idag (`forlangd_kordag`): `{'ja' if extended else 'nej'}`.\n\n"
            "Dagens färdskrivarlogg:\n"
            + "\n".join(log_lines)
            + "\n\n"
            + DRIVE_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_kortid_min": total_drive, "regelbrott": violation, "kvarvarande_kortid_min": remaining}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "8332", "isced_f": "1041", "task_catalogue_id": "8332-02",
             "persona_uuids": [driver.uuid], "unanswerable": missing},
        )


def create():
    return LastbilKorOchVilotid()
