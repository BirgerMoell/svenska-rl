"""Veterinärklinik: läkemedelsordination, odlingskrav och tävlingskarens (SSYK 2250, ISCED-F 0841).

Grounded in `task_catalogue` blueprint `2250-05` (Veterinärer: "Dokumentera
patientbesök, ordinera läkemedel efter kroppsvikt och följa svenska
antibiotikariktlinjer samt tävlingskarens") + `naiss-se/swedish-personas-v3`.

Deep 7-tool clinical workflow requiring cross-referencing 4 veterinary tables:
- Clinic visits (`lista_besok`)
- Animal EHR (`hamta_djurjournal`)
- Drug registry (`hamta_lakemedel`)
- Lab culture status (`hamta_odlingsstatus`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Kliniklista djursjukhuset i {kommun} ({lan}), tjänstgörande veterinär {vet} (pass #{pass_no}): slutför ordinationer, bakterieodlingar och karensregistrering för dagens {n} besök.",
    "Journalöverlämning djurkliniken i {kommun} ({vet}): granska djurjournaler, läkemedelsregistret och odlingsstatus innan recept utfärdas.",
    "Dagens behandlingskö #{pass_no} — veterinär {vet}, {kommun}: beräkna viktbaserad dos, respektera antibiotikapolicy och registrera eventuell tävlingskarens.",
]

ANIMAL_NAMES = ["Bamse", "Smulan", "Nisse", "Freja", "Skutt", "Blixten", "Luna", "Storm"]


@dataclass
class VetState:
    visits: dict
    records: dict
    drugs: dict
    cultures: dict
    prescribed: dict = field(default_factory=dict)     # besok_id -> (substans, dos_mg)
    withdrawal: dict = field(default_factory=dict)     # djur_id -> karens_dagar
    culture_ordered: set = field(default_factory=set)  # {besok_id}


def lista_besok(state: VetState):
    return [
        {
            "besok_id": vid,
            **v,
            "ordinerat": state.prescribed.get(vid),
            "odling_bestalld": vid in state.culture_ordered,
        }
        for vid, v in state.visits.items()
    ]


def hamta_djurjournal(state: VetState, djur_id: str):
    if djur_id not in state.records:
        raise ToolError(f"okänd djur_id: {djur_id}")
    return {"djur_id": djur_id, **state.records[djur_id]}


def hamta_lakemedel(state: VetState, substans: str):
    if substans not in state.drugs:
        raise ToolError(f"okänd substans: {substans}")
    return {"substans": substans, **state.drugs[substans]}


def hamta_odlingsstatus(state: VetState, djur_id: str):
    if djur_id not in state.cultures:
        raise ToolError(f"okänd djur_id: {djur_id}")
    return {"djur_id": djur_id, **state.cultures[djur_id]}


def ordinera_lakemedel(state: VetState, besok_id: str, substans: str, dos_mg: float):
    if besok_id not in state.visits:
        raise ToolError(f"okänd besok_id: {besok_id}")
    if substans not in state.drugs:
        raise ToolError(f"okänd substans: {substans}")
    if dos_mg <= 0:
        raise ToolError("dos_mg måste vara positivt")
    state.prescribed[besok_id] = (substans, round(float(dos_mg), 1))
    state.culture_ordered.discard(besok_id)
    return {"status": "ordinerat", "besok_id": besok_id, "substans": substans, "dos_mg": round(float(dos_mg), 1)}


def registrera_tavlingskarens(state: VetState, djur_id: str, karens_dagar: int):
    if djur_id not in state.records:
        raise ToolError(f"okänd djur_id: {djur_id}")
    if karens_dagar <= 0:
        raise ToolError("karens_dagar måste vara positivt")
    state.withdrawal[djur_id] = int(karens_dagar)
    return {"status": "karens_registrerad", "djur_id": djur_id, "karens_dagar": int(karens_dagar)}


def bestall_odling(state: VetState, besok_id: str):
    if besok_id not in state.visits:
        raise ToolError(f"okänd besok_id: {besok_id}")
    state.culture_ordered.add(besok_id)
    state.prescribed.pop(besok_id, None)
    return {"status": "odling_bestalld", "besok_id": besok_id}


TOOLS = [
    Tool("lista_besok", "Listar dagens klinikbesök med djur_id, djurslag, kroppsvikt (kg) och föreslagen substans + reservsubstans.",
         {"type": "object", "properties": {}, "required": []}, lista_besok),
    Tool("hamta_djurjournal", "Hämtar djurets journal: kända läkemedelsallergier, njursvikt och om djuret är en registrerad tävlingshäst.",
         {"type": "object", "properties": {"djur_id": {"type": "string"}}, "required": ["djur_id"]}, hamta_djurjournal),
    Tool("hamta_lakemedel", "Hämtar dos (mg/kg), njurkontraindikation, krav på bakterieodling samt tävlingskarens (dagar) för en substans.",
         {"type": "object", "properties": {"substans": {"type": "string"}}, "required": ["substans"]}, hamta_lakemedel),
    Tool("hamta_odlingsstatus", "Kontrollerar om godkänd bakterieodling och resistensbestämning finns för djuret.",
         {"type": "object", "properties": {"djur_id": {"type": "string"}}, "required": ["djur_id"]}, hamta_odlingsstatus),
    Tool("ordinera_lakemedel", "Ordinerar vald substans med exakt beräknad dos i mg (`round(vikt_kg * dos_mg_per_kg, 1)`).",
         {"type": "object", "properties": {"besok_id": {"type": "string"}, "substans": {"type": "string"}, "dos_mg": {"type": "number"}},
          "required": ["besok_id", "substans", "dos_mg"]}, ordinera_lakemedel, mutates=True),
    Tool("registrera_tavlingskarens", "Registrerar tävlingskarens i dagar för tävlingshäst som fått karensbelagt läkemedel.",
         {"type": "object", "properties": {"djur_id": {"type": "string"}, "karens_dagar": {"type": "integer"}},
          "required": ["djur_id", "karens_dagar"]}, registrera_tavlingskarens, mutates=True),
    Tool("bestall_odling", "Avvaktar ordination och beställer bakterieodling när substansen kräver odling som saknas.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}}, "required": ["besok_id"]},
         bestall_odling, mutates=True),
]


class VeterinarKlinikReceptProv(ToolEnvironment):
    id = "veterinar_klinik_recept_prov"

    def generate(self, rng):
        vet = sample_persona(rng, split=self._split, employed_only=True)
        pass_no = rng.randint(100, 999)
        base = rng.randint(200, 880)

        drugs = {
            "meloxikam": {"dos_mg_per_kg": 0.2, "ej_vid_njursvikt": True, "kraver_odling": False, "karens_dagar": 14},
            "gabapentin": {"dos_mg_per_kg": 10.0, "ej_vid_njursvikt": False, "kraver_odling": False, "karens_dagar": 0},
            "enrofloxacin": {"dos_mg_per_kg": 5.0, "ej_vid_njursvikt": False, "kraver_odling": True, "karens_dagar": 28},
            "amoxicillin": {"dos_mg_per_kg": 12.5, "ej_vid_njursvikt": False, "kraver_odling": False, "karens_dagar": 14},
        }

        scenarios = ["horse_karens", "kidney_fallback", "need_culture", "culture_ready"]
        rng.shuffle(scenarios)
        anames = rng.sample(ANIMAL_NAMES, len(scenarios))

        visits, records, cultures = {}, {}, {}
        exp_rx, exp_karens, exp_cult = {}, {}, set()

        for idx, (scen, aname) in enumerate(zip(scenarios, anames), 1):
            vid = f"VET-{base + idx}"
            did = f"DJUR-{base + idx}"
            if scen == "horse_karens":
                w = rng.choice([480.0, 520.0, 550.0, 600.0])
                visits[vid] = {"djur_id": did, "namn": aname, "djurslag": "häst", "vikt_kg": w, "forstahandsval": "meloxikam", "reservval": "gabapentin"}
                records[did] = {"allergier": [], "njursvikt": False, "tavlingshast": True}
                cultures[did] = {"odling_klar": False}
                exp_rx[vid] = ("meloxikam", round(w * 0.2, 1))
                exp_karens[did] = 14
            elif scen == "kidney_fallback":
                w = rng.choice([4.5, 6.0, 12.0, 18.5, 24.0])
                visits[vid] = {"djur_id": did, "namn": aname, "djurslag": "hund", "vikt_kg": w, "forstahandsval": "meloxikam", "reservval": "gabapentin"}
                records[did] = {"allergier": [], "njursvikt": True, "tavlingshast": False}
                cultures[did] = {"odling_klar": False}
                exp_rx[vid] = ("gabapentin", round(w * 10.0, 1))
            elif scen == "need_culture":
                w = rng.choice([8.0, 14.0, 22.0, 30.0])
                visits[vid] = {"djur_id": did, "namn": aname, "djurslag": "hund", "vikt_kg": w, "forstahandsval": "enrofloxacin", "reservval": None}
                records[did] = {"allergier": [], "njursvikt": False, "tavlingshast": False}
                cultures[did] = {"odling_klar": False}
                exp_cult.add(vid)
            else:
                w = rng.choice([4.0, 5.5, 10.0, 16.0])
                visits[vid] = {"djur_id": did, "namn": aname, "djurslag": "katt", "vikt_kg": w, "forstahandsval": "enrofloxacin", "reservval": "amoxicillin"}
                records[did] = {"allergier": [], "njursvikt": False, "tavlingshast": False}
                cultures[did] = {"odling_klar": True}
                exp_rx[vid] = ("enrofloxacin", round(w * 5.0, 1))

        state = VetState(visits=visits, records=records, drugs=drugs, cultures=cultures)

        reference = [{"tool": "lista_besok", "arguments": {}}]
        for subst in sorted(drugs):
            reference.append({"tool": "hamta_lakemedel", "arguments": {"substans": subst}})
        for vid in sorted(visits):
            did = visits[vid]["djur_id"]
            reference.append({"tool": "hamta_djurjournal", "arguments": {"djur_id": did}})
            reference.append({"tool": "hamta_odlingsstatus", "arguments": {"djur_id": did}})
        for vid, (subst, dos) in sorted(exp_rx.items()):
            reference.append({"tool": "ordinera_lakemedel", "arguments": {"besok_id": vid, "substans": subst, "dos_mg": dos}})
        for did, days in sorted(exp_karens.items()):
            reference.append({"tool": "registrera_tavlingskarens", "arguments": {"djur_id": did, "karens_dagar": days}})
        for vid in sorted(exp_cult):
            reference.append({"tool": "bestall_odling", "arguments": {"besok_id": vid}})
        reference.append({"final": "Klart: alla veterinärbesök har fått korrekt ordination, odling eller tävlingskarens."})

        def check(st: VetState, final: str):
            required = len(exp_rx) + len(exp_karens) + len(exp_cult)
            correct = (
                sum(1 for vid, (s, d) in exp_rx.items() if st.prescribed.get(vid) == (s, d))
                + sum(1 for did, days in exp_karens.items() if st.withdrawal.get(did) == days)
                + sum(1 for vid in exp_cult if vid in st.culture_ordered)
            )
            wrong = (
                sum(1 for vid, val in st.prescribed.items() if exp_rx.get(vid) != val)
                + sum(1 for did, days in st.withdrawal.items() if exp_karens.get(did) != days)
                + sum(1 for vid in st.culture_ordered if vid not in exp_cult)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(vet=vet.name, kommun=vet.kommun, lan=vet.lan, n=len(visits), pass_no=pass_no)
        instruction = (
            f"{opening}\n\n"
            "Följ klinikens läkemedelsrutin för varje besök:\n"
            "1. Kontrollera `forstahandsval` i läkemedelsregistret mot djurets journal (`allergier`, `njursvikt`) och `odling_klar`.\n"
            "2. Om `forstahandsval` är kontraindicerat p.g.a. allergi eller `njursvikt == true` + `ej_vid_njursvikt == true`, byt till `reservval` (om sådant finns).\n"
            "3. Om vald substans har `kraver_odling == true` och `odling_klar == false`, ordinera INTE utan anropa `bestall_odling`.\n"
            "4. Annars anropa `ordinera_lakemedel` med exakt dos `round(vikt_kg × dos_mg_per_kg, 1)`. Om djuret har `tavlingshast == true` och substansen har `karens_dagar > 0`, anropa ÄVEN `registrera_tavlingskarens`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2250", "isced_f": "0841", "task_catalogue_id": "2250-05",
                  "persona_uuids": [vet.uuid], "level": "hard"},
        )


def create():
    return VeterinarKlinikReceptProv()
