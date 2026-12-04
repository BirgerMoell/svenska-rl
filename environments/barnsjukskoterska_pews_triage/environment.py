"""PEWS-bedömning på svensk barnavdelning (SSYK 2232, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2232-02` (Barnsjuksköterskor, 49 SCB personas:
"Dokumenterar patientmöten, observationer och utförda åtgärder i patientjournalen")
+ `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

PEWS_RULES = """Regler för PEWS (Pediatric Early Warning Score – svensk barnsjukvård):
- Summera poängen för Andning (0–3), Cirkulation (0–3) och Beteende (0–3), plus `+2 p` om kontinuerlig inhalation pågår (`inhalation == "ja"`).
- Åtgärdsnivå (`atgard`):
  - `pews_poang >= 5` ELLER någon enskild delparameter == `3`: `"tillkalla_jourlakare"`
  - Annars `pews_poang 3–4`: `"oka_overvakning_30min"`
  - Annars `pews_poang 0–2`: `"rutinkontroll"`
Returnera ett JSON-objekt med nycklarna `"pews_poang"` (heltal) och `"atgard"`.
"""


class BarnsjukskoterskaPewsTriage(TypedEnvironment):
    id = "barnsjukskoterska_pews_triage"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("223", "222"))
        age_yr = rng.randint(1, 12)
        resp = rng.randint(0, 3)
        circ = rng.randint(0, 3)
        beh = rng.randint(0, 3)
        inhal = rng.random() < 0.25

        total = resp + circ + beh + (2 if inhal else 0)
        if total >= 5 or max(resp, circ, beh) == 3:
            act = "tillkalla_jourlakare"
        elif total >= 3:
            act = "oka_overvakning_30min"
        else:
            act = "rutinkontroll"

        missing = rng.random() < 0.12
        omitted = rng.choice(["resp", "circ", "beh"]) if missing else None

        prompt = (
            f"Du arbetar som barnsjuksköterska ({nurse.name}) på barnavdelningen i {nurse.kommun} ({nurse.lan}) "
            f"och gör en PEWS-skattning på ett barn ({age_yr} år).\n\n"
            f"- Andning: {'ej bedömd' if omitted == 'resp' else f'{resp} p'}\n"
            f"- Cirkulation: {'ej bedömd' if omitted == 'circ' else f'{circ} p'}\n"
            f"- Beteende / medvetande: {'ej bedömd' if omitted == 'beh' else f'{beh} p'}\n"
            f"- Kontinuerlig inhalation (`inhalation`): `{'ja' if inhal else 'nej'}`\n\n"
            + PEWS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"pews_poang": total, "atgard": act}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2232", "isced_f": "0913", "task_catalogue_id": "2232-02",
             "persona_uuids": [nurse.uuid], "unanswerable": missing},
        )


def create():
    return BarnsjukskoterskaPewsTriage()
