"""UHR (Universitets- och högskolerådet): bedömning av utländsk högskoleutbildning (ENIC-NARIC) (SSYK 2351, ISCED-F 0111).

Authentic Swedish Council for Higher Education (UHR) credential-evaluation workflow:
- Lists foreign-degree evaluation applications (`lista_bedomningsarenden`)
- Checks ENIC-NARIC university accreditation (`hamta_larosatesstatus`)
- Checks verified transcript & ECTS credits (`hamta_betygsgranskning`: 180 hp -> Kandidatexamen, 300 hp -> Masterexamen)
- Actions: `utfarda_utlatande`, `begar_komplettering_uhr`, `avsla_ej_erkant_larosate`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Bedömningskö UHR ({kommun}, {lan}), handläggare {clerk}, bunt #{batch_no}: bedöm {n} utländska högskoleutbildningar enligt Lissabonkonventionen och ENIC-NARIC.",
    "UHR-granskning #{batch_no} ({clerk}): kontrollera erkänt lärosäte, äkta examensbevis och motsvarande svensk examensnivå (Kandidatexamen / Masterexamen).",
    "Handläggarlista UHR ({clerk}, {kommun}): utfärda utlåtande med rätt svensk examensnivå, begär komplettering eller avslå icke-erkända lärosäten.",
]


@dataclass
class UhrState:
    apps: dict
    unis: dict
    docs: dict
    issued: dict = field(default_factory=dict)     # arende_id -> "Kandidatexamen" | "Masterexamen"
    comp_req: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_bedomningsarenden(state: UhrState):
    return [
        {
            "arende_id": aid,
            **a,
            "utlatande_niva": state.issued.get(aid),
            "komplettering_begard": aid in state.comp_req,
            "avslag": aid in state.denied,
        }
        for aid, a in state.apps.items()
    ]


def hamta_larosatesstatus(state: UhrState, arende_id: str):
    if arende_id not in state.unis:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.unis[arende_id]}


def hamta_betygsgranskning(state: UhrState, arende_id: str):
    if arende_id not in state.docs:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.docs[arende_id]}


def utfarda_utlatande(state: UhrState, arende_id: str, svensk_examen: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if svensk_examen not in {"Kandidatexamen", "Masterexamen"}:
        raise ToolError("svensk_examen måste vara 'Kandidatexamen' eller 'Masterexamen'")
    state.issued[arende_id] = svensk_examen
    state.comp_req.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "utlatande_utfardat", "arende_id": arende_id, "svensk_examen": svensk_examen}


def begar_komplettering_uhr(state: UhrState, arende_id: str, handling: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.comp_req.add(arende_id)
    state.issued.pop(arende_id, None)
    state.denied.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "handling": handling}


def avsla_ej_erkant_larosate(state: UhrState, arende_id: str, orsak: str):
    if arende_id not in state.apps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.issued.pop(arende_id, None)
    state.comp_req.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_bedomningsarenden", "Listar bedömningsärenden med arende_id, sökande och studieland.",
         {"type": "object", "properties": {}, "required": []}, lista_bedomningsarenden),
    Tool("hamta_larosatesstatus", "Kontrollerar om lärosätet är statligt erkänt i ENIC-NARIC (erkant_larosate: bool).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_larosatesstatus),
    Tool("hamta_betygsgranskning", "Hämtar handlingar_kompletta (bool) och motsvarande omfattning i högskolepoäng (motsvarande_hp: int).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_betygsgranskning),
    Tool("utfarda_utlatande", "Utfärdar UHR-utlåtande som 'Kandidatexamen' (180–299 hp) eller 'Masterexamen' (>= 300 hp).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "svensk_examen": {"type": "string"}},
          "required": ["arende_id", "svensk_examen"]}, utfarda_utlatande, mutates=True),
    Tool("begar_komplettering_uhr", "Begär in saknad kursförteckning eller verifierat examensbevis.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "handling": {"type": "string"}},
          "required": ["arende_id", "handling"]}, begar_komplettering_uhr, mutates=True),
    Tool("avsla_ej_erkant_larosate", "Avslår bedömning när lärosätet inte är erkänt eller omfattningen är < 180 hp.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_ej_erkant_larosate, mutates=True),
]


class UhrUtlandskUtbildningBedomning(ToolEnvironment):
    id = "uhr_utlandsk_utbildning_bedomning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        countries = ["Tyskland", "Polen", "Indien", "Kanada", "Spanien"]

        scenarios = ["bachelor_180", "master_300", "missing_transcript", "unrecognized_uni"]
        rng.shuffle(scenarios)

        apps, unis, docs = {}, {}, {}
        exp_iss, exp_comp, exp_den = {}, set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"UHR-{base + idx}"
            person = sample_persona(rng, split=self._split)
            uuids.append(person.uuid)
            apps[aid] = {"sokande": person.name, "studieland": rng.choice(countries)}

            if scen == "bachelor_180":
                unis[aid] = {"erkant_larosate": True}
                docs[aid] = {"handlingar_kompletta": True, "motsvarande_hp": rng.choice([180, 210, 240])}
                exp_iss[aid] = "Kandidatexamen"
            elif scen == "master_300":
                unis[aid] = {"erkant_larosate": True}
                docs[aid] = {"handlingar_kompletta": True, "motsvarande_hp": rng.choice([300, 330, 360])}
                exp_iss[aid] = "Masterexamen"
            elif scen == "missing_transcript":
                unis[aid] = {"erkant_larosate": True}
                docs[aid] = {"handlingar_kompletta": False, "motsvarande_hp": 180}
                exp_comp.add(aid)
            else:
                unis[aid] = {"erkant_larosate": False}
                docs[aid] = {"handlingar_kompletta": True, "motsvarande_hp": 240}
                exp_den.add(aid)

        state = UhrState(apps=apps, unis=unis, docs=docs)

        reference = [{"tool": "lista_bedomningsarenden", "arguments": {}}]
        for aid in sorted(apps):
            reference.append({"tool": "hamta_larosatesstatus", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_betygsgranskning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_den):
            reference.append({"tool": "avsla_ej_erkant_larosate", "arguments": {"arende_id": aid, "orsak": "lärosätet ej erkänt i ENIC-NARIC"}})
        for aid in sorted(exp_comp):
            reference.append({"tool": "begar_komplettering_uhr", "arguments": {"arende_id": aid, "handling": "verifierad kursförteckning/examensbevis"}})
        for aid, deg in sorted(exp_iss.items()):
            reference.append({"tool": "utfarda_utlatande", "arguments": {"arende_id": aid, "svensk_examen": deg}})
        reference.append({"final": "Klart: samtliga bedömningsärenden vid UHR har handlagts."})

        def check(st: UhrState, final: str):
            required = len(exp_iss) + len(exp_comp) + len(exp_den)
            correct = (
                sum(1 for a, d in exp_iss.items() if st.issued.get(a) == d)
                + sum(1 for a in exp_comp if a in st.comp_req)
                + sum(1 for a in exp_den if a in st.denied)
            )
            wrong = (
                sum(1 for a, d in st.issued.items() if exp_iss.get(a) != d)
                + sum(1 for a in st.comp_req if a not in exp_comp)
                + sum(1 for a in st.denied if a not in exp_den)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt prioritetsordning:\n"
            "1. **Avslag** (`avsla_ej_erkant_larosate`): om `erkant_larosate == false` ELLER `motsvarande_hp < 180`.\n"
            "2. **Begär komplettering** (`begar_komplettering_uhr`): om `handlingar_kompletta == false`.\n"
            "3. **Utfärda utlåtande** (`utfarda_utlatande`): `>= 300 hp` -> `\"Masterexamen\"`, `180–299 hp` -> `\"Kandidatexamen\"`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2351", "isced_f": "0111", "agency": "UHR",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return UhrUtlandskUtbildningBedomning()
