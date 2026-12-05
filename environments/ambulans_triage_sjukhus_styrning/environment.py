"""Prehospital sjukhusstyrning, specialistspår och traumaförvarning (SSYK 2226, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2226-04` (Ambulanssjuksköterskor m.fl.:
"Bedöma vitalparametrar, välja rätt mottagande sjukhus utifrån vårdnivå och
beläggning samt skicka förvarning till akutteam") + `naiss-se/swedish-personas-v3`.

Deep 7-tool prehospital workflow requiring cross-referencing 4 sources:
- Active dispatches (`lista_uppdrag`)
- Patient vitals & suspected condition (`hamta_patientstatus`)
- Regional hospital capabilities & diversion status (`lista_sjukhus`)
- Dispatch radio notes (`hamta_radiomeddelanden`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Prehospital lägesbild region {lan} ({kommun}), ledningsansvarig ambulanssjuksköterska {nurse} (pass #{shift_no}): styr {n} pågående ambulansuppdrag till rätt sjukhus och förvarna akutteam vid behov.",
    "RAKEL-överlämning #{shift_no} ({nurse}, {kommun}): kontrollera sjukhusens specialistresurser, avlastningsstatus och radiomeddelanden innan patienterna styrs in.",
    "Ambulansdirigering {kommun} ({nurse}): matcha STEMI-, stroke- och traumapatienter mot öppna specialistspår och hänvisa stabila egenvårdsfall.",
]


@dataclass
class AmbulanceState:
    dispatches: dict
    patients: dict
    hospitals: dict
    radio: list
    routed: dict = field(default_factory=dict)         # uppdrag_id -> sjukhus_id
    prealerted: dict = field(default_factory=dict)     # uppdrag_id -> sjukhus_id
    self_care: set = field(default_factory=set)        # {uppdrag_id}


def lista_uppdrag(state: AmbulanceState):
    return [
        {
            "uppdrag_id": uid,
            **u,
            "styrd_till": state.routed.get(uid),
            "forvarnad": state.prealerted.get(uid),
            "hanvisad_egenvard": uid in state.self_care,
        }
        for uid, u in state.dispatches.items()
    ]


def hamta_patientstatus(state: AmbulanceState, uppdrag_id: str):
    if uppdrag_id not in state.patients:
        raise ToolError(f"okänd uppdrag_id: {uppdrag_id}")
    return {"uppdrag_id": uppdrag_id, **state.patients[uppdrag_id]}


def lista_sjukhus(state: AmbulanceState):
    return [{"sjukhus_id": hid, **h} for hid, h in state.hospitals.items()]


def hamta_radiomeddelanden(state: AmbulanceState):
    return list(state.radio)


def styr_till_sjukhus(state: AmbulanceState, uppdrag_id: str, sjukhus_id: str):
    if uppdrag_id not in state.dispatches:
        raise ToolError(f"okänd uppdrag_id: {uppdrag_id}")
    if sjukhus_id not in state.hospitals:
        raise ToolError(f"okänd sjukhus_id: {sjukhus_id}")
    state.routed[uppdrag_id] = sjukhus_id
    state.self_care.discard(uppdrag_id)
    return {"status": "styrd", "uppdrag_id": uppdrag_id, "sjukhus_id": sjukhus_id}


def forvarna_akutteam(state: AmbulanceState, uppdrag_id: str, sjukhus_id: str):
    if uppdrag_id not in state.dispatches:
        raise ToolError(f"okänd uppdrag_id: {uppdrag_id}")
    if sjukhus_id not in state.hospitals:
        raise ToolError(f"okänd sjukhus_id: {sjukhus_id}")
    state.prealerted[uppdrag_id] = sjukhus_id
    return {"status": "forvarnad", "uppdrag_id": uppdrag_id, "sjukhus_id": sjukhus_id}


def hanvisa_egenvard(state: AmbulanceState, uppdrag_id: str):
    if uppdrag_id not in state.dispatches:
        raise ToolError(f"okänd uppdrag_id: {uppdrag_id}")
    state.self_care.add(uppdrag_id)
    state.routed.pop(uppdrag_id, None)
    state.prealerted.pop(uppdrag_id, None)
    return {"status": "egenvard", "uppdrag_id": uppdrag_id}


TOOLS = [
    Tool("lista_uppdrag", "Listar aktiva ambulansuppdrag med enhetsnummer och anmäld larmorsak.",
         {"type": "object", "properties": {}, "required": []}, lista_uppdrag),
    Tool("hamta_patientstatus", "Hämtar prehospital bedömning: misstänkt tillstånd ('stemi'/'stroke'/'trauma'/'medicin'/'lindrig') och vitalparametrar (RETTS-färg).",
         {"type": "object", "properties": {"uppdrag_id": {"type": "string"}}, "required": ["uppdrag_id"]}, hamta_patientstatus),
    Tool("lista_sjukhus", "Listar regionens sjukhus med specialistresurser (pci_labb, strokeenhet, traumacenter) och om akuten har avlastningsstopp.",
         {"type": "object", "properties": {}, "required": []}, lista_sjukhus),
    Tool("hamta_radiomeddelanden", "Läser aktuella RAKEL-meddelanden från regional sjukvårdsledning (kan ange tillfälligt stängt PCI-labb eller strokeenhet).",
         {"type": "object", "properties": {}, "required": []}, hamta_radiomeddelanden),
    Tool("styr_till_sjukhus", "Styr ambulansuppdraget till valt mottagande sjukhus.",
         {"type": "object", "properties": {"uppdrag_id": {"type": "string"}, "sjukhus_id": {"type": "string"}},
          "required": ["uppdrag_id", "sjukhus_id"]}, styr_till_sjukhus, mutates=True),
    Tool("forvarna_akutteam", "Skickar obligatorisk förvarning till mottagande sjukhus för tidskritiska spår (STEMI, stroke, rött/orange trauma).",
         {"type": "object", "properties": {"uppdrag_id": {"type": "string"}, "sjukhus_id": {"type": "string"}},
          "required": ["uppdrag_id", "sjukhus_id"]}, forvarna_akutteam, mutates=True),
    Tool("hanvisa_egenvard", "Hänvisar stabil patient med grön RETTS och lindrigt tillstånd till egenvård/vårdcentral (ingen ambulanstransport).",
         {"type": "object", "properties": {"uppdrag_id": {"type": "string"}}, "required": ["uppdrag_id"]},
         hanvisa_egenvard, mutates=True),
]


class AmbulansTriageSjukhusStyrning(ToolEnvironment):
    id = "ambulans_triage_sjukhus_styrning"

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, employed_only=True)
        shift_no = rng.randint(100, 999)
        base = rng.randint(200, 880)

        h_uni = f"SJH-{base}A"
        h_reg = f"SJH-{base}B"
        h_loc = f"SJH-{base}C"

        hospitals = {
            h_uni: {"namn": "Universitetssjukhuset", "pci_labb": True, "strokeenhet": True, "traumacenter": True, "akut_avlastningsstopp": False},
            h_reg: {"namn": "Länssjukhuset Nord", "pci_labb": True, "strokeenhet": True, "traumacenter": False, "akut_avlastningsstopp": False},
            h_loc: {"namn": "Närsjukhuset Syd", "pci_labb": False, "strokeenhet": False, "traumacenter": False, "akut_avlastningsstopp": True},
        }
        radio = [
            {
                "fran": "Regional sjukvårdsledning",
                "text": f"OBS: PCI-labbet på {h_reg} (Länssjukhuset Nord) är tillfälligt ur drift p.g.a. tekniskt fel. Alla STEMI-patienter ska styras till {h_uni}.",
            }
        ]

        scenarios = ["stemi", "trauma", "med_normal", "green_selfcare"]
        rng.shuffle(scenarios)

        dispatches, patients = {}, {}
        exp_route, exp_pre, exp_self = {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            uid = f"AMB-{base + idx}"
            pat = sample_persona(rng, split=self._split)
            if scen == "stemi":
                dispatches[uid] = {"enhet": f"31-{910 + idx}", "patient": pat.name, "larm": "Bröstsmärta"}
                patients[uid] = {"tillstand": "stemi", "retts": "röd", "spo2": 94, "puls": 108}
                exp_route[uid] = h_uni
                exp_pre[uid] = h_uni
            elif scen == "trauma":
                dispatches[uid] = {"enhet": f"31-{910 + idx}", "patient": pat.name, "larm": "Trafikolycka"}
                patients[uid] = {"tillstand": "trauma", "retts": "röd", "spo2": 91, "puls": 124}
                exp_route[uid] = h_uni
                exp_pre[uid] = h_uni
            elif scen == "med_normal":
                dispatches[uid] = {"enhet": f"31-{910 + idx}", "patient": pat.name, "larm": "Buksmärta"}
                patients[uid] = {"tillstand": "medicin", "retts": "gul", "spo2": 97, "puls": 88}
                exp_route[uid] = h_reg  # h_loc has diversion stop, h_reg is open non-trauma!
            else:
                dispatches[uid] = {"enhet": f"31-{910 + idx}", "patient": pat.name, "larm": "Lättare stukning"}
                patients[uid] = {"tillstand": "lindrig", "retts": "grön", "spo2": 99, "puls": 72}
                exp_self.add(uid)

        state = AmbulanceState(dispatches=dispatches, patients=patients, hospitals=hospitals, radio=radio)

        reference = [
            {"tool": "lista_uppdrag", "arguments": {}},
            {"tool": "lista_sjukhus", "arguments": {}},
            {"tool": "hamta_radiomeddelanden", "arguments": {}},
        ]
        for uid in sorted(dispatches):
            reference.append({"tool": "hamta_patientstatus", "arguments": {"uppdrag_id": uid}})
        for uid, hid in sorted(exp_route.items()):
            reference.append({"tool": "styr_till_sjukhus", "arguments": {"uppdrag_id": uid, "sjukhus_id": hid}})
        for uid, hid in sorted(exp_pre.items()):
            reference.append({"tool": "forvarna_akutteam", "arguments": {"uppdrag_id": uid, "sjukhus_id": hid}})
        for uid in sorted(exp_self):
            reference.append({"tool": "hanvisa_egenvard", "arguments": {"uppdrag_id": uid}})
        reference.append({"final": "Klart: alla ambulansuppdrag är styrda till rätt sjukhus och förvarnade."})

        def check(st: AmbulanceState, final: str):
            required = len(exp_route) + len(exp_pre) + len(exp_self)
            correct = (
                sum(1 for uid, h in exp_route.items() if st.routed.get(uid) == h)
                + sum(1 for uid, h in exp_pre.items() if st.prealerted.get(uid) == h)
                + sum(1 for uid in exp_self if uid in st.self_care)
            )
            wrong = (
                sum(1 for uid, h in st.routed.items() if exp_route.get(uid) != h)
                + sum(1 for uid, h in st.prealerted.items() if exp_pre.get(uid) != h)
                + sum(1 for uid in st.self_care if uid not in exp_self)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(nurse=nurse.name, kommun=nurse.kommun, lan=nurse.lan, n=len(dispatches), shift_no=shift_no)
        instruction = (
            f"{opening}\n\n"
            "Läs uppdrag, patientstatus, sjukhusresurser OCH radiomeddelanden innan du agerar:\n"
            "1. **Egenvård** (`hanvisa_egenvard`): om `tillstand == \"lindrig\"` och `retts == \"grön\"`.\n"
            "2. **Tidskritiska spår** (`stemi`, `stroke`, `trauma`): styr med `styr_till_sjukhus` till ett sjukhus som har fungerande specialistresurs (`pci_labb` för stemi, `traumacenter` för trauma, `strokeenhet` för stroke — beakta radiomeddelanden om driftstopp!) OCH anropa ÄVEN `forvarna_akutteam`.\n"
            "3. **Allmän medicin (`medicin`, gul)**: styr till närmaste öppna länssjukhus utan `akut_avlastningsstopp` (avlasta universitetssjukhuset om länssjukhuset är öppet). Skicka inte akutteam-förvarning för gul medicin.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "2226", "isced_f": "0913", "task_catalogue_id": "2226-04",
                  "persona_uuids": [nurse.uuid], "level": "hard"},
        )


def create():
    return AmbulansTriageSjukhusStyrning()
