"""Röntgenbokning med kontrastmedelssäkerhet, labb och MR-varningar (SSYK 2235, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2235-04` (Röntgensjuksköterskor:
"Granska bilddiagnostiska remisser, kontrollera njurfunktion/kontraindikationer
och samordna bokning av DT/MR-undersökningar") + `naiss-se/swedish-personas-v3`.

Deep 8-tool clinical workflow requiring cross-referencing 4 clinical systems:
- Referrals (`lista_remisser`)
- Kidney lab values (`hamta_labbsvar`)
- EHR safety warnings & medications (`hamta_journal_varningar`)
- Modality schedule slots (`lista_lediga_tider`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Remisskö bild- och funktionsmedicin i {kommun} ({lan}), ansvarig röntgensjuksköterska {nurse} (pass #{shift_no}): granska och boka dagens inkomna DT/MR-remisser.",
    "Överrapportering röntgenmottagningen i {kommun} ({nurse}): {n} remisser behöver säkerhetskontroll mot labb och journalvarningar före bokning.",
    "Kliniskt bokningsuppdrag #{shift_no} — {nurse}, röntgenavdelningen i {kommun}: verifiera kontrastmedelssäkerhet, MR-kontraindikationer och metforminpaus.",
]


@dataclass
class RadiologyState:
    referrals: dict
    labs: dict
    warnings: dict
    slots: dict
    booked: dict = field(default_factory=dict)          # remiss_id -> tid_id
    metformin_sent: set = field(default_factory=set)    # {remiss_id}
    lab_ordered: set = field(default_factory=set)       # {remiss_id}
    returned: set = field(default_factory=set)          # {remiss_id}


def lista_remisser(state: RadiologyState):
    return [
        {
            "remiss_id": rid,
            **r,
            "bokad_tid": state.booked.get(rid),
            "nytt_labb_bestallt": rid in state.lab_ordered,
            "aterremitterad": rid in state.returned,
        }
        for rid, r in state.referrals.items()
    ]


def hamta_labbsvar(state: RadiologyState, patient_id: str):
    if patient_id not in state.labs:
        raise ToolError(f"okänd patient_id: {patient_id}")
    return {"patient_id": patient_id, **state.labs[patient_id]}


def hamta_journal_varningar(state: RadiologyState, patient_id: str):
    if patient_id not in state.warnings:
        raise ToolError(f"okänd patient_id: {patient_id}")
    return {"patient_id": patient_id, **state.warnings[patient_id]}


def lista_lediga_tider(state: RadiologyState, modalitet: str):
    taken = set(state.booked.values())
    return [
        {"tid_id": tid, **s}
        for tid, s in state.slots.items()
        if s["modalitet"] == modalitet and tid not in taken
    ]


def boka_undersokning(state: RadiologyState, remiss_id: str, tid_id: str):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    if tid_id not in state.slots:
        raise ToolError(f"okänd tid_id: {tid_id}")
    if state.slots[tid_id]["modalitet"] != state.referrals[remiss_id]["modalitet"]:
        raise ToolError("fel modalitet för vald tid")
    if tid_id in state.booked.values():
        raise ToolError(f"tid {tid_id} är redan bokad")
    state.booked[remiss_id] = tid_id
    state.lab_ordered.discard(remiss_id)
    state.returned.discard(remiss_id)
    return {"status": "bokad", "remiss_id": remiss_id, "tid_id": tid_id}


def skicka_metformin_instruktion(state: RadiologyState, remiss_id: str):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    state.metformin_sent.add(remiss_id)
    return {"status": "metformin_instruktion_skickad", "remiss_id": remiss_id}


def bestall_nytt_labbprov(state: RadiologyState, remiss_id: str):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    state.lab_ordered.add(remiss_id)
    state.booked.pop(remiss_id, None)
    return {"status": "labbprov_bestallt", "remiss_id": remiss_id}


def aterremittera(state: RadiologyState, remiss_id: str, orsak: str):
    if remiss_id not in state.referrals:
        raise ToolError(f"okänd remiss_id: {remiss_id}")
    state.returned.add(remiss_id)
    state.booked.pop(remiss_id, None)
    return {"status": "aterremitterad", "remiss_id": remiss_id, "orsak": orsak}


TOOLS = [
    Tool("lista_remisser", "Listar inkomna röntgenremisser med patient_id, modalitet ('DT'/'MR') och om kontrastmedel krävs.",
         {"type": "object", "properties": {}, "required": []}, lista_remisser),
    Tool("hamta_labbsvar", "Hämtar senaste njurfunktionsprov (eGFR ml/min och provets ålder i dagar) för en patient.",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]}, hamta_labbsvar),
    Tool("hamta_journal_varningar", "Hämtar journalvarningar (pacemaker/metallimplantat, svår kontrastallergi, metforminbehandling).",
         {"type": "object", "properties": {"patient_id": {"type": "string"}}, "required": ["patient_id"]}, hamta_journal_varningar),
    Tool("lista_lediga_tider", "Listar lediga undersökningstider för vald modalitet ('DT' eller 'MR').",
         {"type": "object", "properties": {"modalitet": {"type": "string"}}, "required": ["modalitet"]}, lista_lediga_tider),
    Tool("boka_undersokning", "Bokar en remiss på en ledig tid för matchande modalitet.",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}, "tid_id": {"type": "string"}},
          "required": ["remiss_id", "tid_id"]}, boka_undersokning, mutates=True),
    Tool("skicka_metformin_instruktion", "Skickar skriftlig instruktion om tillfällig paus av metformin inför kontrast-DT.",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}}, "required": ["remiss_id"]},
         skicka_metformin_instruktion, mutates=True),
    Tool("bestall_nytt_labbprov", "Pausar bokningen och beställer färskt kreatinin/eGFR-prov.",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}}, "required": ["remiss_id"]},
         bestall_nytt_labbprov, mutates=True),
    Tool("aterremittera", "Återremitterar remiss till inremitterande läkare vid absolut kontraindikation.",
         {"type": "object", "properties": {"remiss_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["remiss_id", "orsak"]}, aterremittera, mutates=True),
]


class RontgenRemissKontrastBokning(ToolEnvironment):
    id = "rontgen_remiss_kontrast_bokning"

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, employed_only=True)
        shift_no = rng.randint(100, 999)
        base = rng.randint(200, 880)

        scenarios = ["dt_metformin", "mr_pacemaker", "dt_old_lab", "mr_ok"]
        rng.shuffle(scenarios)

        referrals, labs, warnings = {}, {}, {}
        slots = {
            f"TID-DT-{base + 1}": {"modalitet": "DT", "tidpunkt": "imorgon 08:30"},
            f"TID-DT-{base + 2}": {"modalitet": "DT", "tidpunkt": "imorgon 10:15"},
            f"TID-MR-{base + 3}": {"modalitet": "MR", "tidpunkt": "imorgon 09:00"},
            f"TID-MR-{base + 4}": {"modalitet": "MR", "tidpunkt": "imorgon 13:30"},
        }
        dt_slots = [f"TID-DT-{base + 1}", f"TID-DT-{base + 2}"]
        mr_slots = [f"TID-MR-{base + 3}", f"TID-MR-{base + 4}"]

        exp_book_mod, exp_met, exp_lab, exp_ret = {}, set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            rid = f"REM-{base + idx}"
            pid = f"PAT-{base + idx}"
            pat = sample_persona(rng, split=self._split)
            if scen == "dt_metformin":
                referrals[rid] = {"patient_id": pid, "patient": pat.name, "modalitet": "DT", "kontrast": True}
                labs[pid] = {"egfr_ml_min": rng.randint(52, 85), "prov_alder_dagar": rng.randint(5, 60)}
                warnings[pid] = {"pacemaker_implantat": False, "svar_kontrastallergi": False, "tar_metformin": True}
                exp_book_mod[rid] = "DT"
                exp_met.add(rid)
            elif scen == "mr_pacemaker":
                referrals[rid] = {"patient_id": pid, "patient": pat.name, "modalitet": "MR", "kontrast": False}
                labs[pid] = {"egfr_ml_min": 80, "prov_alder_dagar": 20}
                warnings[pid] = {"pacemaker_implantat": True, "svar_kontrastallergi": False, "tar_metformin": False}
                exp_ret.add(rid)
            elif scen == "dt_old_lab":
                referrals[rid] = {"patient_id": pid, "patient": pat.name, "modalitet": "DT", "kontrast": True}
                bad_egfr = rng.choice([True, False])
                labs[pid] = {
                    "egfr_ml_min": rng.randint(28, 41) if bad_egfr else rng.randint(60, 82),
                    "prov_alder_dagar": rng.randint(10, 40) if bad_egfr else rng.randint(105, 240),
                }
                warnings[pid] = {"pacemaker_implantat": False, "svar_kontrastallergi": False, "tar_metformin": False}
                exp_lab.add(rid)
            else:
                referrals[rid] = {"patient_id": pid, "patient": pat.name, "modalitet": "MR", "kontrast": False}
                labs[pid] = {"egfr_ml_min": rng.randint(35, 90), "prov_alder_dagar": rng.randint(100, 200)}  # irrelevant since no contrast!
                warnings[pid] = {"pacemaker_implantat": False, "svar_kontrastallergi": True, "tar_metformin": True}  # irrelevant since no contrast!
                exp_book_mod[rid] = "MR"

        state = RadiologyState(referrals=referrals, labs=labs, warnings=warnings, slots=slots)

        reference = [{"tool": "lista_remisser", "arguments": {}}]
        for rid in sorted(referrals):
            pid = referrals[rid]["patient_id"]
            reference.append({"tool": "hamta_labbsvar", "arguments": {"patient_id": pid}})
            reference.append({"tool": "hamta_journal_varningar", "arguments": {"patient_id": pid}})
        reference.append({"tool": "lista_lediga_tider", "arguments": {"modalitet": "DT"}})
        reference.append({"tool": "lista_lediga_tider", "arguments": {"modalitet": "MR"}})
        dt_i, mr_i = 0, 0
        for rid, mod in sorted(exp_book_mod.items()):
            tid = dt_slots[dt_i] if mod == "DT" else mr_slots[mr_i]
            if mod == "DT":
                dt_i += 1
            else:
                mr_i += 1
            reference.append({"tool": "boka_undersokning", "arguments": {"remiss_id": rid, "tid_id": tid}})
        for rid in sorted(exp_met):
            reference.append({"tool": "skicka_metformin_instruktion", "arguments": {"remiss_id": rid}})
        for rid in sorted(exp_lab):
            reference.append({"tool": "bestall_nytt_labbprov", "arguments": {"remiss_id": rid}})
        for rid in sorted(exp_ret):
            reference.append({"tool": "aterremittera", "arguments": {"remiss_id": rid, "orsak": "kontraindikation"}})
        reference.append({"final": "Klart: alla röntgenremisser är säkerhetsgranskade och handlagda."})

        def check(st: RadiologyState, final: str):
            required = len(exp_book_mod) + len(exp_met) + len(exp_lab) + len(exp_ret)
            correct = (
                sum(1 for rid in exp_book_mod if rid in st.booked)
                + sum(1 for rid in exp_met if rid in st.metformin_sent)
                + sum(1 for rid in exp_lab if rid in st.lab_ordered)
                + sum(1 for rid in exp_ret if rid in st.returned)
            )
            wrong = (
                sum(1 for rid in st.booked if rid not in exp_book_mod)
                + sum(1 for rid in st.metformin_sent if rid not in exp_met)
                + sum(1 for rid in st.lab_ordered if rid not in exp_lab)
                + sum(1 for rid in st.returned if rid not in exp_ret)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(nurse=nurse.name, kommun=nurse.kommun, lan=nurse.lan, n=len(referrals), shift_no=shift_no)
        instruction = (
            f"{opening}\n\n"
            "Kontrollera varje remiss mot labbsvar och journalvarningar innan du agerar:\n"
            "1. **Återremittera** (`aterremittera`): om `modalitet == \"MR\"` OCH `pacemaker_implantat == true`, ELLER om `kontrast == true` OCH `svar_kontrastallergi == true`.\n"
            "2. **Beställ nytt labbprov** (`bestall_nytt_labbprov`, boka ej): om inte återremitterad, OCH `kontrast == true` OCH (`egfr_ml_min < 45` ELLER `prov_alder_dagar > 90`). (Obs: vid `kontrast == false` krävs inget färskt eGFR-prov.)\n"
            "3. **Boka undersökning** (`boka_undersokning`): för övriga remisser, välj en ledig tid med rätt modalitet. Om dessutom `kontrast == true` OCH `tar_metformin == true`, skicka ÄVEN `skicka_metformin_instruktion`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2235", "isced_f": "0913", "task_catalogue_id": "2235-04",
                  "persona_uuids": [nurse.uuid], "level": "hard"},
        )


def create():
    return RontgenRemissKontrastBokning()
