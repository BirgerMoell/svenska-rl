"""Examination och kursbetyg i svensk högskola (SSYK 2312, ISCED-F 0111).

Grounded in `task_catalogue` blueprint `2312-02` (Universitets- och högskolelektorer,
109 SCB personas: "Utforma kursplaner, examensmål och kursmål för högskoleutbildningar")
+ `naiss-se/swedish-personas-v3`.
Computes total earned *högskolepoäng* (`intjanade_hp`, in tenths rendered as `"7.5"`,
`"15.0"` etc.) and final course grade (`"U"`, `"G"`, `"VG"`) across course modules
(only passed modules earn hp; course grade is `U` if any module is `U`, `VG` if all passed
and VG-weighted hp share >= 50%, else `G`).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

UNI_RULES = """Regler för kursbetyg (svensk högskola/universitet):
1. En delkurs/modul ger sina högskolepoäng (`hp`) ENDAST om den är godkänd (`G` eller `VG`), inte vid `U`.
2. `intjanade_hp` = summan av `hp` för alla godkända moduler (anges som sträng med 1 decimal och punkt, t.ex. `"7.5"` eller `"15.0"`).
3. Slutbetyg på hela kursen (`kursbetyg`):
   - Om minst en modul har `U`: `"U"` (ej hel kurs avklarad).
   - Annars om summan av `hp` för moduler med `VG` är **minst hälften** (`>= 50 %`) av kursens totala `hp`: `"VG"`.
   - Annars: `"G"`.
Returnera ett JSON-objekt med nycklarna `"intjanade_hp"` och `"kursbetyg"` (`"U"`, `"G"` eller `"VG"`).
"""

MODULES_SETS = [
    [("Tentamen", 75), ("Laborationer", 45), ("Projektarbete", 30)],
    [("Skriftlig salstentamen", 60), ("Seminarieserie", 15), ("Hemtenta", 75)],
    [("Teoridel", 45), ("Verksamhetsförlagd utbildning (VFU)", 75), ("Reflektionsrapport", 30)],
]


class UniversitetHpExamination(TypedEnvironment):
    id = "universitet_hp_examination"
    abstention = True

    def generate(self, rng):
        lec = sample_persona(rng, split=self._split, ssyk_prefix=("231", "233"))
        student = sample_persona(rng, split=self._split, min_age=19, max_age=35, exclude_uuids={lec.uuid})
        mods = rng.choice(MODULES_SETS)  # hp in tenths (e.g. 75 = 7.5 hp)

        grades = [rng.choices(["U", "G", "VG"], weights=[2, 4, 4])[0] for _ in mods]
        tot_hp_t = sum(hp for _, hp in mods)
        earned_t = sum(hp for (_, hp), g in zip(mods, grades) if g != "U")
        vg_t = sum(hp for (_, hp), g in zip(mods, grades) if g == "VG")

        if any(g == "U" for g in grades):
            course_grade = "U"
        elif vg_t * 2 >= tot_hp_t:
            course_grade = "VG"
        else:
            course_grade = "G"

        missing = rng.random() < 0.12
        omitted = rng.randrange(len(mods)) if missing else None

        rows = [
            f"| {name} | {hp / 10:.1f} hp | {'ej inrapporterat i Ladok' if i == omitted else g} |"
            for i, ((name, hp), g) in enumerate(zip(mods, grades))
        ]
        prompt = (
            f"Du arbetar som universitetslektor ({lec.name}) i {lec.kommun} ({lec.lan}) och rapporterar "
            f"slutbetyg i Ladok för studenten {student.name} (kursomfattning {tot_hp_t / 10:.1f} hp).\n\n"
            "| Modul | Omfattning | Resultat |\n|---|---:|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + UNI_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"intjanade_hp": f"{earned_t / 10:.1f}", "kursbetyg": course_grade}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2312", "isced_f": "0111", "task_catalogue_id": "2312-02",
             "persona_uuids": [lec.uuid, student.uuid], "unanswerable": missing},
        )


def create():
    return UniversitetHpExamination()
