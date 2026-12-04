"""Avgiftsberäkning och maxtaxa i svensk äldreomsorg (SSYK 2663, ISCED-F 0923).

Grounded in `task_catalogue` blueprint `2663-03` (Biståndsbedömare m.fl., 54 SCB personas:
"Dokumenterar utredningsprocessen och bedömningen i det sociala verksamhetssystemet")
+ `naiss-se/swedish-personas-v3`.
Applies Swedish *Socialtjänstlagen 8 kap.* maxtaxa: computes *avgiftsutrymme*
(`nettoinkomst - bostadskostnad - minimibelopp`) and caps monthly home-care fee at
`min(maxtaxa, avgiftsutrymme)` (or 0 if avgiftsutrymme <= 0).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

MAXTAXA_RULES = """Regler för hemtjänstavgift och maxtaxa (Socialtjänstlagen 8 kap.):
1. `avgiftsutrymme` = `nettoinkomst_per_manad - bostadskostnad - forbehallsbelopp` (kan bli negativt; om `<= 0` blir hemtjänstavgiften `0,00 kr`).
2. Kommunens avgift (`manadsavgift`) = `min(maxtaxa, max(0, avgiftsutrymme))`.
Returnera ett JSON-objekt med nycklarna `"avgiftsutrymme"` och `"manadsavgift"` (belopp i kronor).
"""


class BistandsbedomareHemtjanstAvgift(TypedEnvironment):
    id = "bistandsbedomare_hemtjanst_avgift"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("266", "242"))
        senior = sample_persona(rng, split=self._split, min_age=72, exclude_uuids={officer.uuid})

        min_amount = 706200   # 7 062,00 kr förbehållsbelopp ensamstående
        maxtaxa = 257500      # 2 575,00 kr/mån
        rent = rng.randint(45, 95) * 10000
        # Vary pension + bostadstillägg so we get 0, partial, and capped maxtaxa cases
        net_income = rent + min_amount + rng.choice([-120000, -40000, 65000, 145000, 210000, 380000, 620000])

        space = net_income - rent - min_amount
        fee = min(maxtaxa, max(0, space))

        missing = rng.random() < 0.12
        omitted = rng.choice(["income", "rent"]) if missing else None

        prompt = (
            f"Du arbetar som biståndsbedömare/avgiftshandläggare ({officer.name}) i {senior.kommun} ({senior.lan}) "
            f"och beräknar hemtjänstavgift för {senior.name}, {senior.age} år.\n\n"
            f"- Nettoinkomst per månad (pension efter skatt + bostadstillägg): "
            f"{'inkomstförfrågan ej inkommen' if omitted == 'income' else fmt.money(net_income)}\n"
            f"- Bostadskostnad per månad: {'hyresavi saknas' if omitted == 'rent' else fmt.money(rent)}\n"
            f"- Lagstadgat förbehållsbelopp (minimibelopp): {fmt.money(min_amount)}\n"
            f"- Nationell maxtaxa för hemtjänst: {fmt.money(maxtaxa)}\n\n"
            + MAXTAXA_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"avgiftsutrymme": {"money": space}, "manadsavgift": {"money": fee}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2663", "isced_f": "0923", "task_catalogue_id": "2663-03",
             "persona_uuids": [officer.uuid, senior.uuid], "unanswerable": missing},
        )


def create():
    return BistandsbedomareHemtjanstAvgift()
