"""HR-avdelning: rekrytering och företrädesrätt till återanställning (25 § LAS) (SSYK 2423, ISCED-F 0413).

Authentic Swedish HR recruitment workflow under LAS (Lag om anställningsskydd 25 §):
- Lists open recruitment requests (`lista_rekryteringar`)
- Checks active 9-month recall priority list (`hamta_las_lista`: anmalt_foretradesratt, manader_sedan_uppsagning <= 9, tillrackliga_kvalifikationer)
- Checks MBL-11 union-consultation requirement for senior/reorg roles (`hamta_mbl_status`)
- Actions: `erbjud_ateranstallning_las`, `begar_mbl_forhandling`, `godkann_extern_rekrytering`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Rekryteringskö HR ({kommun}, {lan}), HR-specialist {clerk}, bunt #{batch_no}: granska {n} rekryteringsbeställningar mot 25 § LAS och 11 § MBL.",
    "LAS-kontroll #{batch_no} (HR-avdelningen, {clerk}): pröva företrädesrätt till återanställning (inom 9 månader + tillräckliga kvalifikationer) före extern annonsering.",
    "HR-beredning #{batch_no} ({clerk}, {kommun}): erbjud återanställning enligt LAS, påkalla MBL-förhandling eller godkänn extern rekrytering.",
]


@dataclass
class HrLasState:
    reqs: dict
    las: dict
    mbl: dict
    recall: dict = field(default_factory=dict)     # rek_id -> kandidat_id
    need_mbl: set = field(default_factory=set)
    external: set = field(default_factory=set)


def lista_rekryteringar(state: HrLasState):
    return [
        {
            "rek_id": rid,
            **r,
            "las_erbjuden_kandidat": state.recall.get(rid),
            "mbl_pakallad": rid in state.need_mbl,
            "extern_godkand": rid in state.external,
        }
        for rid, r in state.reqs.items()
    ]


def hamta_las_lista(state: HrLasState, rek_id: str):
    if rek_id not in state.las:
        raise ToolError(f"okänt rek_id: {rek_id}")
    return {"rek_id": rek_id, **state.las[rek_id]}


def hamta_mbl_status(state: HrLasState, rek_id: str):
    if rek_id not in state.mbl:
        raise ToolError(f"okänt rek_id: {rek_id}")
    return {"rek_id": rek_id, **state.mbl[rek_id]}


def erbjud_ateranstallning_las(state: HrLasState, rek_id: str, kandidat_id: str):
    if rek_id not in state.reqs:
        raise ToolError(f"okänt rek_id: {rek_id}")
    state.recall[rek_id] = kandidat_id
    state.need_mbl.discard(rek_id)
    state.external.discard(rek_id)
    return {"status": "las_erbjuden", "rek_id": rek_id, "kandidat_id": kandidat_id}


def begar_mbl_forhandling(state: HrLasState, rek_id: str):
    if rek_id not in state.reqs:
        raise ToolError(f"okänt rek_id: {rek_id}")
    state.need_mbl.add(rek_id)
    state.recall.pop(rek_id, None)
    state.external.discard(rek_id)
    return {"status": "mbl_pakallad", "rek_id": rek_id}


def godkann_extern_rekrytering(state: HrLasState, rek_id: str):
    if rek_id not in state.reqs:
        raise ToolError(f"okänt rek_id: {rek_id}")
    state.external.add(rek_id)
    state.recall.pop(rek_id, None)
    state.need_mbl.discard(rek_id)
    return {"status": "extern_godkand", "rek_id": rek_id}


TOOLS = [
    Tool("lista_rekryteringar", "Listar öppna rekryteringsbeställningar med rek_id, roll och enhet.",
         {"type": "object", "properties": {}, "required": []}, lista_rekryteringar),
    Tool("hamta_las_lista", "Kontrollerar tidigare uppsagd medarbetare: finns_kandidat, kandidat_id, anmalt_ansprak (bool), manader_sedan_uppsagning (<= 9) och tillrackliga_kvalifikationer (bool).",
         {"type": "object", "properties": {"rek_id": {"type": "string"}}, "required": ["rek_id"]}, hamta_las_lista),
    Tool("hamta_mbl_status", "Kontrollerar om tjänsten är en chefsroll som kräver primär MBL-förhandling före extern rekrytering (kraver_mbl: bool, mbl_klar: bool).",
         {"type": "object", "properties": {"rek_id": {"type": "string"}}, "required": ["rek_id"]}, hamta_mbl_status),
    Tool("erbjud_ateranstallning_las", "Erbjuder återanställning till företrädesberättigad kandidat enligt 25 § LAS.",
         {"type": "object", "properties": {"rek_id": {"type": "string"}, "kandidat_id": {"type": "string"}},
          "required": ["rek_id", "kandidat_id"]}, erbjud_ateranstallning_las, mutates=True),
    Tool("begar_mbl_forhandling", "Påkallar MBL-11 förhandling med facket innan chefsroll annonseras externt.",
         {"type": "object", "properties": {"rek_id": {"type": "string"}}, "required": ["rek_id"]}, begar_mbl_forhandling, mutates=True),
    Tool("godkann_extern_rekrytering", "Godkänner extern annonsering när ingen aktiv LAS-företrädesrätt gäller och MBL är klar.",
         {"type": "object", "properties": {"rek_id": {"type": "string"}}, "required": ["rek_id"]}, godkann_extern_rekrytering, mutates=True),
]


class HrRekryteringLasForetradesratt(ToolEnvironment):
    id = "hr_rekrytering_las_foretradesratt"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["las_recall_hit", "las_expired_external", "mbl_required", "clean_external"]
        rng.shuffle(scenarios)

        reqs, las, mbl = {}, {}, {}
        exp_rec, exp_mbl, exp_ext = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            rid = f"REK-{base + idx}"
            cid = f"KND-{base + idx}"

            if scen == "las_recall_hit":
                reqs[rid] = {"roll": "Ekonomiassistent", "enhet": "Ekonomi"}
                las[rid] = {"finns_kandidat": True, "kandidat_id": cid, "anmalt_ansprak": True, "manader_sedan_uppsagning": rng.randint(2, 8), "tillrackliga_kvalifikationer": True}
                mbl[rid] = {"kraver_mbl": False, "mbl_klar": True}
                exp_rec[rid] = cid
            elif scen == "las_expired_external":
                reqs[rid] = {"roll": "Projektkoordinator", "enhet": "Verksamhetsstöd"}
                las[rid] = {"finns_kandidat": True, "kandidat_id": cid, "anmalt_ansprak": True, "manader_sedan_uppsagning": rng.randint(10, 14), "tillrackliga_kvalifikationer": True}
                mbl[rid] = {"kraver_mbl": False, "mbl_klar": True}
                exp_ext.add(rid)
            elif scen == "mbl_required":
                reqs[rid] = {"roll": "Avdelningschef IT", "enhet": "IT"}
                las[rid] = {"finns_kandidat": False, "kandidat_id": None, "anmalt_ansprak": False, "manader_sedan_uppsagning": 0, "tillrackliga_kvalifikationer": False}
                mbl[rid] = {"kraver_mbl": True, "mbl_klar": False}
                exp_mbl.add(rid)
            else:
                reqs[rid] = {"roll": "Systemutvecklare", "enhet": "Digitalisering"}
                las[rid] = {"finns_kandidat": True, "kandidat_id": cid, "anmalt_ansprak": True, "manader_sedan_uppsagning": 4, "tillrackliga_kvalifikationer": False}
                mbl[rid] = {"kraver_mbl": False, "mbl_klar": True}
                exp_ext.add(rid)

        state = HrLasState(reqs=reqs, las=las, mbl=mbl)

        reference = [{"tool": "lista_rekryteringar", "arguments": {}}]
        for rid in sorted(reqs):
            reference.append({"tool": "hamta_las_lista", "arguments": {"rek_id": rid}})
            reference.append({"tool": "hamta_mbl_status", "arguments": {"rek_id": rid}})
        for rid, cid in sorted(exp_rec.items()):
            reference.append({"tool": "erbjud_ateranstallning_las", "arguments": {"rek_id": rid, "kandidat_id": cid}})
        for rid in sorted(exp_mbl):
            reference.append({"tool": "begar_mbl_forhandling", "arguments": {"rek_id": rid}})
        for rid in sorted(exp_ext):
            reference.append({"tool": "godkann_extern_rekrytering", "arguments": {"rek_id": rid}})
        reference.append({"final": "Klart: samtliga rekryteringar har kontrollerats mot LAS och MBL."})

        def check(st: HrLasState, final: str):
            required = len(exp_rec) + len(exp_mbl) + len(exp_ext)
            correct = (
                sum(1 for r, c in exp_rec.items() if st.recall.get(r) == c)
                + sum(1 for r in exp_mbl if r in st.need_mbl)
                + sum(1 for r in exp_ext if r in st.external)
            )
            wrong = (
                sum(1 for r, c in st.recall.items() if exp_rec.get(r) != c)
                + sum(1 for r in st.need_mbl if r not in exp_mbl)
                + sum(1 for r in st.external if r not in exp_ext)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reqs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje rekryteringsbeställning i strikt prioritetsordning:\n"
            "1. **Företrädesrätt (25 § LAS)** (`erbjud_ateranstallning_las`): om `finns_kandidat == true`, `anmalt_ansprak == true`, `manader_sedan_uppsagning <= 9` och `tillrackliga_kvalifikationer == true`.\n"
            "2. **MBL-förhandling** (`begar_mbl_forhandling`): om `kraver_mbl == true` och `mbl_klar == false`.\n"
            "3. **Godkänn extern rekrytering** (`godkann_extern_rekrytering`): i övriga fall.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2423", "isced_f": "0413", "agency": "HR-avdelning",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return HrRekryteringLasForetradesratt()
