"""Autoklavkontroll och sterilgodsfrisläppning på tandklinik (SSYK 5350, ISCED-F 1013).

Grounded in `task_catalogue` blueprint `5350-04` (Tandsköterskor, 129 SCB personas:
"Dokumentera behandlingar och föra patientjournaler") + `naiss-se/swedish-personas-v3`.
Validates 4 autoclave sterilization cycles against Swedish dental-clinic hygiene criteria
(temp >= 134 C, pressure >= 2.0 bar, hold time >= 3 min, chemical indicator == godkand).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

AUTOKLAV_RULES = """Regler för frisläppning av sterilgods (tandvårdens hygienrutin, 134 °C-program):
En autoklavkörning är **godkänd** (`"godkand"`) OM OCH ENDAST OM samtliga 4 parametrar är uppfyllda:
1. Temperatur `>= 134 °C`
2. Tryck `>= 2,0 bar`
3. Hålltid `>= 3 min`
4. Kemisk indikator == `"omslag_ok"`
Om minst en parameter brister ska körningen märkas `"omsterilisera"`.
Returnera ett JSON-objekt som mappar varje körnings-ID (t.ex. `"K-01"`) till `"godkand"` eller `"omsterilisera"`.
"""


class TandskoterskaSterilAutoklav(TypedEnvironment):
    id = "tandskoterska_steril_autoklav"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("535", "226", "532"))
        base = rng.randint(10, 80)
        n_runs = 4
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_runs) if missing else None

        rows, expected = [], {}
        for i in range(n_runs):
            rid = f"K-{base + i:02d}"
            ok_run = rng.random() < 0.55
            temp = rng.choice([134, 135, 136])
            bar_x10 = rng.choice([20, 21, 22])
            hold = rng.choice([3, 4, 5])
            ind = "omslag_ok"
            if not ok_run:
                fail_kind = rng.choice(["temp", "bar", "hold", "ind"])
                if fail_kind == "temp":
                    temp = rng.choice([131, 132, 133])
                elif fail_kind == "bar":
                    bar_x10 = rng.choice([17, 18, 19])
                elif fail_kind == "hold":
                    hold = rng.choice([1, 2])
                else:
                    ind = "ej_omslag"
            expected[rid] = "godkand" if ok_run else "omsterilisera"
            i_str = "indikator saknas" if i == omitted else f"`{ind}`"
            rows.append(f"| {rid} | {temp} °C | {bar_x10 / 10:.1f} bar | {hold} min | {i_str} |")

        prompt = (
            f"Du arbetar som tandsköterska ({nurse.name}) på Folktandvården i {nurse.kommun} ({nurse.lan}) "
            "och kontrollerar dagens autoklavkörningar före frisläppning av instrument.\n\n"
            "| Körning | Temperatur | Tryck | Hålltid | Kemisk indikator |\n|---|---:|---:|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + AUTOKLAV_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5350", "isced_f": "1013", "task_catalogue_id": "5350-04",
             "persona_uuids": [nurse.uuid], "unanswerable": missing},
        )


def create():
    return TandskoterskaSterilAutoklav()
