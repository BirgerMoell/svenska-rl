"""Säkrings- och kabeldimensionering för svensk elinstallation (SSYK 7411/2143, ISCED-F 0713).

Grounded in `task_catalogue` blueprints `7411-08` (Installations- och serviceelektriker)
and `2143-01` (Civilingenjör elektroteknik) + `naiss-se/swedish-personas-v3`.
Computes load current for 1-phase (230 V) or 3-phase (400 V, factor 1.732) resistive loads,
selects minimum standard Swedish fuse size (10, 13, 16, 20, 25, 32 A), and minimum copper
conductor cross-section (1,5 / 2,5 / 4 / 6 mm²) per explicit Swedish table.
"""
from __future__ import annotations

import math

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

FUSE_TABLE = [
    (10, "1,5 mm²"),
    (13, "1,5 mm²"),
    (16, "2,5 mm²"),
    (20, "4 mm²"),
    (25, "6 mm²"),
    (32, "6 mm²"),
]

EL_RULES = """Regler för dimensionering (svensk elinstallation, resistiv last cos φ = 1):
1. Beräkna total effekt `P` (W) som summan av alla anslutna laster på gruppen.
2. Beräkna belastningsström `I` (A):
   - Enfas 230 V: `I = P / 230`
   - Trefas 400 V: `I = P / (400 × 1,732)` (dvs. `P / 692,8`)
3. Välj **minsta** standardsäkring (`sakring_a`) ur tabellen som är `>= I` (strikt, dvs. `I <= sakring_a`):
   - `10 A` → kabelarea `"1,5 mm²"`
   - `13 A` → kabelarea `"1,5 mm²"`
   - `16 A` → kabelarea `"2,5 mm²"`
   - `20 A` → kabelarea `"4 mm²"`
   - `25 A` → kabelarea `"6 mm²"`
   - `32 A` → kabelarea `"6 mm²"`
Returnera ett JSON-objekt med nycklarna `"total_w"` (heltal), `"sakring_a"` (heltal) och `"kabelarea"` (sträng enligt tabellen).
"""


class ElektrikerKabeldimensionering(TypedEnvironment):
    id = "elektriker_kabeldimensionering"
    abstention = True

    def generate(self, rng):
        elec = sample_persona(rng, split=self._split, ssyk_prefix=("741", "214", "311"))
        phase = rng.choice(["enfas", "trefas"])

        if phase == "enfas":
            loads = [
                ("Varmvattenberedare", rng.choice([1200, 1500, 2000, 2400])),
                ("Elradiator", rng.choice([600, 800, 1000, 1200])),
                ("Belysningsgrupp LED", rng.choice([180, 240, 360])),
                ("Diskmaskin", rng.choice([1800, 2100, 2200])),
            ]
            chosen = rng.sample(loads, k=rng.randint(2, 3))
            total_w = sum(w for _, w in chosen)
            # Keep within 32A enfas (<= 7360 W)
            while total_w > 7200:
                chosen.pop()
                total_w = sum(w for _, w in chosen)
            current = total_w / 230.0
        else:
            loads = [
                ("Laddbox elbil", rng.choice([7400, 11000])),
                ("Bergvärmepump", rng.choice([3500, 4800, 6000])),
                ("Bastuaggregat", rng.choice([4500, 6000, 8000])),
                ("Induktionshäll", rng.choice([3700, 5200, 7200])),
            ]
            chosen = rng.sample(loads, k=rng.randint(2, 3))
            total_w = sum(w for _, w in chosen)
            while total_w > 21500:
                chosen.pop()
                total_w = sum(w for _, w in chosen)
            current = total_w / 692.8

        fuse, cable = next((f, c) for f, c in FUSE_TABLE if current <= f)

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(chosen)) if missing else None

        rows = [
            f"- {name}: {'effekt saknas på typskylt' if i == omitted else f'{w} W'}"
            for i, (name, w) in enumerate(chosen)
        ]

        prompt = (
            f"Du arbetar som {elec.job_title or 'installationselektriker'} ({elec.name}) i {elec.kommun} ({elec.lan}).\n"
            f"Systemtyp: **{'Enfas 230 V' if phase == 'enfas' else 'Trefas 400 V'}**\n\n"
            "Anslutna laster på gruppen:\n"
            + "\n".join(rows)
            + "\n\n"
            + EL_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_w": total_w, "sakring_a": fuse, "kabelarea": cable}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "7411",
                "isced_f": "0713",
                "task_catalogue_id": "7411-08",
                "persona_uuids": [elec.uuid],
                "phase": phase,
                "unanswerable": missing,
            },
        )


def create():
    return ElektrikerKabeldimensionering()
