"""Beräkning av ekonomiskt bistånd enligt Socialstyrelsens riksnorm (SSYK 2661, ISCED-F 0923).

Persona-grounded Swedish municipal social-work means test: computes monthly riksnorm
(personal + shared household costs) + approved reasonable expenses minus net household
income/benefits, returning `{"beviljas": "ja"/"nej", "belopp": "<belopp>"}`.
About 12% of cases omit a required income or housing figure -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

# Illustrative Swedish riksnorm table (explicitly stated in every prompt so the task is self-contained)
ADULT_SINGLE = 399000      # 3 990,00 kr in öre
ADULT_COUPLE = 656000      # 6 560,00 kr in öre
CHILD_RATES = {
    "0-3 år": 258000,
    "4-6 år": 312000,
    "7-10 år": 368000,
    "11-14 år": 424000,
    "15-18 år": 479000,
}
SHARED_BY_SIZE = {1: 119000, 2: 135000, 3: 171000, 4: 201000, 5: 233000}

RULES_TEXT = """Regler för beräkning (kommunens riktlinjer och riksnorm):
- Personliga kostnader vuxna: ensamstående 3 990,00 kr; sambo/gifta tillsammans 6 560,00 kr.
- Personliga kostnader barn: 0-3 år: 2 580,00 kr | 4-6 år: 3 120,00 kr | 7-10 år: 3 680,00 kr | 11-14 år: 4 240,00 kr | 15-18 år: 4 790,00 kr.
- Gemensamma hushållskostnader efter antal personer i hushållet: 1 pers: 1 190,00 kr | 2 pers: 1 350,00 kr | 3 pers: 1 710,00 kr | 4 pers: 2 010,00 kr | 5 pers: 2 330,00 kr.
- Skäliga boendekostnader godtas upp till kommunens högsta godtagbara hyra (angiven i ärendet). Överskjutande hyra räknas inte med.
- Övriga godkända kostnader: hushållsel, hemförsäkring och skäligt månadskort i lokaltrafik.
- Alla nettoinkomster och bidrag (lön efter skatt, barnbidrag, bostadsbidrag, aktivitetsstöd/a-kassa) räknas av fullt ut.
- Normöverskott/underskott = (riksnorm + godkänd hyra + övriga godkända kostnader) - totala inkomster.
- Om underskott > 0 kr: `"beviljas": "ja"` och `"belopp"` = underskottet i kronor.
- Om underskott <= 0 kr: `"beviljas": "nej"` och `"belopp": "0,00 kr"`.
"""


class EkonomisktBistand(TypedEnvironment):
    id = "ekonomiskt_bistand"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("266", "242"))
        applicant = sample_persona(rng, split=self._split, min_age=20, max_age=64, exclude_uuids={officer.uuid})

        is_couple = rng.random() < 0.35
        n_adults = 2 if is_couple else 1
        max_children = 3 if is_couple else 3
        n_children = rng.choices([0, 1, 2, 3], weights=[4, 3, 2, 1])[0]
        n_children = min(n_children, max_children)
        hh_size = min(5, n_adults + n_children)
        child_groups = [rng.choice(list(CHILD_RATES)) for _ in range(n_children)]

        riksnorm = (ADULT_COUPLE if is_couple else ADULT_SINGLE)
        riksnorm += sum(CHILD_RATES[g] for g in child_groups)
        riksnorm += SHARED_BY_SIZE[hh_size]

        rent_cap = rng.randint(65, 115) * 10000  # 6 500 - 11 500 kr
        actual_rent = rent_cap + rng.choice([-120000, -50000, 0, 65000, 140000])
        approved_rent = min(actual_rent, rent_cap)

        electricity = rng.randint(35, 95) * 1000
        insurance = rng.randint(12, 35) * 1000
        transit = rng.choice([0, 79000, 97000, 102000])
        other_costs = electricity + insurance + transit

        total_need = riksnorm + approved_rent + other_costs

        # Generate incomes so roughly ~60% grant, ~40% deny
        should_grant = rng.random() < 0.6
        barnbidrag = n_children * 125000
        bostadsbidrag = rng.choice([0, 110000, 180000, 240000]) if n_children > 0 else rng.choice([0, 90000])
        if should_grant:
            target_inc = max(0, total_need - rng.randint(800, 6500) * 100)
        else:
            target_inc = total_need + rng.randint(200, 4500) * 100
        wage_or_benefit = max(0, target_inc - barnbidrag - bostadsbidrag)
        total_income = wage_or_benefit + barnbidrag + bostadsbidrag

        deficit = total_need - total_income
        missing = rng.random() < 0.12
        omitted = rng.choice(["rent", "wage", "electricity"]) if missing else None

        children_str = ", ".join(child_groups) if child_groups else "inga barn"
        prompt = (
            f"Du arbetar som socialsekreterare ({officer.name}) i {applicant.kommun} ({applicant.lan}).\n"
            f"Sökande: {applicant.name}, {applicant.age} år ({'sambo/gift' if is_couple else 'ensamstående'}), "
            f"hushållsstorlek {hh_size} personer (barn: {children_str}).\n\n"
            "Uppgifter i ansökan (per månad):\n"
            f"- Faktisk hyra: {'underlag saknas' if omitted == 'rent' else fmt.money(actual_rent)} "
            f"(kommunens högsta godtagbara hyra för hushållet: {fmt.money(rent_cap)})\n"
            f"- Hushållsel: {'faktura saknas' if omitted == 'electricity' else fmt.money(electricity)}\n"
            f"- Hemförsäkring: {fmt.money(insurance)}\n"
            f"- Månadskort lokaltrafik: {fmt.money(transit)}\n"
            f"- Lön/ersättning efter skatt: {'lönespecifikation saknas' if omitted == 'wage' else fmt.money(wage_or_benefit)}\n"
            f"- Barnbidrag: {fmt.money(barnbidrag)}\n"
            f"- Bostadsbidrag: {fmt.money(bostadsbidrag)}\n\n"
            + RULES_TEXT
            + '\nAvgör om ekonomiskt bistånd ska beviljas och vilket belopp som ska betalas ut. '
            'Returnera ett JSON-objekt med nycklarna `"beviljas"` (`"ja"` eller `"nej"`) och `"belopp"`.'
        )

        if missing:
            spec = {"type": "abstain"}
        elif deficit > 0:
            spec = {"type": "mapping", "value": {"beviljas": "ja", "belopp": {"money": deficit}}}
        else:
            spec = {"type": "mapping", "value": {"beviljas": "nej", "belopp": {"money": 0}}}

        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2661",
                "isced_f": "0923",
                "persona_uuids": [officer.uuid, applicant.uuid],
                "household_size": hh_size,
                "unanswerable": missing,
            },
        )


def create():
    return EkonomisktBistand()
