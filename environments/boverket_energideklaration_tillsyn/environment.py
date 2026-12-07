"""Boverket: tillsyn av energideklaration, certifierade energiexperter och föreläggande med vite (SSYK 2142, ISCED-F 0732).

Authentic Swedish National Board of Housing, Building and Planning (Boverket) workflow:
- Lists building supervision cases (`lista_tillsynsobjekt`)
- Queries Gripen energy declaration register (`hamta_gripen_deklaration`: validity <= 10 yrs, EPpet)
- Checks Swedac accreditation of the energy expert (`hamta_expert_ackreditering`)
- Actions: `avsluta_godkand`, `skicka_paminnelse`, `forelaggande_med_vite`, `aterkalla_ogiltig_deklaration`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tillsynsbunt #{batch_no}, Boverket ({kommun}, {lan}), tillsynshandläggare {clerk}: granska energideklarationer för {n} byggnader enligt lag (2006:985).",
    "Gripen-tillsyn #{batch_no} (Boverket, {clerk}): kontrollera 10-årsgiltighet, energiexpertens ackreditering och om föreläggande med vite ska utfärdas.",
    "Byggnadstillsyn Boverket ({clerk}, {kommun}): verifiera energideklarationer i Gripen och fatta beslut om avslut, påminnelse, vite eller ogiltigförklaring.",
]


@dataclass
class BoverketState:
    buildings: dict
    gripen: dict
    experts: dict
    closed_ok: set = field(default_factory=set)
    reminded: set = field(default_factory=set)
    vite_issued: dict = field(default_factory=dict)   # objekt_id -> vite_kr
    invalidated: set = field(default_factory=set)


def lista_tillsynsobjekt(state: BoverketState):
    return [
        {
            "objekt_id": oid,
            **b,
            "avslutad_godkand": oid in state.closed_ok,
            "paminnelse_skickad": oid in state.reminded,
            "vite_kr": state.vite_issued.get(oid),
            "ogiltigforklarad": oid in state.invalidated,
        }
        for oid, b in state.buildings.items()
    ]


def hamta_gripen_deklaration(state: BoverketState, objekt_id: str):
    if objekt_id not in state.gripen:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    return {"objekt_id": objekt_id, **state.gripen[objekt_id]}


def hamta_expert_ackreditering(state: BoverketState, expert_id: str):
    if expert_id not in state.experts:
        raise ToolError(f"okänt expert_id: {expert_id}")
    return {"expert_id": expert_id, **state.experts[expert_id]}


def avsluta_godkand(state: BoverketState, objekt_id: str):
    if objekt_id not in state.buildings:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.closed_ok.add(objekt_id)
    state.reminded.discard(objekt_id)
    state.vite_issued.pop(objekt_id, None)
    state.invalidated.discard(objekt_id)
    return {"status": "avslutad_godkand", "objekt_id": objekt_id}


def skicka_paminnelse(state: BoverketState, objekt_id: str):
    if objekt_id not in state.buildings:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.reminded.add(objekt_id)
    state.closed_ok.discard(objekt_id)
    state.vite_issued.pop(objekt_id, None)
    state.invalidated.discard(objekt_id)
    return {"status": "paminnelse_skickad", "objekt_id": objekt_id}


def forelaggande_med_vite(state: BoverketState, objekt_id: str, vite_kr: int):
    if objekt_id not in state.buildings:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    if vite_kr <= 0:
        raise ToolError("vite_kr måste vara positivt")
    state.vite_issued[objekt_id] = int(vite_kr)
    state.closed_ok.discard(objekt_id)
    state.reminded.discard(objekt_id)
    state.invalidated.discard(objekt_id)
    return {"status": "forelaggande_med_vite", "objekt_id": objekt_id, "vite_kr": int(vite_kr)}


def aterkalla_ogiltig_deklaration(state: BoverketState, objekt_id: str, orsak: str):
    if objekt_id not in state.buildings:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.invalidated.add(objekt_id)
    state.closed_ok.discard(objekt_id)
    state.reminded.discard(objekt_id)
    state.vite_issued.pop(objekt_id, None)
    return {"status": "ogiltigforklarad", "objekt_id": objekt_id, "orsak": orsak}


TOOLS = [
    Tool("lista_tillsynsobjekt", "Listar byggnader i tillsynsurvalet med objekt_id, byggnadstyp, Atemp (kvm) och om påminnelse redan skickats.",
         {"type": "object", "properties": {}, "required": []}, lista_tillsynsobjekt),
    Tool("hamta_gripen_deklaration", "Hämtar registrerad energideklaration i Gripen (ålder i år, expert_id, saknas).",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]}, hamta_gripen_deklaration),
    Tool("hamta_expert_ackreditering", "Kontrollerar om energiexperten hade giltig certifiering vid besiktningen.",
         {"type": "object", "properties": {"expert_id": {"type": "string"}}, "required": ["expert_id"]}, hamta_expert_ackreditering),
    Tool("avsluta_godkand", "Avslutar tillsynsärendet utan åtgärd när giltig energideklaration finns.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]}, avsluta_godkand, mutates=True),
    Tool("skicka_paminnelse", "Skickar första påminnelse när deklaration saknas eller gått ut och påminnelse ej tidigare skickats.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]}, skicka_paminnelse, mutates=True),
    Tool("forelaggande_med_vite", "Utfärdar föreläggande med vite (kr) när påminnelse redan skickats utan rättelse.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}, "vite_kr": {"type": "integer"}},
          "required": ["objekt_id", "vite_kr"]}, forelaggande_med_vite, mutates=True),
    Tool("aterkalla_ogiltig_deklaration", "Ogiltigförklarar registrerad deklaration som utförts av ej certifierad expert.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["objekt_id", "orsak"]}, aterkalla_ogiltig_deklaration, mutates=True),
]


class BoverketEnergideklarationTillsyn(ToolEnvironment):
    id = "boverket_energideklaration_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["valid_close", "expired_first_remind", "missing_vite", "uncertified_expert"]
        rng.shuffle(scenarios)

        buildings, gripen, experts = {}, {}, {}
        exp_ok, exp_rem, exp_vite, exp_inv = set(), set(), {}, set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            oid = f"BOV-{base + idx}"
            eid = f"EXP-{base + idx}"
            owner = sample_persona(rng, split=self._split)
            uuids.append(owner.uuid)
            atemp = rng.randrange(400, 3200, 200)

            if scen == "valid_close":
                buildings[oid] = {"fastighetsagare": owner.name, "atemp_kvm": atemp, "tidigare_paminnelse": False}
                gripen[oid] = {"finns_deklaration": True, "alder_ar": rng.randint(1, 9), "expert_id": eid}
                experts[eid] = {"giltig_certifiering": True}
                exp_ok.add(oid)
            elif scen == "expired_first_remind":
                buildings[oid] = {"fastighetsagare": owner.name, "atemp_kvm": atemp, "tidigare_paminnelse": False}
                gripen[oid] = {"finns_deklaration": True, "alder_ar": rng.randint(11, 15), "expert_id": eid}
                experts[eid] = {"giltig_certifiering": True}
                exp_rem.add(oid)
            elif scen == "missing_vite":
                buildings[oid] = {"fastighetsagare": owner.name, "atemp_kvm": atemp, "tidigare_paminnelse": True}
                gripen[oid] = {"finns_deklaration": False, "alder_ar": None, "expert_id": None}
                # Vite rule: 15 000 kr if atemp < 1000, 30 000 kr if 1000 <= atemp < 2500, 50 000 kr if >= 2500
                vite = 15000 if atemp < 1000 else (30000 if atemp < 2500 else 50000)
                exp_vite[oid] = vite
            else:
                buildings[oid] = {"fastighetsagare": owner.name, "atemp_kvm": atemp, "tidigare_paminnelse": False}
                gripen[oid] = {"finns_deklaration": True, "alder_ar": rng.randint(1, 6), "expert_id": eid}
                experts[eid] = {"giltig_certifiering": False}
                exp_inv.add(oid)

        state = BoverketState(buildings=buildings, gripen=gripen, experts=experts)

        reference = [{"tool": "lista_tillsynsobjekt", "arguments": {}}]
        for oid in sorted(buildings):
            reference.append({"tool": "hamta_gripen_deklaration", "arguments": {"objekt_id": oid}})
            eid = gripen[oid].get("expert_id")
            if eid:
                reference.append({"tool": "hamta_expert_ackreditering", "arguments": {"expert_id": eid}})
        for oid in sorted(exp_inv):
            reference.append({"tool": "aterkalla_ogiltig_deklaration", "arguments": {"objekt_id": oid, "orsak": "ej certifierad energiexpert"}})
        for oid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"objekt_id": oid}})
        for oid in sorted(exp_rem):
            reference.append({"tool": "skicka_paminnelse", "arguments": {"objekt_id": oid}})
        for oid, v in sorted(exp_vite.items()):
            reference.append({"tool": "forelaggande_med_vite", "arguments": {"objekt_id": oid, "vite_kr": v}})
        reference.append({"final": "Klart: samtliga energideklarationstillsynsärenden är handlagda."})

        def check(st: BoverketState, final: str):
            required = len(exp_ok) + len(exp_rem) + len(exp_vite) + len(exp_inv)
            correct = (
                sum(1 for o in exp_ok if o in st.closed_ok)
                + sum(1 for o in exp_rem if o in st.reminded)
                + sum(1 for o, v in exp_vite.items() if st.vite_issued.get(o) == v)
                + sum(1 for o in exp_inv if o in st.invalidated)
            )
            wrong = (
                sum(1 for o in st.closed_ok if o not in exp_ok)
                + sum(1 for o in st.reminded if o not in exp_rem)
                + sum(1 for o, v in st.vite_issued.items() if exp_vite.get(o) != v)
                + sum(1 for o in st.invalidated if o not in exp_inv)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(buildings), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje byggnad enligt följande ordning:\n"
            "1. **Ogiltigförklara** (`aterkalla_ogiltig_deklaration`): om deklaration finns (`alder_ar <= 10`) men energiexperten har `giltig_certifiering == false`.\n"
            "2. **Avsluta godkänd** (`avsluta_godkand`): om deklaration finns, `alder_ar <= 10` och `giltig_certifiering == true`.\n"
            "3. **Saknad eller utgången (> 10 år)**:\n"
            "   - Om `tidigare_paminnelse == false` -> `skicka_paminnelse`.\n"
            "   - Om `tidigare_paminnelse == true` -> `forelaggande_med_vite` med vitesbelopp enligt Atemp: `< 1000 kvm` -> `15000 kr`, `1000–2499 kvm` -> `30000 kr`, `>= 2500 kvm` -> `50000 kr`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2142", "isced_f": "0732", "agency": "Boverket",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return BoverketEnergideklarationTillsyn()
