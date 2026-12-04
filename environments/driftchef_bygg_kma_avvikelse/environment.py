"""KMA-uppföljning och prognosavvikelse i byggprojekt (SSYK 1362, ISCED-F 0413).

Grounded in `task_catalogue` blueprint `1362-02` (Driftchefer inom bygg,
anläggning och gruva: "Följa upp ekonomi, arbetsmiljöavvikelser och säkerhetsstopp
i pågående byggentreprenader") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

KMA_RULES = """Styrregler för byggentreprenad (KMA & ekonomi):
1. `prognosavvikelse_pct = round(100 × (slutprognos_tkr - budget_tkr) / budget_tkr, 1)` (positivt värde = kostnadsöverskridning).
2. `atgard` (sträng):
   - `"skyddsstopp_omedelbart"` om antalet öppna allvarliga arbetsmiljöavvikelser (`allvarliga_am_avvikelser`) >= 1.
   - `"eskalerad_ekonomistyrning"` om `allvarliga_am_avvikelser == 0` OCH `prognosavvikelse_pct > 5.0`.
   - `"normal_uppfoljning"` om `allvarliga_am_avvikelser == 0` OCH `prognosavvikelse_pct <= 5.0`.
Returnera ett JSON-objekt med nycklarna `"prognosavvikelse_pct"` (tal) och `"atgard"` (sträng).
"""


class DriftchefByggKmaAvvikelse(TypedEnvironment):
    id = "driftchef_bygg_kma_avvikelse"
    abstention = True

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, ssyk_prefix=("136", "312", "214"))
        proj = f"ENT-{rng.randint(100, 999)}"
        budget = rng.randrange(4000, 35000, 500)
        factor = rng.choice([0.94, 0.98, 1.02, 1.04, 1.07, 1.11, 1.16])
        forecast = round(budget * factor)
        severe_am = rng.choice([0, 0, 0, 1, 2])

        var_pct = round(100.0 * (forecast - budget) / budget, 1)
        if severe_am >= 1:
            action = "skyddsstopp_omedelbart"
        elif var_pct > 5.0:
            action = "eskalerad_ekonomistyrning"
        else:
            action = "normal_uppfoljning"

        missing = rng.random() < 0.12
        omitted = rng.choice(["forecast", "am"]) if missing else None

        prompt = (
            f"Du arbetar som driftchef inom bygg och anläggning ({mgr.name}) i {mgr.kommun} ({mgr.lan}) "
            f"och gör månadsgenomgång för entreprenad {proj}.\n\n"
            f"- Fastställd projektbudget: {budget} tkr\n"
            f"- Uppdaterad slutkostnadsprognos: {'saknas i kalkylsystemet' if omitted == 'forecast' else f'{forecast} tkr'}\n"
            f"- Öppna allvarliga arbetsmiljöavvikelser (fallrisk/rasrisk): {'skyddsrondsprotokoll saknas' if omitted == 'am' else f'{severe_am} st'}\n\n"
            + KMA_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"prognosavvikelse_pct": var_pct, "atgard": action}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1362", "isced_f": "0413", "task_catalogue_id": "1362-02",
             "persona_uuids": [mgr.uuid], "unanswerable": missing},
        )


def create():
    return DriftchefByggKmaAvvikelse()
