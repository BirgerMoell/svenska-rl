"""Närvaro, personaltäthet och specialkost på svensk förskola (SSYK 5311/2343, ISCED-F 0922).

Grounded in `task_catalogue` blueprints `5311-10` (Barnskötare: "Administrera närvaro och
frånvaro för barnen i verksamheten") and `2343-07` (Förskollärare) + `naiss-se/swedish-personas-v3`.
Computes present children, required staff according to Swedish preschool ratio (1:4 for
småbarnsavdelning 1-3 år, 1:6 for syskonavdelning 4-5 år, ceiling division), number of
substitutes (`vikarier`) needed, and special-diet meal count. ~12% omit staff count -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

FORSKOLA_RULES = """Regler för bemanning och kostbeställning (kommunal förskola):
1. Räkna endast barn med status `närvarande` (inte `sjuk`, `ledig` eller `VAB`).
2. Krav på antal pedagoger i tjänst = `ceil(antal_narvarande / max_barn_per_pedagog)`, där `max_barn_per_pedagog` är **4** på småbarnsavdelning (1–3 år) och **6** på syskonavdelning (4–5 år).
3. Antal vikarier som måste bokas (`vikarier`) = `max(0, krav_pedagoger - ordinarie_i_tjanst)`.
4. Antal specialkostportioner (`specialkost`) = antal **närvarande** barn som har angiven allergi/specialkost (inte `ingen`).
Returnera ett JSON-objekt med nycklarna `"narvarande"`, `"vikarier"` och `"specialkost"` (heltal).
"""

DIETS = ["ingen", "ingen", "ingen", "mjölkprotein", "gluten", "nötallergi", "laktosfri"]
STATUSES = ["närvarande", "närvarande", "närvarande", "närvarande", "sjuk", "ledig"]


class ForskolaNarvaroBemanning(TypedEnvironment):
    id = "forskola_narvaro_bemanning"
    abstention = True

    def generate(self, rng):
        staff = sample_persona(rng, split=self._split, ssyk_prefix=("531", "234"))
        avd_type = rng.choice(["småbarnsavdelning (1–3 år)", "syskonavdelning (4–5 år)"])
        ratio = 4 if "1–3" in avd_type else 6
        n_kids = rng.randint(10, 18)
        ord_staff = rng.randint(1, 3)

        present = 0
        special = 0
        rows = []
        for i in range(1, n_kids + 1):
            st = rng.choice(STATUSES)
            diet = rng.choice(DIETS)
            if st == "närvarande":
                present += 1
                if diet != "ingen":
                    special += 1
            rows.append(f"| Barn {i:02d} | {st} | {diet} |")

        req_staff = math.ceil(present / ratio) if present > 0 else 0
        subs = max(0, req_staff - ord_staff)

        missing = rng.random() < 0.12
        staff_str = "ej rapporterat från morgonmöte" if missing else f"{ord_staff} st"

        prompt = (
            f"Du arbetar som {staff.job_title or 'barnskötare'} på en förskola i {staff.kommun} ({staff.lan}).\n"
            f"Avdelning: **{avd_type}**\n"
            f"Ordinarie personal i tjänst idag: {staff_str}\n\n"
            "| Barn | Status | Allergi / specialkost |\n|---|---|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + FORSKOLA_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"narvarande": present, "vikarier": subs, "specialkost": special}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "5311",
                "isced_f": "0922",
                "task_catalogue_id": "5311-10",
                "persona_uuids": [staff.uuid],
                "unanswerable": missing,
            },
        )


def create():
    return ForskolaNarvaroBemanning()
