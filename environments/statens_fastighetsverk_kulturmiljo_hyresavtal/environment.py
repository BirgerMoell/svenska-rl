"""Statens fastighetsverk (SFV): förvaltning av statligt byggnadsminne, RAA-tillstånd och kulturmiljö (SSYK 2142, ISCED-F 0732).

Authentic National Property Board of Sweden (Statens fastighetsverk) heritage-building workflow:
- Lists tenant alteration/maintenance requests in state heritage properties (`lista_sfv_arenden`)
- Checks heritage protection & Riksantikvarieämbetet permit (`hamta_skyddsforeskrifter`)
- Checks technical fire-safety & reversibility (`hamta_teknisk_bedomning`)
- Actions: `godkann_atgard`, `krav_tillstand_raa`, `avvisa_kulturhistorisk_skada`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Förvaltningskö SFV ({kommun}, {lan}), fastighetsförvaltare {clerk}, bunt #{batch_no}: pröva {n} ombyggnads- och anpassningsärenden i statliga byggnadsminnen (SBM).",
    "Kulturmiljögranskning #{batch_no} (Statens fastighetsverk, {clerk}): stäm av mot skyddsföreskrifter, Riksantikvarieämbetets tillstånd och irreversibla ingrepp.",
    "Ärendelista SFV ({clerk}, {kommun}): godkänn varsamma åtgärder, begär RAA-tillstånd eller avvisa ingrepp som skadar kulturhistoriska värden.",
]


@dataclass
class SfvState:
    reqs: dict
    heritage: dict
    tech: dict
    approved: set = field(default_factory=set)
    need_raa: set = field(default_factory=set)
    rejected: set = field(default_factory=set)


def lista_sfv_arenden(state: SfvState):
    return [
        {
            "sfv_id": sid,
            **r,
            "godkand": sid in state.approved,
            "krav_raa_tillstand": sid in state.need_raa,
            "avvisad": sid in state.rejected,
        }
        for sid, r in state.reqs.items()
    ]


def hamta_skyddsforeskrifter(state: SfvState, sfv_id: str):
    if sfv_id not in state.heritage:
        raise ToolError(f"okänt sfv_id: {sfv_id}")
    return {"sfv_id": sfv_id, **state.heritage[sfv_id]}


def hamta_teknisk_bedomning(state: SfvState, sfv_id: str):
    if sfv_id not in state.tech:
        raise ToolError(f"okänt sfv_id: {sfv_id}")
    return {"sfv_id": sfv_id, **state.tech[sfv_id]}


def godkann_atgard(state: SfvState, sfv_id: str):
    if sfv_id not in state.reqs:
        raise ToolError(f"okänt sfv_id: {sfv_id}")
    state.approved.add(sfv_id)
    state.need_raa.discard(sfv_id)
    state.rejected.discard(sfv_id)
    return {"status": "godkand", "sfv_id": sfv_id}


def krav_tillstand_raa(state: SfvState, sfv_id: str, orsak: str):
    if sfv_id not in state.reqs:
        raise ToolError(f"okänt sfv_id: {sfv_id}")
    state.need_raa.add(sfv_id)
    state.approved.discard(sfv_id)
    state.rejected.discard(sfv_id)
    return {"status": "krav_raa_tillstand", "sfv_id": sfv_id, "orsak": orsak}


def avvisa_kulturhistorisk_skada(state: SfvState, sfv_id: str, orsak: str):
    if sfv_id not in state.reqs:
        raise ToolError(f"okänt sfv_id: {sfv_id}")
    state.rejected.add(sfv_id)
    state.approved.discard(sfv_id)
    state.need_raa.discard(sfv_id)
    return {"status": "avvisad", "sfv_id": sfv_id, "orsak": orsak}


TOOLS = [
    Tool("lista_sfv_arenden", "Listar förfrågningar med sfv_id, kulturfastighet och föreslagen åtgärd.",
         {"type": "object", "properties": {}, "required": []}, lista_sfv_arenden),
    Tool("hamta_skyddsforeskrifter", "Kontrollerar om åtgärden strider mot skyddsföreskrifter (beror_skyddad_del: bool) och om RAA-tillstånd redan beviljats (raa_tillstand_finns: bool).",
         {"type": "object", "properties": {"sfv_id": {"type": "string"}}, "required": ["sfv_id"]}, hamta_skyddsforeskrifter),
    Tool("hamta_teknisk_bedomning", "Hämtar om ingreppet orsakar irreversibel skada på kulturvärde (irreversibel_skada: bool) och om brandskyddet är godkänt (brandskydd_ok: bool).",
         {"type": "object", "properties": {"sfv_id": {"type": "string"}}, "required": ["sfv_id"]}, hamta_teknisk_bedomning),
    Tool("godkann_atgard", "Godkänner åtgärden när brandskydd är OK, ingen irreversibel skada uppstår och eventuellt RAA-tillstånd finns.",
         {"type": "object", "properties": {"sfv_id": {"type": "string"}}, "required": ["sfv_id"]}, godkann_atgard, mutates=True),
    Tool("krav_tillstand_raa", "Pausar och kräver tillstånd från Riksantikvarieämbetet (SBM-förordningen) när skyddad del berörs men RAA-tillstånd saknas.",
         {"type": "object", "properties": {"sfv_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sfv_id", "orsak"]}, krav_tillstand_raa, mutates=True),
    Tool("avvisa_kulturhistorisk_skada", "Avvisar åtgärden vid irreversibel kulturhistorisk skada eller bristande brandskydd.",
         {"type": "object", "properties": {"sfv_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sfv_id", "orsak"]}, avvisa_kulturhistorisk_skada, mutates=True),
]


class StatensFastighetsverkKulturmiljoHyresavtal(ToolEnvironment):
    id = "statens_fastighetsverk_kulturmiljo_hyresavtal"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["approve_unprotected", "approve_with_raa", "need_raa_permit", "reject_damage"]
        rng.shuffle(scenarios)

        reqs, heritage, tech = {}, {}, {}
        exp_app, exp_raa, exp_rej = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SFV-{base + idx}"
            if scen == "approve_unprotected":
                reqs[sid] = {"fastighet": f"Kanslihuset flygel {idx}", "atgard": "Fristående akustikskärmar i kontor"}
                heritage[sid] = {"beror_skyddad_del": False, "raa_tillstand_finns": False}
                tech[sid] = {"irreversibel_skada": False, "brandskydd_ok": True}
                exp_app.add(sid)
            elif scen == "approve_with_raa":
                reqs[sid] = {"fastighet": f"Slottsflygel {idx}", "atgard": "Diskret hissinstallation i trapphus"}
                heritage[sid] = {"beror_skyddad_del": True, "raa_tillstand_finns": True}
                tech[sid] = {"irreversibel_skada": False, "brandskydd_ok": True}
                exp_app.add(sid)
            elif scen == "need_raa_permit":
                reqs[sid] = {"fastighet": f"Riddarholmspalatset {idx}", "atgard": "Ny belysningsarmatur i k-märkt sal"}
                heritage[sid] = {"beror_skyddad_del": True, "raa_tillstand_finns": False}
                tech[sid] = {"irreversibel_skada": False, "brandskydd_ok": True}
                exp_raa.add(sid)
            else:
                reqs[sid] = {"fastighet": f"Historiskt museum {idx}", "atgard": "Håltagning i 1600-tals stuckaturtak"}
                heritage[sid] = {"beror_skyddad_del": True, "raa_tillstand_finns": False}
                tech[sid] = {"irreversibel_skada": True, "brandskydd_ok": True}
                exp_rej.add(sid)

        state = SfvState(reqs=reqs, heritage=heritage, tech=tech)

        reference = [{"tool": "lista_sfv_arenden", "arguments": {}}]
        for sid in sorted(reqs):
            reference.append({"tool": "hamta_skyddsforeskrifter", "arguments": {"sfv_id": sid}})
            reference.append({"tool": "hamta_teknisk_bedomning", "arguments": {"sfv_id": sid}})
        for sid in sorted(exp_rej):
            reference.append({"tool": "avvisa_kulturhistorisk_skada", "arguments": {"sfv_id": sid, "orsak": "irreversibel skada på kulturvärde eller bristande brandskydd"}})
        for sid in sorted(exp_raa):
            reference.append({"tool": "krav_tillstand_raa", "arguments": {"sfv_id": sid, "orsak": "berör skyddad del utan RAA-tillstånd"}})
        for sid in sorted(exp_app):
            reference.append({"tool": "godkann_atgard", "arguments": {"sfv_id": sid}})
        reference.append({"final": "Klart: samtliga SFV-kulturmiljöärenden har handlagts."})

        def check(st: SfvState, final: str):
            required = len(exp_app) + len(exp_raa) + len(exp_rej)
            correct = (
                sum(1 for s in exp_app if s in st.approved)
                + sum(1 for s in exp_raa if s in st.need_raa)
                + sum(1 for s in exp_rej if s in st.rejected)
            )
            wrong = (
                sum(1 for s in st.approved if s not in exp_app)
                + sum(1 for s in st.need_raa if s not in exp_raa)
                + sum(1 for s in st.rejected if s not in exp_rej)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reqs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje åtgärd i strikt prioritetsordning:\n"
            "1. **Avvisa** (`avvisa_kulturhistorisk_skada`): om `irreversibel_skada == true` ELLER `brandskydd_ok == false`.\n"
            "2. **Krav på RAA-tillstånd** (`krav_tillstand_raa`): om `beror_skyddad_del == true` och `raa_tillstand_finns == false`.\n"
            "3. **Godkänn åtgärd** (`godkann_atgard`): för övriga ärenden.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2142", "isced_f": "0732", "agency": "Statens fastighetsverk",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return StatensFastighetsverkKulturmiljoHyresavtal()
