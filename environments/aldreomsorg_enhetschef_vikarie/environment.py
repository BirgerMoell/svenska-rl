"""Helgbemanning och vikarielönekostnad på äldreboende (SSYK 1532, ISCED-F 0923).

Grounded in `task_catalogue` blueprint `1532-01` (Enhetschefer inom äldreomsorg, 91 SCB
personas: "Planera och schemalägga personalresurser för att säkerställa lagstadgad
bemanning") + `naiss-se/swedish-personas-v3`.
Computes minimum staffing cost for uncovered weekend hours by filling internal pool hours
first (`intern_pool`), then agency staff (`bemanningsforetag`), and checks if total stays
within the unit's monthly substitute budget.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

ALDRE_RULES = """Regler för helgbemanning på kommunalt äldreboende:
1. `obemannade_timmar` = summan av obemannade pass (i timmar) över helgen.
2. Täck alltid först så många timmar som möjligt med **intern vikariepool** (`intern_timmar = min(obemannade_timmar, tillgangliga_pooltimmar)`).
3. Resterande timmar måste köpas in från **bemanningsföretag** (`extern_timmar = obemannade_timmar - intern_timmar`).
4. `totalkostnad` = `(intern_timmar × intern_timkostnad) + (extern_timmar × extern_timkostnad)`.
Returnera ett JSON-objekt med nycklarna `"intern_timmar"` (heltal), `"extern_timmar"` (heltal) och `"totalkostnad"` (belopp i kronor).
"""


class AldreomsorgEnhetschefVikarie(TypedEnvironment):
    id = "aldreomsorg_enhetschef_vikarie"
    abstention = True

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, ssyk_prefix=("153", "152", "532"))
        shifts = [
            ("Lördag dag", rng.choice([8, 16, 24])),
            ("Lördag kväll", rng.choice([8, 14, 16])),
            ("Söndag dag", rng.choice([8, 16, 24])),
            ("Söndag kväll", rng.choice([6, 8, 14])),
        ]
        tot_h = sum(h for _, h in shifts)
        pool_avail = rng.randint(12, tot_h + 10)
        int_rate = rng.choice([29500, 31000, 32500])   # öre/h (inkl. sociala avg + OB)
        ext_rate = rng.choice([54000, 58500, 62000])

        int_h = min(tot_h, pool_avail)
        ext_h = tot_h - int_h
        cost = int_h * int_rate + ext_h * ext_rate

        missing = rng.random() < 0.12
        omitted = rng.choice(["pool", "ext_rate"]) if missing else None

        rows = [f"| {name} | {h} h |" for name, h in shifts]
        prompt = (
            f"Du arbetar som enhetschef på ett äldreboende ({mgr.name}) i {mgr.kommun} ({mgr.lan}) "
            "och täcker helgens sjukluckor till lägsta kostnad.\n\n"
            f"- Tillgängliga timmar i kommunens interna vikariepool: {'ej besked från bemanningsenheten' if omitted == 'pool' else f'{pool_avail} h'}\n"
            f"- Timkostnad intern vikariepool: {fmt.money(int_rate)}/tim\n"
            f"- Timkostnad bemanningsföretag: {'avtalspris saknas' if omitted == 'ext_rate' else fmt.money(ext_rate) + '/tim'}\n\n"
            "| Helgpass | Obemannade timmar |\n|---|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + ALDRE_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"intern_timmar": int_h, "extern_timmar": ext_h, "totalkostnad": {"money": cost}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1532", "isced_f": "0923", "task_catalogue_id": "1532-01",
             "persona_uuids": [mgr.uuid], "unanswerable": missing},
        )


def create():
    return AldreomsorgEnhetschefVikarie()
