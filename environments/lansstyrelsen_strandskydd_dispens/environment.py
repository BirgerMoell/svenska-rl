"""Länsstyrelsen: överprövning av kommunala strandskyddsdispenser (7 kap. MB) (SSYK 2133, ISCED-F 0521).

Authentic Swedish government agency workflow (Länsstyrelsen):
Cross-references municipal shoreline-exemption decisions (`lista_kommunbeslut`)
against:
- GIS map & protection zone data (`hamta_kartdata`: distance to water, Natura 2000, already claimed plot)
- Stated statutory special reason (`hamta_dispensskal`: valid 7 kap. 18 c § MB reasons)
- Ecological & public-access impact (`hamta_miljobedomning`: fri passage & växt-/djurliv)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Överprövningslista Länsstyrelsen i {lan} ({kommun}), miljöhandläggare {officer}, ärendebunt #{batch_no}: granska {n} kommunala strandskyddsdispenser enligt 19 kap. 3 b § MB.",
    "Strandskyddstillsyn #{batch_no} (Länsstyrelsen {lan}, {officer}): pröva särskilda skäl enligt 7 kap. 18 c § MB, fri passage, Natura 2000 och påverkan på växt- och djurliv.",
    "Tillsynskö Länsstyrelsen ({officer}, {lan}): avgör vilka kommunala strandskyddsdispenser som ska godkännas, tas in för överprövning/yttrande eller upphävas.",
]


@dataclass
class LstState:
    decisions: dict
    maps: dict
    reasons: dict
    eco: dict
    approved: set = field(default_factory=set)
    revoked: set = field(default_factory=set)
    review_req: set = field(default_factory=set)


def lista_kommunbeslut(state: LstState):
    return [
        {
            "arende_id": aid,
            **d,
            "godkant": aid in state.approved,
            "upphavt": aid in state.revoked,
            "overprovning_yttrande": aid in state.review_req,
        }
        for aid, d in state.decisions.items()
    ]


def hamta_kartdata(state: LstState, arende_id: str):
    if arende_id not in state.maps:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.maps[arende_id]}


def hamta_dispensskal(state: LstState, arende_id: str):
    if arende_id not in state.reasons:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.reasons[arende_id]}


def hamta_miljobedomning(state: LstState, arende_id: str):
    if arende_id not in state.eco:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.eco[arende_id]}


def godkann_kommunbeslut(state: LstState, arende_id: str):
    if arende_id not in state.decisions:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.revoked.discard(arende_id)
    state.review_req.discard(arende_id)
    return {"status": "godkant", "arende_id": arende_id}


def upphav_dispens(state: LstState, arende_id: str, orsak: str):
    if arende_id not in state.decisions:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.revoked.add(arende_id)
    state.approved.discard(arende_id)
    state.review_req.discard(arende_id)
    return {"status": "upphavd", "arende_id": arende_id, "orsak": orsak}


def begar_kompletterande_yttrande(state: LstState, arende_id: str):
    if arende_id not in state.decisions:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.review_req.add(arende_id)
    state.approved.discard(arende_id)
    state.revoked.discard(arende_id)
    return {"status": "yttrande_begart", "arende_id": arende_id}


TOOLS = [
    Tool("lista_kommunbeslut", "Listar inkomna kommunala beslut om strandskyddsdispens med fastighetsbeteckning och åtgärd.",
         {"type": "object", "properties": {}, "required": []}, lista_kommunbeslut),
    Tool("hamta_kartdata", "Hämtar om fastigheten ligger i Natura 2000-område och om fri passage längs strandlinjen (minst 25 m) bevaras.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_kartdata),
    Tool("hamta_dispensskal", "Hämtar det särskilda skäl som kommunen åberopat och om det är giltigt enligt 7 kap. 18 c § MB.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_dispensskal),
    Tool("hamta_miljobedomning", "Hämtar biologisk bedömning: om åtgärden väsentligt förändrar livsvillkoren för djur- eller växtarter, eller om inventering saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_miljobedomning),
    Tool("godkann_kommunbeslut", "Beslutar att inte överpröva (godkänner) kommunens strandskyddsdispens.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         godkann_kommunbeslut, mutates=True),
    Tool("upphav_dispens", "Upphäver kommunens strandskyddsdispens vid ogiltigt skäl, bruten fri passage eller väsentlig skada på djur-/växtliv eller Natura 2000.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, upphav_dispens, mutates=True),
    Tool("begar_kompletterande_yttrande", "Tar upp ärendet för överprövning och begär kompletterande naturvärdesinventering när giltigt skäl finns men inventering saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_kompletterande_yttrande, mutates=True),
]


class LansstyrelsenStrandskyddDispens(ToolEnvironment):
    id = "lansstyrelsen_strandskydd_dispens"

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["approve_claimed", "revoke_invalid_reason", "revoke_no_passage", "revoke_natura", "need_inventory"]
        rng.shuffle(scenarios)

        decisions, maps, reasons, eco = {}, {}, {}, {}
        exp_ok, exp_rev, exp_req = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"LST-{base + idx}"
            prop = f"{officer.kommun} Sjövik {rng.randint(1, 9)}:{rng.randint(10, 99)}"

            if scen == "approve_claimed":
                decisions[aid] = {"fastighet": prop, "atgard": "Komplementbyggnad på redan ianspråktagen tomt"}
                maps[aid] = {"natura_2000": False, "fri_passage_bevarad": True}
                reasons[aid] = {"aberopat_skal": "redan ianspråktaget område (18 c § p. 1)", "giltigt_18c_skal": True}
                eco[aid] = {"inventering_genomford": True, "vasentlig_skada_arter": False}
                exp_ok.add(aid)
            elif scen == "revoke_invalid_reason":
                decisions[aid] = {"fastighet": prop, "atgard": "Ny privat brygga och bastu"}
                maps[aid] = {"natura_2000": False, "fri_passage_bevarad": True}
                reasons[aid] = {"aberopat_skal": "vacker sjöutsikt (ej 18 c §)", "giltigt_18c_skal": False}
                eco[aid] = {"inventering_genomford": True, "vasentlig_skada_arter": False}
                exp_rev.add(aid)
            elif scen == "revoke_no_passage":
                decisions[aid] = {"fastighet": prop, "atgard": "Utvidgad tomtplats ända till strandlinjen"}
                maps[aid] = {"natura_2000": False, "fri_passage_bevarad": False}
                reasons[aid] = {"aberopat_skal": "avskilt genom väg (18 c § p. 2)", "giltigt_18c_skal": True}
                eco[aid] = {"inventering_genomford": True, "vasentlig_skada_arter": False}
                exp_rev.add(aid)
            elif scen == "revoke_natura":
                decisions[aid] = {"fastighet": prop, "atgard": "Muddring och pir"}
                maps[aid] = {"natura_2000": True, "fri_passage_bevarad": True}
                reasons[aid] = {"aberopat_skal": "anläggning som måste ligga vid vatten (18 c § p. 3)", "giltigt_18c_skal": True}
                eco[aid] = {"inventering_genomford": True, "vasentlig_skada_arter": True}
                exp_rev.add(aid)
            else:
                decisions[aid] = {"fastighet": prop, "atgard": "Utbyggnad befintlig båtplats"}
                maps[aid] = {"natura_2000": False, "fri_passage_bevarad": True}
                reasons[aid] = {"aberopat_skal": "utvidga pågående verksamhet (18 c § p. 4)", "giltigt_18c_skal": True}
                eco[aid] = {"inventering_genomford": False, "vasentlig_skada_arter": False}
                exp_req.add(aid)

        state = LstState(decisions=decisions, maps=maps, reasons=reasons, eco=eco)

        reference = [{"tool": "lista_kommunbeslut", "arguments": {}}]
        for aid in sorted(decisions):
            reference.append({"tool": "hamta_kartdata", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_dispensskal", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_miljobedomning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "godkann_kommunbeslut", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_rev):
            reference.append({"tool": "upphav_dispens", "arguments": {"arende_id": aid, "orsak": "bristande 18 c §-skäl, fri passage eller artskada"}})
        for aid in sorted(exp_req):
            reference.append({"tool": "begar_kompletterande_yttrande", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga kommunala strandskyddsdispenser har prövats enligt 7 kap. MB."})

        def check(st: LstState, final: str):
            required = len(exp_ok) + len(exp_rev) + len(exp_req)
            correct = (
                sum(1 for aid in exp_ok if aid in st.approved)
                + sum(1 for aid in exp_rev if aid in st.revoked)
                + sum(1 for aid in exp_req if aid in st.review_req)
            )
            wrong = (
                sum(1 for aid in st.approved if aid not in exp_ok)
                + sum(1 for aid in st.revoked if aid not in exp_rev)
                + sum(1 for aid in st.review_req if aid not in exp_req)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(lan=officer.lan, kommun=officer.kommun, officer=officer.name, n=len(decisions), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje kommunalt dispensbeslut i följande prioritetsordning:\n"
            "1. **Upphäv dispens** (`upphav_dispens`): om `giltigt_18c_skal == false`, ELLER `fri_passage_bevarad == false`, ELLER `vasentlig_skada_arter == true`.\n"
            "2. **Begär kompletterande yttrande** (`begar_kompletterande_yttrande`): om ärendet passerar steg 1 men `inventering_genomford == false`.\n"
            "3. **Godkänn kommunbeslut** (`godkann_kommunbeslut`): när giltigt 18 c §-skäl finns, fri passage bevaras, inventering är genomförd och ingen väsentlig skada på arter uppstår.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=28,
            meta={"ssyk_code": "2133", "isced_f": "0521", "agency": "Länsstyrelsen",
                  "persona_uuids": [officer.uuid], "level": "hard"},
        )


def create():
    return LansstyrelsenStrandskyddDispens()
