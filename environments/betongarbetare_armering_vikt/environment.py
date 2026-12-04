"""Armeringsmängd och stålvikt för betongarbetare (SSYK 7113, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7113-11` (Betongarbetare, 100 SCB personas:
"Registrera arbetstider och materialåtgång") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

ARM_RULES = """Regler för armeringsberäkning (enkelt armeringsnät i X- och Y-led):
1. Antal järn längs X (längd `L`, bredd `B`, centrumavstånd `cc` i meter): `antal_x = floor(B / cc) + 1`, total längd i X-led = `antal_x × L`.
2. Antal järn längs Y: `antal_y = floor(L / cc) + 1`, total längd i Y-led = `antal_y × B`.
3. `total_langd_m` = `(antal_x × L) + (antal_y × B)` (heltal meter).
4. `total_vikt_kg` = `total_langd_m × vikt_kg_per_m`, avrundat till närmaste heltal kg (0,5 kg uppåt).
Returnera ett JSON-objekt med nycklarna `"total_langd_m"` (heltal) och `"total_vikt_kg"` (heltal).
"""


class BetongarbetareArmeringVikt(TypedEnvironment):
    id = "betongarbetare_armering_vikt"
    abstention = True

    def generate(self, rng):
        worker = sample_persona(rng, split=self._split, ssyk_prefix=("711", "311"))
        # Choose L, B, cc_cm so L and B are whole meters and B/cc, L/cc are exact integers
        cc_cm = rng.choice([15, 20, 25])
        L = rng.choice([6, 9, 12, 15]) if cc_cm == 15 else rng.choice([6, 8, 10, 12, 14])
        B = rng.choice([3, 6, 9]) if cc_cm == 15 else rng.choice([4, 6, 8, 10])
        # Rebar Ø10 (0.62 kg/m), Ø12 (0.89 kg/m), Ø16 (1.58 kg/m) in hundredths kg/m
        dim, w_x100 = rng.choice([("Ø10", 62), ("Ø12", 89), ("Ø16", 158)])

        nx = (B * 100) // cc_cm + 1
        ny = (L * 100) // cc_cm + 1
        tot_m = nx * L + ny * B
        tot_kg = round_half_up(tot_m * w_x100, 100)

        missing = rng.random() < 0.12
        omitted = rng.choice(["cc", "dim"]) if missing else None

        prompt = (
            f"Du arbetar som betongarbetare ({worker.name}) i {worker.kommun} ({worker.lan}) och beräknar "
            f"armeringsmängd för en rektangulär betongplatta ({L} m × {B} m).\n\n"
            f"- Centrumavstånd (`cc`): {'saknas på armeringsritning' if omitted == 'cc' else f'{cc_cm} cm ({cc_cm / 100:.2f} m)'}\n"
            f"- Armeringsjärn: {'dimension saknas' if omitted == 'dim' else f'{dim} ({w_x100 / 100:.2f} kg/m)'}\n\n"
            + ARM_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_langd_m": tot_m, "total_vikt_kg": tot_kg}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "7113", "isced_f": "0732", "task_catalogue_id": "7113-11",
             "persona_uuids": [worker.uuid], "unanswerable": missing},
        )


def create():
    return BetongarbetareArmeringVikt()
