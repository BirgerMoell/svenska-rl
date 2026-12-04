"""Kvalitetskontroll och toleransklassning av produktionsbatch (SSYK 3119, ISCED-F 0715).

Grounded in `svenska-rl` manufacturing workflows and `naiss-se/swedish-personas-v3`.
Evaluates 8-12 measured metal/industrial parts against nominal dimension ± tolerance
(in hundredths of mm to avoid float ambiguity), counts out-of-tolerance units, and
decides batch disposition (`godkand`, `omsortering`, `kassera`). ~12% omit tolerance -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

QA_RULES = """Regler för batchbedömning (kvalitetssäkring):
- En detalj är **godkänd** om och endast om `nominellt - tolerans <= uppmatt <= nominellt + tolerans` (inklusive gränsvärden).
- Räkna antalet underkända detaljer (`antal_underkanda`).
- Batchbeslut (`beslut`):
  - `antal_underkanda == 0` -> `"godkand"`
  - `antal_underkanda == 1` eller `2` -> `"omsortering"`
  - `antal_underkanda >= 3` -> `"kassera"`
Returnera ett JSON-objekt med nycklarna `"antal_underkanda"` (heltal) och `"beslut"` (`"godkand"`, `"omsortering"` eller `"kassera"`).
"""


class ProduktionskvalitetTolerans(TypedEnvironment):
    id = "produktionskvalitet_tolerans"
    abstention = True

    def generate(self, rng):
        inspector = sample_persona(rng, split=self._split, ssyk_prefix=("311", "814", "722"))
        part_name = rng.choice(["Axelstapp M12", "Flänshylsa 40mm", "Lagerhus typ B", "Ventilbricka RF", "Distansring 25mm"])

        # Represent mm in hundredths (0.01 mm) for exact integer comparison
        nom_h = rng.choice([1200, 1850, 2500, 3200, 4000, 5000])
        tol_h = rng.choice([5, 8, 10, 12, 15])
        n_samples = rng.randint(8, 12)

        target_fails = rng.choices([0, 1, 2, 3, 4], weights=[3, 2, 2, 2, 1])[0]
        fail_indices = set(rng.sample(range(n_samples), k=target_fails))

        measurements = []
        actual_fails = 0
        for i in range(n_samples):
            if i in fail_indices:
                delta = rng.choice([-1, 1]) * (tol_h + rng.randint(1, 8))
                actual_fails += 1
            else:
                delta = rng.randint(-tol_h, tol_h)
            val = nom_h + delta
            measurements.append(val)

        if actual_fails == 0:
            decision = "godkand"
        elif actual_fails <= 2:
            decision = "omsortering"
        else:
            decision = "kassera"

        def fmt_mm(h: int) -> str:
            return f"{h // 100},{h % 100:02d} mm"

        missing = rng.random() < 0.12
        rows = [f"| #{i + 1} | {fmt_mm(v)} |" for i, v in enumerate(measurements)]

        prompt = (
            f"Du arbetar som kvalitetstekniker ({inspector.name}) vid en verkstad i {inspector.kommun} ({inspector.lan}).\n"
            f"Komponent: **{part_name}**\n"
            f"- Nominellt mått: {fmt_mm(nom_h)}\n"
            f"- Tillåten tolerans: {'saknas på ritningsunderlaget' if missing else f'±{fmt_mm(tol_h)}'}\n\n"
            "| Prov | Uppmätt mått |\n|---|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + QA_RULES
        )

        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"antal_underkanda": actual_fails, "beslut": decision}}
        )
        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "3119",
                "isced_f": "0715",
                "persona_uuids": [inspector.uuid],
                "samples": n_samples,
                "fails": actual_fails,
                "unanswerable": missing,
            },
        )


def create():
    return ProduktionskvalitetTolerans()
