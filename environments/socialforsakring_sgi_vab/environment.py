"""Beräkning av VAB-ersättning utifrån SGI och tak (SSYK 3353, ISCED-F 0421).

Grounded in `task_catalogue` blueprint `3353-01` (Socialförsäkringshandläggare, 85 SCB
personas: "Granska inkomstrapporter och ansökningshandlingar från försäkrade")
+ `naiss-se/swedish-personas-v3`.
Computes Swedish *tillfällig föräldrapenning (VAB)*: caps SGI at 7.5 *prisbasbelopp*
(441 000 kr), applies `80% × 0.97` factor, divides by 260 working days (rounded half-up to
whole kronor per day), and multiplies by VAB days.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

VAB_RULES = """Regler för tillfällig föräldrapenning / VAB (Försäkringskassan):
1. `tak_sgi` = `min(arsinkomst, sgi_tak)` (där `sgi_tak` anges i ärendet, t.ex. 7,5 prisbasbelopp = 441 000,00 kr).
2. `dagsersattning` (i hela kronor, 0,50 kr uppåt) = `(tak_sgi × 0,97 × 0,80) / 260`.
3. `total_ersattning` = `dagsersattning × antal_vab_dagar` (brutto före skatt).
Returnera ett JSON-objekt med nycklarna `"dagsersattning"` och `"total_ersattning"` (belopp i kronor).
"""


class SocialforsakringSgiVab(TypedEnvironment):
    id = "socialforsakring_sgi_vab"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("335", "242"))
        parent = sample_persona(rng, split=self._split, min_age=24, max_age=52, exclude_uuids={officer.uuid})

        sgi_cap_kr = 441000
        income_kr = rng.choice([280000, 320000, 360000, 400000, 430000, 480000, 560000, 650000])
        vab_days = rng.randint(1, 8)

        capped_kr = min(income_kr, sgi_cap_kr)
        # (capped_kr * 97 * 80) / (10000 * 260) = (capped_kr * 776) / 260000
        daily_kr = round_half_up(capped_kr * 776, 260000)
        total_kr = daily_kr * vab_days

        missing = rng.random() < 0.12
        omitted = rng.choice(["income", "days"]) if missing else None

        prompt = (
            f"Du arbetar som socialförsäkringshandläggare ({officer.name}) på Försäkringskassan i {officer.kommun} "
            f"och handlägger en VAB-ansökan för {parent.name} ({parent.kommun}).\n\n"
            f"- Fastställd årsinkomst (före tak): {'inkomstuppgift saknas' if omitted == 'income' else fmt.money(income_kr * 100)}\n"
            f"- Gällande SGI-tak för VAB (`sgi_tak`): {fmt.money(sgi_cap_kr * 100)}\n"
            f"- Antal hela VAB-dagar i ansökan: {'antal dagar saknas' if omitted == 'days' else f'{vab_days} dagar'}\n\n"
            + VAB_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"dagsersattning": {"money": daily_kr * 100}, "total_ersattning": {"money": total_kr * 100}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3353", "isced_f": "0421", "task_catalogue_id": "3353-01",
             "persona_uuids": [officer.uuid, parent.uuid], "unanswerable": missing},
        )


def create():
    return SocialforsakringSgiVab()
