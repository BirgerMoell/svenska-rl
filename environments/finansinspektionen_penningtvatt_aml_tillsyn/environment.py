"""Finansinspektionen (FI): penningtvättstillsyn (PTL), kundkännedom (KYC) och sanktionsavgift (SSYK 2413, ISCED-F 0412).

Authentic Swedish Financial Supervisory Authority (Finansinspektionen) AML workflow:
- Lists supervised financial institutions (`lista_fi_tillsynsarenden`)
- Fetches KYC/PEP & beneficial-owner audit results (`hamta_kyc_granskning`)
- Fetches Finanspolisen STR reporting & prior FI remarks (`hamta_fipo_och_historik`)
- Actions: `avsluta_godkand`, `besluta_anmarkning`, `sanktionsavgift_fi`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "AML-tillsynsbunt #{batch_no}, Finansinspektionen ({kommun}, {lan}), finansinspektör {clerk}: pröva {n} institut enligt penningtvättslagen (2017:630).",
    "PTL-granskning #{batch_no} (Finansinspektionen, {clerk}): kontrollera kundkännedom (verklig huvudman/PEP), rapportering till Finanspolisen och sanktionsnivå.",
    "Tillsynslista Finansinspektionen ({clerk}, {kommun}): avsluta godkända institut, meddela anmärkning eller besluta om sanktionsavgift vid allvarliga/systematiska brister.",
]


@dataclass
class FiState:
    firms: dict
    kyc: dict
    fipo: dict
    closed_ok: set = field(default_factory=set)
    remark: set = field(default_factory=set)
    sanction: dict = field(default_factory=dict)  # arende_id -> msek


def lista_fi_tillsynsarenden(state: FiState):
    return [
        {
            "arende_id": aid,
            **f,
            "avslutad_godkand": aid in state.closed_ok,
            "anmarkning": aid in state.remark,
            "sanktionsavgift_msek": state.sanction.get(aid),
        }
        for aid, f in state.firms.items()
    ]


def hamta_kyc_granskning(state: FiState, arende_id: str):
    if arende_id not in state.kyc:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.kyc[arende_id]}


def hamta_fipo_och_historik(state: FiState, institut_id: str):
    if institut_id not in state.fipo:
        raise ToolError(f"okänt institut_id: {institut_id}")
    return {"institut_id": institut_id, **state.fipo[institut_id]}


def avsluta_godkand(state: FiState, arende_id: str):
    if arende_id not in state.firms:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.closed_ok.add(arende_id)
    state.remark.discard(arende_id)
    state.sanction.pop(arende_id, None)
    return {"status": "avslutad_godkand", "arende_id": arende_id}


def besluta_anmarkning(state: FiState, arende_id: str, orsak: str):
    if arende_id not in state.firms:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.remark.add(arende_id)
    state.closed_ok.discard(arende_id)
    state.sanction.pop(arende_id, None)
    return {"status": "anmarkning", "arende_id": arende_id, "orsak": orsak}


def sanktionsavgift_fi(state: FiState, arende_id: str, avgift_msek: int):
    if arende_id not in state.firms:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if avgift_msek <= 0:
        raise ToolError("avgift_msek måste vara positivt")
    state.sanction[arende_id] = int(avgift_msek)
    state.closed_ok.discard(arende_id)
    state.remark.discard(arende_id)
    return {"status": "sanktionsavgift", "arende_id": arende_id, "avgift_msek": int(avgift_msek)}


TOOLS = [
    Tool("lista_fi_tillsynsarenden", "Listar tillsynsärenden med arende_id, institut_id, institutsnamn och årsomsättning (MSEK).",
         {"type": "object", "properties": {}, "required": []}, lista_fi_tillsynsarenden),
    Tool("hamta_kyc_granskning", "Hämtar andel kunder utan verifierad verklig huvudman/PEP (brist_pct) och om riskbedömning saknas.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_kyc_granskning),
    Tool("hamta_fipo_och_historik", "Hämtar antal ej rapporterade misstänkta transaktioner (ej_rapporterade_str) och tidigare FI-anmärkningar.",
         {"type": "object", "properties": {"institut_id": {"type": "string"}}, "required": ["institut_id"]}, hamta_fipo_och_historik),
    Tool("avsluta_godkand", "Avslutar tillsynen utan åtgärd när KYC, riskbedömning och STR-rapportering är godkända.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, avsluta_godkand, mutates=True),
    Tool("besluta_anmarkning", "Meddelar anmärkning utan sanktionsavgift vid mindre brister (brist_pct <= 5, 0 ej_rapporterade_str, 0 tidigare anmärkningar).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, besluta_anmarkning, mutates=True),
    Tool("sanktionsavgift_fi", "Beslutar sanktionsavgift (MSEK) vid allvarliga/systematiska PTL-brister (2 % av omsättning vid 1 bristkategori, 5 % vid >= 2 eller återfall).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "avgift_msek": {"type": "integer"}},
          "required": ["arende_id", "avgift_msek"]}, sanktionsavgift_fi, mutates=True),
]


class FinansinspektionenPenningtvattAmlTillsyn(ToolEnvironment):
    id = "finansinspektionen_penningtvatt_aml_tillsyn"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)
        names = ["NordKredit Bank AB", "SveaBetalning AB", "KronoKapital AB", "SkandiSpar Finans AB"]
        rng.shuffle(names)

        scenarios = ["clean_close", "minor_remark", "sanction_2pct", "sanction_5pct_severe"]
        rng.shuffle(scenarios)

        firms, kyc, fipo = {}, {}, {}
        exp_ok, exp_rem, exp_sanc = set(), set(), {}

        for idx, scen in enumerate(scenarios, 1):
            aid = f"FI-{base + idx}"
            iid = f"INST-{base + idx}"
            oms = rng.randrange(200, 1200, 100)
            firms[aid] = {"institut_id": iid, "institut": names[idx - 1], "omsattning_msek": oms}

            if scen == "clean_close":
                kyc[aid] = {"brist_pct": 0, "riskbedomning_saknas": False}
                fipo[iid] = {"ej_rapporterade_str": 0, "tidigare_anmarkningar": 0}
                exp_ok.add(aid)
            elif scen == "minor_remark":
                kyc[aid] = {"brist_pct": rng.randint(2, 5), "riskbedomning_saknas": False}
                fipo[iid] = {"ej_rapporterade_str": 0, "tidigare_anmarkningar": 0}
                exp_rem.add(aid)
            elif scen == "sanction_2pct":
                kyc[aid] = {"brist_pct": rng.randint(8, 18), "riskbedomning_saknas": False}
                fipo[iid] = {"ej_rapporterade_str": 0, "tidigare_anmarkningar": 0}
                exp_sanc[aid] = round(oms * 0.02)
            else:
                kyc[aid] = {"brist_pct": rng.randint(12, 25), "riskbedomning_saknas": True}
                fipo[iid] = {"ej_rapporterade_str": rng.randint(3, 12), "tidigare_anmarkningar": 1}
                exp_sanc[aid] = round(oms * 0.05)

        state = FiState(firms=firms, kyc=kyc, fipo=fipo)

        reference = [{"tool": "lista_fi_tillsynsarenden", "arguments": {}}]
        for aid in sorted(firms):
            iid = firms[aid]["institut_id"]
            reference.append({"tool": "hamta_kyc_granskning", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_fipo_och_historik", "arguments": {"institut_id": iid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_rem):
            reference.append({"tool": "besluta_anmarkning", "arguments": {"arende_id": aid, "orsak": "mindre KYC-brist utan STR-bortfall"}})
        for aid, msek in sorted(exp_sanc.items()):
            reference.append({"tool": "sanktionsavgift_fi", "arguments": {"arende_id": aid, "avgift_msek": msek}})
        reference.append({"final": "Klart: samtliga PTL-tillsynsärenden vid Finansinspektionen är handlagda."})

        def check(st: FiState, final: str):
            required = len(exp_ok) + len(exp_rem) + len(exp_sanc)
            correct = (
                sum(1 for a in exp_ok if a in st.closed_ok)
                + sum(1 for a in exp_rem if a in st.remark)
                + sum(1 for a, m in exp_sanc.items() if st.sanction.get(a) == m)
            )
            wrong = (
                sum(1 for a in st.closed_ok if a not in exp_ok)
                + sum(1 for a in st.remark if a not in exp_rem)
                + sum(1 for a, m in st.sanction.items() if exp_sanc.get(a) != m)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(firms), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Bedöm varje institut enligt PTL:\n"
            "- **Allvarliga bristkategorier** (räkna hur många som uppfylls):\n"
            "  (a) `brist_pct > 5`, (b) `riskbedomning_saknas == true`, (c) `ej_rapporterade_str > 0`.\n"
            "1. **Godkänd** (`avsluta_godkand`): om `brist_pct == 0`, `riskbedomning_saknas == false` och `ej_rapporterade_str == 0`.\n"
            "2. **Anmärkning** (`besluta_anmarkning`): om 0 allvarliga bristkategorier men `1 <= brist_pct <= 5` och `tidigare_anmarkningar == 0`.\n"
            "3. **Sanktionsavgift** (`sanktionsavgift_fi`): om >= 1 allvarlig bristkategori eller `tidigare_anmarkningar >= 1`:\n"
            "   - `>= 2` allvarliga kategorier ELLER `tidigare_anmarkningar >= 1` -> `round(omsattning_msek × 0.05)` MSEK.\n"
            "   - Exakt 1 allvarlig kategori och 0 tidigare anmärkningar -> `round(omsattning_msek × 0.02)` MSEK.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2413", "isced_f": "0412", "agency": "Finansinspektionen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return FinansinspektionenPenningtvattAmlTillsyn()
