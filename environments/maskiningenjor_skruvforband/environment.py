"""Skjuvlastkontroll av skruvförband i maskinkonstruktion (SSYK 3114, ISCED-F 0715).

Grounded in `task_catalogue` blueprint `3114-01` (Ingenjörer och tekniker inom
maskinteknik, 210 SCB personas: "Konstruera mekaniska komponenter och system")
+ `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

BOLT_RULES = """Regler för dimensionering av skruvförband (skjuvlast):
1. `total_kapacitet_kn` = `antal_skruvar × tillaten_skjuvlast_per_skruv_kn`.
2. Dimensionerande last med säkerhetsfaktor = `yttre_skjuvlast_kn × sakerhetsfaktor`.
3. `godkant`: `"ja"` om `total_kapacitet_kn >= dimensionerande_last`; annars `"nej"`.
4. `min_antal_skruvar` = minsta heltal skruvar som krävs för att klara dimensionerande last (`ceil(dimensionerande_last / tillaten_skjuvlast_per_skruv_kn)`).
Returnera ett JSON-objekt med nycklarna `"total_kapacitet_kn"` (heltal), `"godkant"` (`"ja"` eller `"nej"`) och `"min_antal_skruvar"` (heltal).
"""


class MaskiningenjorSkruvforband(TypedEnvironment):
    id = "maskiningenjor_skruvforband"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("311", "214"))
        bolt_dim, cap_per = rng.choice([("M10 (8.8)", 22), ("M12 (8.8)", 32), ("M16 (8.8)", 60), ("M20 (8.8)", 94)])
        n_bolts = rng.choice([4, 6, 8, 10, 12])
        load_kn = rng.randint(60, 420)
        sf_x10 = rng.choice([15, 20, 25])  # 1.5, 2.0, 2.5

        tot_cap = n_bolts * cap_per
        # Exact integer comparison: tot_cap * 10 >= load_kn * sf_x10
        ok = "ja" if tot_cap * 10 >= load_kn * sf_x10 else "nej"
        # min_bolts = ceil((load_kn * sf_x10) / (10 * cap_per))
        min_bolts = (load_kn * sf_x10 + (10 * cap_per) - 1) // (10 * cap_per)

        missing = rng.random() < 0.12
        omitted = rng.choice(["load", "sf"]) if missing else None

        prompt = (
            f"Du arbetar som maskiningenjör ({eng.name}) i {eng.kommun} ({eng.lan}) och kontrollerar ett "
            f"skruvförband med **{n_bolts} st {bolt_dim}**.\n\n"
            f"- Tillåten skjuvlast per skruv: {cap_per} kN\n"
            f"- Yttre skjuvlast: {'lastfall saknas' if omitted == 'load' else f'{load_kn} kN'}\n"
            f"- Krävd säkerhetsfaktor: {'saknas i specifikation' if omitted == 'sf' else f'{sf_x10 / 10:.1f}'}\n\n"
            + BOLT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_kapacitet_kn": tot_cap, "godkant": ok, "min_antal_skruvar": min_bolts}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3114", "isced_f": "0715", "task_catalogue_id": "3114-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return MaskiningenjorSkruvforband()
