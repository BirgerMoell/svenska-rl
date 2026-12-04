"""ESD-kontroll och kretskortsbatch i elektronikmontering (SSYK 8212, ISCED-F 0729).

Grounded in `task_catalogue` blueprint `8212-08` (Montörer av elektrisk och elektronisk
utrustning, 84 SCB personas: "Utföra kvalitets- och ESD-kontroll samt dokumentera
avvikelser per produktionsbatch") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

BOARDS = [
    "styrkort för värmepump",
    "sensormodul för industrimätare",
    "kraftelektronikkort för laddbox",
    "kommunikationskort för fjärrvärmecentral",
    "styrenhet för ventilationsaggregat",
]

ESD_RULES = """Kvalitets- och ESD-regler (elektronikmontering):
1. `kassationsandel_pct` = `(felaktiga_kort / batch_storlek) × 100`, avrundat till 2 decimaler.
2. ESD-skyddet är godkänt om uppmätt handledsbandsmotstånd ligger inom intervallet `0.75` till `35.0` MΩ (inklusive gränsvärdena).
3. `batch_beslut` (sträng):
   - `"sparra"` om ESD-skyddet INTE är godkänt ELLER om `kassationsandel_pct > 2.5`.
   - `"omarbeta"` om ESD-skyddet är godkänt OCH `1.0 < kassationsandel_pct <= 2.5`.
   - `"frislapp"` om ESD-skyddet är godkänt OCH `kassationsandel_pct <= 1.0`.
Returnera ett JSON-objekt med nycklarna `"kassationsandel_pct"` (tal) och `"batch_beslut"` (sträng).
"""


class ElektronikmontorEsdBatch(TypedEnvironment):
    id = "elektronikmontor_esd_batch"
    abstention = True

    def generate(self, rng):
        assembler = sample_persona(rng, split=self._split, ssyk_prefix=("821", "742", "311"))
        board = rng.choice(BOARDS)
        batch_id = f"PCB-{rng.randint(1000, 9999)}"
        batch_size = rng.choice([200, 250, 400, 500, 800, 1000])
        defects = rng.randint(0, int(batch_size * 0.04))
        esd_mohm = rng.choice([0.35, 0.55, 0.9, 1.8, 4.5, 12.0, 28.5, 34.0, 38.5, 45.0])

        scrap_pct = round(100.0 * defects / batch_size, 2)
        esd_ok = 0.75 <= esd_mohm <= 35.0
        if (not esd_ok) or scrap_pct > 2.5:
            decision = "sparra"
        elif scrap_pct > 1.0:
            decision = "omarbeta"
        else:
            decision = "frislapp"

        missing = rng.random() < 0.12
        omitted = rng.choice(["esd", "defects"]) if missing else None

        prompt = (
            f"Du arbetar som elektronikmontör ({assembler.name}) i {assembler.kommun} ({assembler.lan}) "
            f"och gör slutkontroll på batch {batch_id} ({board}).\n\n"
            f"- Batchstorlek: {batch_size} st kretskort\n"
            f"- Antal kort med felaktig lödning vid AOI-kontroll: {'saknas i loggen' if omitted == 'defects' else f'{defects} st'}\n"
            f"- Uppmätt motstånd i ESD-handledsband: {'mätvärde saknas' if omitted == 'esd' else f'{esd_mohm} MΩ'}\n\n"
            + ESD_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"kassationsandel_pct": scrap_pct, "batch_beslut": decision}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "8212", "isced_f": "0729", "task_catalogue_id": "8212-08",
             "persona_uuids": [assembler.uuid], "unanswerable": missing},
        )


def create():
    return ElektronikmontorEsdBatch()
