"""Barinventering, spritsvinn och serveringskontroll (SSYK 5132, ISCED-F 1013).

Grounded in `task_catalogue` blueprint `5132-08` (Bartendrar: "Inventera barlager,
följa upp svinn mot kassaförsäljning och säkerställa ansvarsfull alkoholservering
enligt alkohollagen") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

SPIRITS = ["svensk gin", "ljus rom", "single malt whisky", "vodka", "aperitif-bitter"]

BAR_RULES = """Inventeringsregler för bar (centiliter):
1. `forbrukad_cl = ingaende_lager_cl + inleverans_cl - utgaende_lager_cl`.
2. `svinn_cl = forbrukad_cl - sald_cl` (positivt värde = oförklarat svinn, negativt = överskott).
3. `svinn_pct = round(100 × svinn_cl / forbrukad_cl, 1)` (om `forbrukad_cl > 0`, annars `0.0`).
4. `utredning_kravs` (bool): `true` om `svinn_pct > 4.0`, annars `false`.
Returnera ett JSON-objekt med nycklarna `"svinn_cl"` (heltal), `"svinn_pct"` (tal) och `"utredning_kravs"` (bool).
"""


class BartenderAlkohollagSvinn(TypedEnvironment):
    id = "bartender_alkohollag_svinn"
    abstention = True

    def generate(self, rng):
        bartender = sample_persona(rng, split=self._split, ssyk_prefix=("513", "512"))
        spirit = rng.choice(SPIRITS)
        opening = rng.randrange(200, 1200, 10)
        delivery = rng.choice([0, 70, 140, 210, 280])
        used = rng.randrange(120, min(900, opening + delivery - 40), 10)
        closing = opening + delivery - used
        waste_delta = rng.choice([-4, 0, 2, 6, 12, 22, 36, 54])
        sold = max(0, used - waste_delta)

        waste_cl = used - sold
        waste_pct = round(100.0 * waste_cl / used, 1) if used > 0 else 0.0
        investigate = waste_pct > 4.0

        missing = rng.random() < 0.12
        omitted = rng.choice(["closing", "sold"]) if missing else None

        prompt = (
            f"Du arbetar som bartender ({bartender.name}) i {bartender.kommun} ({bartender.lan}) "
            f"och gör veckoinventering av {spirit} mot kassasystemet.\n\n"
            f"- Ingående lager (måndag): {opening} cl\n"
            f"- Inleveranser under veckan: {delivery} cl\n"
            f"- Utgående lager (söndag): {'ej vägt/mätt' if omitted == 'closing' else f'{closing} cl'}\n"
            f"- Registrerad försäljning i kassan: {'kassarapport saknas' if omitted == 'sold' else f'{sold} cl'}\n\n"
            + BAR_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"svinn_cl": waste_cl, "svinn_pct": waste_pct, "utredning_kravs": investigate}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "5132", "isced_f": "1013", "task_catalogue_id": "5132-08",
             "persona_uuids": [bartender.uuid], "unanswerable": missing},
        )


def create():
    return BartenderAlkohollagSvinn()
