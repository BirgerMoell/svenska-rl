"""DC-kretsberäkning och effektmotstånd för elkonstruktör (SSYK 3113, ISCED-F 0715).

Grounded in `task_catalogue` blueprint `3113-01` (Ingenjörer och tekniker inom
elektroteknik, 290 SCB personas: "Konstruera elektriska system och kretsar för
industriella applikationer") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

OHM_RULES = """Regler för seriekopplad DC-krets (Ohms lag):
1. Total resistans `R_tot = R1 + R2` (ohm).
2. Ström i milliampere (`strom_ma`) = `(U / R_tot) × 1000`, avrundat till närmaste heltal mA (0,5 uppåt).
3. Effektutveckling i hela kretsen i milliwatt (`effekt_mw`) = `(U × U / R_tot) × 1000`, avrundat till närmaste heltal mW (0,5 uppåt).
4. Minsta godkända standardeffekttålighet (`motstandsklass`, med minst 2× säkerhetsmarginal, dvs. `klass_mw >= 2 × effekt_mw`):
   - `250 mW` -> `"0.25W"` | `500 mW` -> `"0.5W"` | `1000 mW` -> `"1W"` | `2000 mW` -> `"2W"` | `5000 mW` -> `"5W"` | `10000 mW` -> `"10W"`.
Returnera ett JSON-objekt med nycklarna `"strom_ma"` (heltal), `"effekt_mw"` (heltal) och `"motstandsklass"`.
"""

RATINGS = [(250, "0.25W"), (500, "0.5W"), (1000, "1W"), (2000, "2W"), (5000, "5W"), (10000, "10W")]


class ElkonstruktorOhmEffekt(TypedEnvironment):
    id = "elkonstruktor_ohm_effekt"
    abstention = True

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, ssyk_prefix=("311", "214", "741"))
        u = rng.choice([5, 12, 24])
        r1 = rng.choice([100, 150, 220, 330, 470, 680, 1000])
        r2 = rng.choice([100, 150, 220, 330, 470, 680, 1000])
        r_tot = r1 + r2

        i_ma = round_half_up(u * 1000, r_tot)
        p_mw = round_half_up(u * u * 1000, r_tot)
        rating = next(lbl for mw, lbl in RATINGS if mw >= 2 * p_mw)

        missing = rng.random() < 0.12
        omitted = rng.choice(["u", "r2"]) if missing else None

        prompt = (
            f"Du arbetar som elkonstruktör ({eng.name}) i {eng.kommun} ({eng.lan}) och dimensionerar en "
            "seriekopplad styrkrets.\n\n"
            f"- Matningsspänning (`U`): {'ej specificerad' if omitted == 'u' else f'{u} V DC'}\n"
            f"- Motstånd `R1`: {r1} ohm\n"
            f"- Motstånd `R2`: {'saknas i kretsschema' if omitted == 'r2' else f'{r2} ohm'}\n\n"
            + OHM_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"strom_ma": i_ma, "effekt_mw": p_mw, "motstandsklass": rating}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3113", "isced_f": "0715", "task_catalogue_id": "3113-01",
             "persona_uuids": [eng.uuid], "unanswerable": missing},
        )


def create():
    return ElkonstruktorOhmEffekt()
