"""Skolpeng och årsbudget för svensk grundskola (SSYK 1412, ISCED-F 0111).

Grounded in `task_catalogue` blueprint `1412-02` (Rektorer, nivå 2, 91 SCB personas:
"Upprätta och följa upp skolans budget och resursfördelning i enlighet med kommunens
riktlinjer") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

SKOL_RULES = """Regler för skolbudget (kommunal grundskola):
1. `total_intakt` = `(antal_elever_lag × skolpeng_lag) + (antal_elever_hog × skolpeng_hog) + strukturtillagg`.
2. `total_kostnad` = `personalkostnad + lokalkostnad + skolmaltider_och_laromedel`.
3. `resultat` = `total_intakt - total_kostnad` (negativt belopp = underskott).
Returnera ett JSON-objekt med nycklarna `"total_intakt"` och `"resultat"` (belopp i kronor).
"""


class RektorSkolpengBudget(TypedEnvironment):
    id = "rektor_skolpeng_budget"
    abstention = True

    def generate(self, rng):
        principal = sample_persona(rng, split=self._split, ssyk_prefix=("141", "234"))
        n_low = rng.randint(120, 260)
        n_high = rng.randint(80, 200)
        p_low = rng.choice([98000, 104000, 110000]) * 100
        p_high = rng.choice([112000, 118000, 125000]) * 100
        struct = rng.randint(6, 25) * 10000000

        tot_rev = n_low * p_low + n_high * p_high + struct
        staff_cost = tot_rev * rng.randint(62, 72) // 100
        rent_cost = tot_rev * rng.randint(14, 20) // 100
        other_cost = tot_rev * rng.randint(10, 16) // 100
        res = tot_rev - (staff_cost + rent_cost + other_cost)

        missing = rng.random() < 0.12
        omitted = rng.choice(["struct", "rent"]) if missing else None

        prompt = (
            f"Du arbetar som rektor ({principal.name}) i {principal.kommun} ({principal.lan}) och sammanställer "
            "årsbudgeten för din grundskola.\n\n"
            f"- Elever åk F–6: {n_low} st × skolpeng {fmt.money(p_low)}/elev\n"
            f"- Elever åk 7–9: {n_high} st × skolpeng {fmt.money(p_high)}/elev\n"
            f"- Socioekonomiskt strukturtillägg: {'ej beslutat av nämnden' if omitted == 'struct' else fmt.money(struct)}\n"
            f"- Personalkostnader: {fmt.money(staff_cost)}\n"
            f"- Lokalkostnader: {'internhyra saknas' if omitted == 'rent' else fmt.money(rent_cost)}\n"
            f"- Skolmåltider och läromedel: {fmt.money(other_cost)}\n\n"
            + SKOL_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"total_intakt": {"money": tot_rev}, "resultat": {"money": res}}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "1412", "isced_f": "0111", "task_catalogue_id": "1412-02",
             "persona_uuids": [principal.uuid], "unanswerable": missing},
        )


def create():
    return RektorSkolpengBudget()
