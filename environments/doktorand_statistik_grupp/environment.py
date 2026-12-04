"""Deskriptiv statistik och gruppjämförelse i forskningsstudie (SSYK 2314, ISCED-F 0111).

Grounded in `task_catalogue` blueprint `2314-02` (Doktorander, 100 SCB personas:
"Analyserar insamlad data med hjälp av statistiska eller kvalitativa metoder")
+ `naiss-se/swedish-personas-v3`.
Computes group mean (rounded to 1 decimal), exact median (1 decimal), and mean difference
(`intervention - kontroll`, 1 decimal) from raw integer observations.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona
from svrl.kontoret.world import round_half_up

STAT_RULES = """Regler för deskriptiv analys (svensk forskningsstudie):
1. `medelvarde_intervention` = aritmetiskt medelvärde av interventionsgruppen, avrundat till 1 decimal med punkt (0,05 uppåt).
2. `median_intervention` = medianen av interventionsgruppen (anges med 1 decimal och punkt, t.ex. `"24.0"`).
3. `skillnad_medelvarde` = `medelvarde_intervention - medelvarde_kontroll` (räknat på de avrundade medelvärdena med 1 decimal, t.ex. `"3.4"` eller `"-1.2"`).
Returnera ett JSON-objekt med nycklarna `"medelvarde_intervention"`, `"median_intervention"` och `"skillnad_medelvarde"` (strängar med 1 decimal).
"""


class DoktorandStatistikGrupp(TypedEnvironment):
    id = "doktorand_statistik_grupp"
    abstention = True

    def generate(self, rng):
        phd = sample_persona(rng, split=self._split, ssyk_prefix=("231", "212"))
        n = rng.choice([5, 7])  # odd -> median is exact middle element
        interv = [rng.randint(15, 45) for _ in range(n)]
        ctrl = [rng.randint(12, 42) for _ in range(n)]

        m_i_x10 = round_half_up(sum(interv) * 10, n)
        m_c_x10 = round_half_up(sum(ctrl) * 10, n)
        med_i = sorted(interv)[n // 2]
        diff_x10 = m_i_x10 - m_c_x10

        missing = rng.random() < 0.12
        ctrl_str = "bortfall – kontrollgruppens data saknas" if missing else ", ".join(str(x) for x in ctrl)

        prompt = (
            f"Du arbetar som doktorand ({phd.name}) vid ett svenskt universitet i {phd.kommun} ({phd.lan}) "
            "och sammanställer deskriptiv statistik för en randomiserad pilotstudie.\n\n"
            f"- Interventionsgrupp (n = {n}): {', '.join(str(x) for x in interv)}\n"
            f"- Kontrollgrupp (n = {n}): {ctrl_str}\n\n"
            + STAT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {
                "type": "mapping",
                "value": {
                    "medelvarde_intervention": f"{m_i_x10 / 10:.1f}",
                    "median_intervention": f"{med_i:.1f}",
                    "skillnad_medelvarde": f"{diff_x10 / 10:.1f}",
                },
            }
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2314", "isced_f": "0111", "task_catalogue_id": "2314-02",
             "persona_uuids": [phd.uuid], "unanswerable": missing},
        )


def create():
    return DoktorandStatistikGrupp()
