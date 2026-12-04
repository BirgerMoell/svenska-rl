"""Bygglovsprövning mot detaljplan (SSYK 2164, ISCED-F 0731).

Inspired by `RenaissanceLabsEU/practice` (`zoning-check`) and grounded in
`naiss-se/swedish-personas-v3`.
Evaluates a Swedish building permit application (nybyggnad / tillbyggnad) against
municipal *detaljplan* constraints: max BYA (% of lot area), max nockhöjd, min distance
to property boundary (4.5 m unless neighbor consent is provided), and prickmark
(ej byggbar mark). ~12% omit a required measurement -> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

BYGGLOV_RULES = """Regler för planenlighetsprövning (detaljplan):
1. `byggnadsarea`: total byggnadsarea (befintlig + ny/tillbyggd BYA) får högst uppgå till tillåten procentandel av tomtarean (avrundas ej uppåt; måste vara <= tomtarea × max_bya_procent / 100).
2. `nockhojd`: föreslagen nockhöjd får högst vara lika med detaljplanens max nockhöjd.
3. `tomtgrans`: avstånd till tomtgräns måste vara minst 4,5 m, OM INTE skriftligt grannmedgivande finns (med grannmedgivande godkänns avstånd >= 1,5 m).
4. `prickmark`: byggnaden får inte placeras på prickmark (mark som inte får förses med byggnad).
- Om samtliga 4 krav är uppfyllda: `"beslut": "beviljas"` och `"avvikelse": "ingen"`.
- Om ett eller flera krav bryts: `"beslut": "avslas"` och `"avvikelse"` ska ange de brutna kravkoderna i bokstavsordning, separerade med kommatecken och mellanslag (t.ex. `"byggnadsarea, nockhojd"`).
"""


class BygglovDetaljplan(TypedEnvironment):
    id = "bygglov_detaljplan"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("216", "242", "311"))
        applicant = sample_persona(rng, split=self._split, min_age=25, exclude_uuids={officer.uuid})

        lot_area = rng.choice([600, 750, 800, 900, 1000, 1200])
        max_bya_pct = rng.choice([15, 20, 25])
        max_bya_m2 = lot_area * max_bya_pct / 100.0
        existing_bya = rng.choice([0, 95, 110, 125, 140])
        max_nock = rng.choice([6.5, 7.0, 7.5, 8.0, 8.5])

        # Decide whether compliant or non-compliant with 1-2 violations
        compliant = rng.random() < 0.45
        violations = set()
        if not compliant:
            n_viol = rng.choices([1, 2], weights=[7, 3])[0]
            violations = set(rng.sample(["byggnadsarea", "nockhojd", "tomtgrans", "prickmark"], k=n_viol))

        if "byggnadsarea" in violations:
            proposed_new = int(max_bya_m2 - existing_bya) + rng.randint(5, 35)
        else:
            avail = max(20, int(max_bya_m2 - existing_bya))
            proposed_new = rng.randint(max(15, avail - 45), avail)

        if "nockhojd" in violations:
            proposed_nock = round(max_nock + rng.choice([0.2, 0.4, 0.8, 1.2]), 1)
        else:
            proposed_nock = round(max_nock - rng.choice([0.0, 0.2, 0.5, 1.0]), 1)

        neighbor_consent = rng.random() < 0.35
        if "tomtgrans" in violations:
            if neighbor_consent:
                dist = round(rng.choice([0.8, 1.0, 1.2]), 1)
            else:
                dist = round(rng.choice([2.5, 3.2, 4.0, 4.4]), 1)
        else:
            if neighbor_consent:
                dist = round(rng.choice([1.8, 2.5, 3.5, 5.0]), 1)
            else:
                dist = round(rng.choice([4.5, 5.0, 6.2, 8.0]), 1)

        on_prickmark = "prickmark" in violations

        missing = rng.random() < 0.12
        omitted = rng.choice(["lot", "nock", "dist"]) if missing else None

        prompt = (
            f"Du arbetar som bygglovshandläggare ({officer.name}) i {applicant.kommun} ({applicant.lan}).\n"
            f"Sökande: {applicant.name} ansöker om bygglov för {'tillbyggnad' if existing_bya else 'nybyggnad'} "
            f"på fastighet i {applicant.kommun}.\n\n"
            "Detaljplanens bestämmelser:\n"
            f"- Tomtarea: {'saknas i ritning' if omitted == 'lot' else f'{lot_area} m²'}\n"
            f"- Största tillåtna byggnadsarea (BYA): {max_bya_pct} % av tomtarean\n"
            f"- Högsta tillåtna nockhöjd: {max_nock:.1f} m\n\n"
            "Föreslagen åtgärd:\n"
            f"- Befintlig byggnadsarea på tomten: {existing_bya} m²\n"
            f"- Ny/tillbyggd byggnadsarea: {proposed_new} m²\n"
            f"- Föreslagen nockhöjd: {'ej angiven på fasadritning' if omitted == 'nock' else f'{proposed_nock:.1f} m'}\n"
            f"- Minsta avstånd till tomtgräns: {'ej måttsatt på situationsplan' if omitted == 'dist' else f'{dist:.1f} m'}\n"
            f"- Skriftligt grannmedgivande: {'ja' if neighbor_consent else 'nej'}\n"
            f"- Berör prickmark: {'ja' if on_prickmark else 'nej'}\n\n"
            + BYGGLOV_RULES
            + '\nReturnera ett JSON-objekt med nycklarna `"beslut"` (`"beviljas"` eller `"avslas"`) '
            'och `"avvikelse"`.'
        )

        if missing:
            spec = {"type": "abstain"}
        elif not violations:
            spec = {"type": "mapping", "value": {"beslut": "beviljas", "avvikelse": "ingen"}}
        else:
            spec = {"type": "mapping", "value": {"beslut": "avslas", "avvikelse": ", ".join(sorted(violations))}}

        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2164",
                "isced_f": "0731",
                "persona_uuids": [officer.uuid, applicant.uuid],
                "violations": sorted(violations),
                "unanswerable": missing,
            },
        )


def create():
    return BygglovDetaljplan()
