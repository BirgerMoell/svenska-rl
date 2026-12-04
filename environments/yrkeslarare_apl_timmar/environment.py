"""APL-timmar och närvarokrav på svenskt yrkesprogram (SSYK 2320, ISCED-F 0114).

Grounded in `task_catalogue` blueprint `2320-06` (Lärare i yrkesämnen, 85 SCB personas:
"Dokumentera närvaro och elevresultat i skolans administrativa system") + `naiss-se/swedish-personas-v3`.
Reconciles completed APL (*arbetsplatsförlagt lärande*) hours across placements against
the Swedish Gymnasieförordningen 15-week (525 h) minimum requirement.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

APL_RULES = """Regler för APL på gymnasialt yrkesprogram (Skolverket):
1. `genomforda_timmar` = summan av `narvarotimmar` över samtliga APL-perioder (sjuk- och frånvarotimmar räknas INTE som genomförd APL).
2. Kravet för fullgjord APL är minst **525 timmar** (15 veckor × 35 h).
3. `kvar_att_ta_igen` = `max(0, 525 - genomforda_timmar)` (heltal timmar).
4. `godkand_apl`: `"ja"` om `genomforda_timmar >= 525`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"genomforda_timmar"` (heltal), `"kvar_att_ta_igen"` (heltal) och `"godkand_apl"` (`"ja"` eller `"nej"`).
"""


class YrkeslarareAplTimmar(TypedEnvironment):
    id = "yrkeslarare_apl_timmar"
    abstention = True

    def generate(self, rng):
        teacher = sample_persona(rng, split=self._split, ssyk_prefix=("232", "233"))
        student = sample_persona(rng, split=self._split, exclude_uuids={teacher.uuid})

        periods = [
            ("APL 1 (Åk 1)", rng.randint(120, 175), rng.randint(0, 25)),
            ("APL 2 (Åk 2)", rng.randint(140, 210), rng.randint(0, 30)),
            ("APL 3 (Åk 3)", rng.randint(160, 220), rng.randint(0, 35)),
        ]
        tot_done = sum(p[1] for p in periods)
        rem = max(0, 525 - tot_done)
        ok = "ja" if tot_done >= 525 else "nej"

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(periods)) if missing else None

        rows = [
            f"| {name} | {'intyg från handledare saknas' if i == omitted else f'{done} h'} | {abs_h} h |"
            for i, (name, done, abs_h) in enumerate(periods)
        ]
        prog = rng.choice(["El- och energiprogrammet", "Bygg- och anläggningsprogrammet", "Vård- och omsorgsprogrammet", "Fordons- och transportprogrammet"])
        prompt = (
            f"Du arbetar som yrkeslärare ({teacher.name}) på **{prog}** i {teacher.kommun} ({teacher.lan}) "
            f"och kontrollerar fullgjord APL för eleven {student.name}.\n\n"
            "| Period | Genomförda närvarotimmar | Frånvarotimmar |\n|---|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + APL_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"genomforda_timmar": tot_done, "kvar_att_ta_igen": rem, "godkand_apl": ok}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2320", "isced_f": "0114", "task_catalogue_id": "2320-06",
             "persona_uuids": [teacher.uuid, student.uuid], "unanswerable": missing},
        )


def create():
    return YrkeslarareAplTimmar()
