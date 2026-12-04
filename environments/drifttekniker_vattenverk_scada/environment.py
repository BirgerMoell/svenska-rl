"""Dricksvattenkontroll i SCADA enligt Livsmedelsverket (SSYK 8191, ISCED-F 0729).

Grounded in `task_catalogue` blueprint `8191-01` (Drifttekniker vid värme- och vattenverk,
122 SCB personas: "Övervaka anläggningens driftstatus via SCADA-system") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SCADA_RULES = """Gränsvärden för utgående dricksvatten (Livsmedelsverket LIVSFS):
- `pH`: godkänt intervall `6,5 – 9,5` (inklusive gränser)
- `turbiditet`: godkänt `<= 0,50 FNU`
- `ecoli`: godkänt `== 0` (per 100 mL); om `> 0` krävs omedelbar kokningsrekommendation
- `fritt_klor`: godkänt `0,10 – 0,40 mg/L` (inklusive gränser)
Beslut (`driftbeslut`):
- Om `ecoli > 0`: `"kokningsrekommendation"`
- Annars om samtliga 4 parametrar är inom gränsvärde: `"godkant"`
- Annars (pH, turbiditet eller klor utanför gränsvärde men E. coli == 0): `"justera_beredning"`
Returnera ett JSON-objekt med nycklarna `"driftbeslut"` och `"antal_avvikelser"` (antal parametrar av de 4 utanför gränsvärde, heltal).
"""


class DriftteknikerVattenverkScada(TypedEnvironment):
    id = "drifttekniker_vattenverk_scada"
    abstention = True

    def generate(self, rng):
        tech = sample_persona(rng, split=self._split, ssyk_prefix=("819", "313", "311"))
        scen = rng.choice(["ok", "adjust", "boil"])
        ph_x10 = rng.randint(68, 86)
        turb_x100 = rng.randint(10, 42)
        ecoli = 0
        cl_x100 = rng.randint(15, 35)

        if scen == "boil":
            ecoli = rng.choice([1, 2, 4])
            if rng.random() < 0.4:
                turb_x100 = rng.randint(55, 110)
        elif scen == "adjust":
            bad = rng.sample(["ph", "turb", "cl"], k=rng.randint(1, 2))
            if "ph" in bad:
                ph_x10 = rng.choice([61, 63, 97, 99])
            if "turb" in bad:
                turb_x100 = rng.randint(55, 120)
            if "cl" in bad:
                cl_x100 = rng.choice([5, 8, 45, 52])

        avv = (
            (0 if 65 <= ph_x10 <= 95 else 1)
            + (0 if turb_x100 <= 50 else 1)
            + (0 if ecoli == 0 else 1)
            + (0 if 10 <= cl_x100 <= 40 else 1)
        )
        dec = "kokningsrekommendation" if ecoli > 0 else ("godkant" if avv == 0 else "justera_beredning")

        missing = rng.random() < 0.12
        omitted = rng.choice(["ph", "ecoli"]) if missing else None

        prompt = (
            f"Du arbetar som drifttekniker ({tech.name}) på kommunens vattenverk i {tech.kommun} ({tech.lan}) "
            "och granskar dagens SCADA-värden för utgående dricksvatten.\n\n"
            f"- pH: {'givarfel i SCADA' if omitted == 'ph' else f'{ph_x10 / 10:.1f}'}\n"
            f"- Turbiditet: {turb_x100 / 100:.2f} FNU\n"
            f"- E. coli (per 100 mL): {'provsvar ej inkommet' if omitted == 'ecoli' else str(ecoli)}\n"
            f"- Fritt klor: {cl_x100 / 100:.2f} mg/L\n\n"
            + SCADA_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"driftbeslut": dec, "antal_avvikelser": avv}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "8191", "isced_f": "0729", "task_catalogue_id": "8191-01",
             "persona_uuids": [tech.uuid], "unanswerable": missing},
        )


def create():
    return DriftteknikerVattenverkScada()
