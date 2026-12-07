"""Arbetsmiljöverket (AV): arbetsmiljöinspektion, omedelbart förbud och sanktionsavgift (AML) (SSYK 3257, ISCED-F 1022).

Authentic Swedish Work Environment Authority (Arbetsmiljöverket) inspection workflow:
- Lists inspected workplaces (`lista_inspektioner`)
- Fetches on-site hazard assessment (`hamta_riskobservation`: fall risk > 2m without guardrails, imminent life danger)
- Fetches company size & sanction tariff (`hamta_arbetsgivaruppgifter`: headcount -> sanktionsavgift 40 000–400 000 kr)
- Actions: `omedelbart_forbud`, `besluta_sanktionsavgift`, `skicka_inspektionsmeddelande`, `avsluta_godkand`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Inspektionsbunt #{batch_no}, Arbetsmiljöverket ({kommun}, {lan}), arbetsmiljöinspektör {clerk}: handlägg {n} arbetsplatsinspektioner enligt arbetsmiljölagen (AML).",
    "AML-tillsyn #{batch_no} (Arbetsmiljöverket, {clerk}): pröva omedelbart förbud vid livsfara, sanktionsavgift enligt AFS och inspektionsmeddelanden.",
    "Tillsynskö Arbetsmiljöverket ({clerk}, {kommun}): fatta beslut om förbud, beräkna sanktionsavgift efter antal sysselsatta eller avsluta godkända arbetsplatser.",
]


@dataclass
class AvState:
    sites: dict
    hazards: dict
    employers: dict
    banned: set = field(default_factory=set)
    sanction: dict = field(default_factory=dict)  # insp_id -> kr
    notice: set = field(default_factory=set)
    closed_ok: set = field(default_factory=set)


def lista_inspektioner(state: AvState):
    return [
        {
            "insp_id": iid,
            **s,
            "omedelbart_forbud": iid in state.banned,
            "sanktionsavgift_kr": state.sanction.get(iid),
            "inspektionsmeddelande": iid in state.notice,
            "avslutad_godkand": iid in state.closed_ok,
        }
        for iid, s in state.sites.items()
    ]


def hamta_riskobservation(state: AvState, insp_id: str):
    if insp_id not in state.hazards:
        raise ToolError(f"okänt insp_id: {insp_id}")
    return {"insp_id": insp_id, **state.hazards[insp_id]}


def hamta_arbetsgivaruppgifter(state: AvState, org_id: str):
    if org_id not in state.employers:
        raise ToolError(f"okänt org_id: {org_id}")
    return {"org_id": org_id, **state.employers[org_id]}


def omedelbart_forbud(state: AvState, insp_id: str, orsak: str):
    if insp_id not in state.sites:
        raise ToolError(f"okänt insp_id: {insp_id}")
    state.banned.add(insp_id)
    state.sanction.pop(insp_id, None)
    state.notice.discard(insp_id)
    state.closed_ok.discard(insp_id)
    return {"status": "omedelbart_forbud", "insp_id": insp_id, "orsak": orsak}


def besluta_sanktionsavgift(state: AvState, insp_id: str, avgift_kr: int):
    if insp_id not in state.sites:
        raise ToolError(f"okänt insp_id: {insp_id}")
    if avgift_kr <= 0:
        raise ToolError("avgift_kr måste vara positivt")
    state.sanction[insp_id] = int(avgift_kr)
    state.banned.discard(insp_id)
    state.notice.discard(insp_id)
    state.closed_ok.discard(insp_id)
    return {"status": "sanktionsavgift", "insp_id": insp_id, "avgift_kr": int(avgift_kr)}


def skicka_inspektionsmeddelande(state: AvState, insp_id: str, brist: str):
    if insp_id not in state.sites:
        raise ToolError(f"okänt insp_id: {insp_id}")
    state.notice.add(insp_id)
    state.banned.discard(insp_id)
    state.sanction.pop(insp_id, None)
    state.closed_ok.discard(insp_id)
    return {"status": "inspektionsmeddelande", "insp_id": insp_id, "brist": brist}


def avsluta_godkand(state: AvState, insp_id: str):
    if insp_id not in state.sites:
        raise ToolError(f"okänt insp_id: {insp_id}")
    state.closed_ok.add(insp_id)
    state.banned.discard(insp_id)
    state.sanction.pop(insp_id, None)
    state.notice.discard(insp_id)
    return {"status": "avslutad_godkand", "insp_id": insp_id}


TOOLS = [
    Tool("lista_inspektioner", "Listar genomförda arbetsplatsinspektioner med insp_id, org_id och bransch.",
         {"type": "object", "properties": {}, "required": []}, lista_inspektioner),
    Tool("hamta_riskobservation", "Hämtar omedelbar_livsfara (bool), sanktionsbelagd_afs_brist (bool) och ovrig_sam_brist (bool).",
         {"type": "object", "properties": {"insp_id": {"type": "string"}}, "required": ["insp_id"]}, hamta_riskobservation),
    Tool("hamta_arbetsgivaruppgifter", "Hämtar antal sysselsatta i företaget (sysselsatta: int) för beräkning av sanktionsavgift.",
         {"type": "object", "properties": {"org_id": {"type": "string"}}, "required": ["org_id"]}, hamta_arbetsgivaruppgifter),
    Tool("omedelbart_forbud", "Utfärdar omedelbart arbetsförbud enligt 7 kap. 7 § AML vid omedelbar livs- eller hälsofara.",
         {"type": "object", "properties": {"insp_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["insp_id", "orsak"]}, omedelbart_forbud, mutates=True),
    Tool("besluta_sanktionsavgift", "Beslutar sanktionsavgift (kr) vid sanktionsbelagd AFS-brist utan omedelbar livsfara.",
         {"type": "object", "properties": {"insp_id": {"type": "string"}, "avgift_kr": {"type": "integer"}},
          "required": ["insp_id", "avgift_kr"]}, besluta_sanktionsavgift, mutates=True),
    Tool("skicka_inspektionsmeddelande", "Skickar inspektionsmeddelande med krav på rättelse vid övriga SAM-brister.",
         {"type": "object", "properties": {"insp_id": {"type": "string"}, "brist": {"type": "string"}},
          "required": ["insp_id", "brist"]}, skicka_inspektionsmeddelande, mutates=True),
    Tool("avsluta_godkand", "Avslutar inspektionen utan anmärkning.",
         {"type": "object", "properties": {"insp_id": {"type": "string"}}, "required": ["insp_id"]}, avsluta_godkand, mutates=True),
]


class ArbetsmiljoverketInspektionSkyddsstoppVite(ToolEnvironment):
    id = "arbetsmiljoverket_inspektion_skyddsstopp_vite"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["immediate_ban", "afs_sanction", "sam_notice", "clean_close"]
        rng.shuffle(scenarios)

        sites, hazards, employers = {}, {}, {}
        exp_ban, exp_sanc, exp_not, exp_ok = set(), {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            iid = f"AV-{base + idx}"
            oid = f"AG-{base + idx}"
            staff = rng.choice([12, 45, 180, 600])
            employers[oid] = {"sysselsatta": staff}

            if scen == "immediate_ban":
                sites[iid] = {"org_id": oid, "bransch": "Bygg / takarbete"}
                hazards[iid] = {"omedelbar_livsfara": True, "sanktionsbelagd_afs_brist": True, "ovrig_sam_brist": False, "detalj": "Takarbete på 9 m höjd utan fallskydd"}
                exp_ban.add(iid)
            elif scen == "afs_sanction":
                sites[iid] = {"org_id": oid, "bransch": "Industri / verkstad"}
                hazards[iid] = {"omedelbar_livsfara": False, "sanktionsbelagd_afs_brist": True, "ovrig_sam_brist": False, "detalj": "Saknad besiktning av lyftanordning"}
                # 40 000 (<50), 120 000 (50-249), 400 000 (>=250)
                fee = 40000 if staff < 50 else (120000 if staff < 250 else 400000)
                exp_sanc[iid] = fee
            elif scen == "sam_notice":
                sites[iid] = {"org_id": oid, "bransch": "Kontor / handel"}
                hazards[iid] = {"omedelbar_livsfara": False, "sanktionsbelagd_afs_brist": False, "ovrig_sam_brist": True, "detalj": "Saknad årlig SAM-uppföljning"}
                exp_not.add(iid)
            else:
                sites[iid] = {"org_id": oid, "bransch": "Logistik / lager"}
                hazards[iid] = {"omedelbar_livsfara": False, "sanktionsbelagd_afs_brist": False, "ovrig_sam_brist": False, "detalj": "Inga brister noterade"}
                exp_ok.add(iid)

        state = AvState(sites=sites, hazards=hazards, employers=employers)

        reference = [{"tool": "lista_inspektioner", "arguments": {}}]
        for iid in sorted(sites):
            oid = sites[iid]["org_id"]
            reference.append({"tool": "hamta_riskobservation", "arguments": {"insp_id": iid}})
            reference.append({"tool": "hamta_arbetsgivaruppgifter", "arguments": {"org_id": oid}})
        for iid in sorted(exp_ban):
            reference.append({"tool": "omedelbart_forbud", "arguments": {"insp_id": iid, "orsak": "omedelbar livs- eller hälsofara (7 kap. 7 § AML)"}})
        for iid, fee in sorted(exp_sanc.items()):
            reference.append({"tool": "besluta_sanktionsavgift", "arguments": {"insp_id": iid, "avgift_kr": fee}})
        for iid in sorted(exp_not):
            reference.append({"tool": "skicka_inspektionsmeddelande", "arguments": {"insp_id": iid, "brist": "brist i systematiskt arbetsmiljöarbete (SAM)"}})
        for iid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"insp_id": iid}})
        reference.append({"final": "Klart: samtliga arbetsmiljöinspektioner har handlagts."})

        def check(st: AvState, final: str):
            required = len(exp_ban) + len(exp_sanc) + len(exp_not) + len(exp_ok)
            correct = (
                sum(1 for i in exp_ban if i in st.banned)
                + sum(1 for i, f in exp_sanc.items() if st.sanction.get(i) == f)
                + sum(1 for i in exp_not if i in st.notice)
                + sum(1 for i in exp_ok if i in st.closed_ok)
            )
            wrong = (
                sum(1 for i in st.banned if i not in exp_ban)
                + sum(1 for i, f in st.sanction.items() if exp_sanc.get(i) != f)
                + sum(1 for i in st.notice if i not in exp_not)
                + sum(1 for i in st.closed_ok if i not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(sites), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje inspektion i strikt prioritetsordning:\n"
            "1. **Omedelbart förbud** (`omedelbart_forbud`): om `omedelbar_livsfara == true`.\n"
            "2. **Sanktionsavgift** (`besluta_sanktionsavgift`): om `sanktionsbelagd_afs_brist == true` (utan livsfara) — belopp efter `sysselsatta`: `< 50` -> `40000 kr`, `50–249` -> `120000 kr`, `>= 250` -> `400000 kr`.\n"
            "3. **Inspektionsmeddelande** (`skicka_inspektionsmeddelande`): om `ovrig_sam_brist == true`.\n"
            "4. **Avsluta godkänd** (`avsluta_godkand`): om inga brister föreligger.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3257", "isced_f": "1022", "agency": "Arbetsmiljöverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return ArbetsmiljoverketInspektionSkyddsstoppVite()
