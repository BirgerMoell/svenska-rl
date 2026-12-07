"""Vetenskapsrådet (VR): formell behörighet, etikprövning och jäv inför beredningsgrupp (SSYK 2422, ISCED-F 0413).

Authentic Swedish Research Council (Vetenskapsrådet) grant-administration workflow:
- Lists research grant applications (`lista_vr_ansokningar`)
- Checks formal eligibility & ethics (`hamta_behorighet_och_etik`: doktorsexamen, etikprovning_godkand_vid_krav)
- Checks reviewer conflict of interest (`hamta_javskontroll`: sampublicering_5ar: bool)
- Actions: `avvisa_formellt_fel`, `byt_granskare_jav`, `godkann_till_beredning`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Prisma-beredning #{batch_no}, Vetenskapsrådet ({kommun}, {lan}), forskningssekreterare {clerk}: granska {n} projektbidragsansökningar inför beredningsgruppen.",
    "VR-kontroll #{batch_no} (Vetenskapsrådet, {clerk}): verifiera doktorsexamen, etikprövningskrav och jäv (sampublicering senaste 5 åren).",
    "Ansökningslista Vetenskapsrådet ({clerk}, {kommun}): avvisa obehöriga ansökningar, byt jävig granskare eller skicka till beredningsgrupp.",
]


@dataclass
class VrState:
    apps: dict
    elig: dict
    coi: dict
    rejected: set = field(default_factory=set)
    reassigned: set = field(default_factory=set)
    approved: set = field(default_factory=set)


def lista_vr_ansokningar(state: VrState):
    return [
        {
            "vr_id": vid,
            **a,
            "avvisad_formellt": vid in state.rejected,
            "granskare_bytt_jav": vid in state.reassigned,
            "godkand_beredning": vid in state.approved,
        }
        for vid, a in state.apps.items()
    ]


def hamta_behorighet_och_etik(state: VrState, vr_id: str):
    if vr_id not in state.elig:
        raise ToolError(f"okänt vr_id: {vr_id}")
    return {"vr_id": vr_id, **state.elig[vr_id]}


def hamta_javskontroll(state: VrState, vr_id: str):
    if vr_id not in state.coi:
        raise ToolError(f"okänt vr_id: {vr_id}")
    return {"vr_id": vr_id, **state.coi[vr_id]}


def avvisa_formellt_fel(state: VrState, vr_id: str, orsak: str):
    if vr_id not in state.apps:
        raise ToolError(f"okänt vr_id: {vr_id}")
    state.rejected.add(vr_id)
    state.reassigned.discard(vr_id)
    state.approved.discard(vr_id)
    return {"status": "avvisad_formellt", "vr_id": vr_id, "orsak": orsak}


def byt_granskare_jav(state: VrState, vr_id: str, orsak: str):
    if vr_id not in state.apps:
        raise ToolError(f"okänt vr_id: {vr_id}")
    state.reassigned.add(vr_id)
    state.rejected.discard(vr_id)
    state.approved.discard(vr_id)
    return {"status": "granskare_bytt_jav", "vr_id": vr_id, "orsak": orsak}


def godkann_till_beredning(state: VrState, vr_id: str):
    if vr_id not in state.apps:
        raise ToolError(f"okänt vr_id: {vr_id}")
    state.approved.add(vr_id)
    state.rejected.discard(vr_id)
    state.reassigned.discard(vr_id)
    return {"status": "godkand_beredning", "vr_id": vr_id}


TOOLS = [
    Tool("lista_vr_ansokningar", "Listar inkomna VR-ansökningar i Prisma med vr_id, huvudsökande och ämnesområde.",
         {"type": "object", "properties": {}, "required": []}, lista_vr_ansokningar),
    Tool("hamta_behorighet_och_etik", "Hämtar doktorsexamen (bool), kraver_etikprovning (bool) och etikprovning_redovisad (bool).",
         {"type": "object", "properties": {"vr_id": {"type": "string"}}, "required": ["vr_id"]}, hamta_behorighet_och_etik),
    Tool("hamta_javskontroll", "Kontrollerar om tilldelad granskare sampublicerat med sökanden senaste 5 åren (sampublicering_5ar: bool).",
         {"type": "object", "properties": {"vr_id": {"type": "string"}}, "required": ["vr_id"]}, hamta_javskontroll),
    Tool("avvisa_formellt_fel", "Avvisar ansökan utan vetenskaplig granskning om doktorsexamen saknas eller obligatorisk etikredogörelse saknas.",
         {"type": "object", "properties": {"vr_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["vr_id", "orsak"]}, avvisa_formellt_fel, mutates=True),
    Tool("byt_granskare_jav", "Omfördelar ansökan till annan granskare vid jäv (sampublicering inom 5 år).",
         {"type": "object", "properties": {"vr_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["vr_id", "orsak"]}, byt_granskare_jav, mutates=True),
    Tool("godkann_till_beredning", "Skickar komplett och jävsfri ansökan vidare till beredningsgruppen.",
         {"type": "object", "properties": {"vr_id": {"type": "string"}}, "required": ["vr_id"]}, godkann_till_beredning, mutates=True),
]


class VetenskapsradetForskningsbidragEtikJav(ToolEnvironment):
    id = "vetenskapsradet_forskningsbidrag_etik_jav"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["approve_clean", "reassign_coi", "reject_no_phd", "reject_missing_ethics"]
        rng.shuffle(scenarios)

        apps, elig, coi = {}, {}, {}
        exp_app, exp_coi, exp_rej = set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            vid = f"VR-2026-{base + idx}"
            pi = sample_persona(rng, split=self._split)
            uuids.append(pi.uuid)

            if scen == "approve_clean":
                apps[vid] = {"huvudsokande": pi.name, "omrade": "Naturvetenskap och teknik"}
                elig[vid] = {"doktorsexamen": True, "kraver_etikprovning": False, "etikprovning_redovisad": False}
                coi[vid] = {"sampublicering_5ar": False}
                exp_app.add(vid)
            elif scen == "reassign_coi":
                apps[vid] = {"huvudsokande": pi.name, "omrade": "Medicin och hälsa"}
                elig[vid] = {"doktorsexamen": True, "kraver_etikprovning": True, "etikprovning_redovisad": True}
                coi[vid] = {"sampublicering_5ar": True}
                exp_coi.add(vid)
            elif scen == "reject_no_phd":
                apps[vid] = {"huvudsokande": pi.name, "omrade": "Humaniora och samhällsvetenskap"}
                elig[vid] = {"doktorsexamen": False, "kraver_etikprovning": False, "etikprovning_redovisad": False}
                coi[vid] = {"sampublicering_5ar": False}
                exp_rej.add(vid)
            else:
                apps[vid] = {"huvudsokande": pi.name, "omrade": "Klinisk behandlingsforskning"}
                elig[vid] = {"doktorsexamen": True, "kraver_etikprovning": True, "etikprovning_redovisad": False}
                coi[vid] = {"sampublicering_5ar": False}
                exp_rej.add(vid)

        state = VrState(apps=apps, elig=elig, coi=coi)

        reference = [{"tool": "lista_vr_ansokningar", "arguments": {}}]
        for vid in sorted(apps):
            reference.append({"tool": "hamta_behorighet_och_etik", "arguments": {"vr_id": vid}})
            reference.append({"tool": "hamta_javskontroll", "arguments": {"vr_id": vid}})
        for vid in sorted(exp_rej):
            reference.append({"tool": "avvisa_formellt_fel", "arguments": {"vr_id": vid, "orsak": "saknar doktorsexamen eller obligatorisk etikredogörelse"}})
        for vid in sorted(exp_coi):
            reference.append({"tool": "byt_granskare_jav", "arguments": {"vr_id": vid, "orsak": "sampublicering med granskare inom 5 år"}})
        for vid in sorted(exp_app):
            reference.append({"tool": "godkann_till_beredning", "arguments": {"vr_id": vid}})
        reference.append({"final": "Klart: samtliga VR-ansökningar i Prisma är kontrollerade."})

        def check(st: VrState, final: str):
            required = len(exp_app) + len(exp_coi) + len(exp_rej)
            correct = (
                sum(1 for v in exp_app if v in st.approved)
                + sum(1 for v in exp_coi if v in st.reassigned)
                + sum(1 for v in exp_rej if v in st.rejected)
            )
            wrong = (
                sum(1 for v in st.approved if v not in exp_app)
                + sum(1 for v in st.reassigned if v not in exp_coi)
                + sum(1 for v in st.rejected if v not in exp_rej)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(apps), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Kontrollera varje ansökan i strikt prioritetsordning:\n"
            "1. **Avvisa formellt** (`avvisa_formellt_fel`): om `doktorsexamen == false` ELLER (`kraver_etikprovning == true` och `etikprovning_redovisad == false`).\n"
            "2. **Byt granskare (jäv)** (`byt_granskare_jav`): om `sampublicering_5ar == true`.\n"
            "3. **Godkänn till beredning** (`godkann_till_beredning`): för övriga ansökningar.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2422", "isced_f": "0413", "agency": "Vetenskapsrådet",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return VetenskapsradetForskningsbidragEtikJav()
