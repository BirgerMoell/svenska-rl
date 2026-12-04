"""Hygien- och besökstidsplanering i hemtjänst (SSYK 5330, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `5330-05` (Vårdbiträden: "Planera och
genomföra morgonhjälp, hygien och tvättinsatser enligt biståndsbeslut och
tidsschema") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

VISIT_RULES = """Planeringsregler för vårdbiträde (morgonpass i hemtjänst):
1. `total_tid_min = antal_duschbesok × 35 + antal_morgonhjalp × 20 + antal_tvattbesok × 25 + forflyttningstid_min`.
2. `overtid_min = max(0, total_tid_min - passtid_min)`.
3. `status` (sträng):
   - `"ryms_i_pass"` om `overtid_min == 0`
   - `"omfordela_besok"` om `overtid_min > 0`
Returnera ett JSON-objekt med nycklarna `"total_tid_min"` (heltal), `"overtid_min"` (heltal) och `"status"` (sträng).
"""


class VardbitradeHygienTvattSchema(TypedEnvironment):
    id = "vardbitrade_hygien_tvatt_schema"
    abstention = True

    def generate(self, rng):
        aide = sample_persona(rng, split=self._split, ssyk_prefix=("533", "532"))
        shift_min = rng.choice([240, 270, 300, 330])
        showers = rng.randint(1, 5)
        mornings = rng.randint(2, 7)
        laundry = rng.randint(1, 4)
        travel = rng.randint(25, 75)

        total = showers * 35 + mornings * 20 + laundry * 25 + travel
        overtime = max(0, total - shift_min)
        status = "ryms_i_pass" if overtime == 0 else "omfordela_besok"

        missing = rng.random() < 0.12
        omitted = rng.choice(["travel", "shift"]) if missing else None

        prompt = (
            f"Du arbetar som vårdbiträde ({aide.name}) i hemtjänsten i {aide.kommun} ({aide.lan}) "
            "och stämmer av dagens morgonslinga.\n\n"
            f"- Tillgänglig arbetstid på morgonpasset: {'saknas i schemat' if omitted == 'shift' else f'{shift_min} minuter'}\n"
            f"- Duschbesök (35 min/st): {showers} st\n"
            f"- Morgonhjälp & frukost (20 min/st): {mornings} st\n"
            f"- Tvätt- och städinsats (25 min/st): {laundry} st\n"
            f"- Sammanlagd förflyttningstid mellan brukare: {'ej beräknad' if omitted == 'travel' else f'{travel} minuter'}\n\n"
            + VISIT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_tid_min": total, "overtid_min": overtime, "status": status}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5330", "isced_f": "0913", "task_catalogue_id": "5330-05",
             "persona_uuids": [aide.uuid], "unanswerable": missing},
        )


def create():
    return VardbitradeHygienTvattSchema()
