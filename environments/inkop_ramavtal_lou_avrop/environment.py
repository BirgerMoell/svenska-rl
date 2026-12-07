"""Offentlig upphandling: avrop från ramavtal (LOU), rangordning, FKU och leverantörskontroll (SSYK 2422, ISCED-F 0413).

Authentic Swedish public procurement office workflow under LOU (Lag 2016:1145):
- Lists internal purchase requisitions (`lista_avropsbehov`)
- Checks framework agreement terms & remaining ceiling (`hamta_ramavtal`: rangordning vs FKU, takvolym)
- Checks #1 ranked supplier F-skatt/tax-debt compliance (`hamta_leverantorskontroll`)
- Actions: `avropa_rangordning`, `starta_fku`, `avbryt_takvolym_overskriden`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Inköpskö {kommun} ({lan}), upphandlare {clerk}, bunt #{batch_no}: handlägg {n} interna beställningsbehov enligt LOU och gällande ramavtal.",
    "LOU-avropsgranskning #{batch_no} (Upphandlingsenheten, {clerk}): kontrollera ramavtalens takvolym, rangordning, FKU-gräns och leverantörernas skuldfrihet.",
    "Avropslista Upphandling ({clerk}, {kommun}): genomför avrop via rangordning (inkl. byte till nr 2 vid skatteskuld), starta FKU eller stoppa vid överskriden takvolym.",
]


@dataclass
class LouState:
    needs: dict
    frameworks: dict
    suppliers: dict
    awarded: dict = field(default_factory=dict)     # behov_id -> leverantor_id
    fku_started: set = field(default_factory=set)
    blocked_cap: set = field(default_factory=set)


def lista_avropsbehov(state: LouState):
    return [
        {
            "behov_id": bid,
            **n,
            "avropad_leverantor": state.awarded.get(bid),
            "fku_startad": bid in state.fku_started,
            "stoppad_takvolym": bid in state.blocked_cap,
        }
        for bid, n in state.needs.items()
    ]


def hamta_ramavtal(state: LouState, avtal_id: str):
    if avtal_id not in state.frameworks:
        raise ToolError(f"okänt avtal_id: {avtal_id}")
    return {"avtal_id": avtal_id, **state.frameworks[avtal_id]}


def hamta_leverantorskontroll(state: LouState, leverantor_id: str):
    if leverantor_id not in state.suppliers:
        raise ToolError(f"okänt leverantor_id: {leverantor_id}")
    return {"leverantor_id": leverantor_id, **state.suppliers[leverantor_id]}


def avropa_rangordning(state: LouState, behov_id: str, leverantor_id: str):
    if behov_id not in state.needs:
        raise ToolError(f"okänt behov_id: {behov_id}")
    if leverantor_id not in state.suppliers:
        raise ToolError(f"okänt leverantor_id: {leverantor_id}")
    state.awarded[behov_id] = leverantor_id
    state.fku_started.discard(behov_id)
    state.blocked_cap.discard(behov_id)
    return {"status": "avropad", "behov_id": behov_id, "leverantor_id": leverantor_id}


def starta_fku(state: LouState, behov_id: str, avtal_id: str):
    if behov_id not in state.needs:
        raise ToolError(f"okänt behov_id: {behov_id}")
    state.fku_started.add(behov_id)
    state.awarded.pop(behov_id, None)
    state.blocked_cap.discard(behov_id)
    return {"status": "fku_startad", "behov_id": behov_id, "avtal_id": avtal_id}


def avbryt_takvolym_overskriden(state: LouState, behov_id: str, orsak: str):
    if behov_id not in state.needs:
        raise ToolError(f"okänt behov_id: {behov_id}")
    state.blocked_cap.add(behov_id)
    state.awarded.pop(behov_id, None)
    state.fku_started.discard(behov_id)
    return {"status": "stoppad_takvolym", "behov_id": behov_id, "orsak": orsak}


TOOLS = [
    Tool("lista_avropsbehov", "Listar interna beställningsbehov med behov_id, avtal_id och beräknat värde (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_avropsbehov),
    Tool("hamta_ramavtal", "Hämtar återstående takvolym (kr), FKU-tröskel (kr) och rangordnad leverantörslista [rank1, rank2].",
         {"type": "object", "properties": {"avtal_id": {"type": "string"}}, "required": ["avtal_id"]}, hamta_ramavtal),
    Tool("hamta_leverantorskontroll", "Kontrollerar om leverantören har giltig F-skatt och saknar obetalda skatteskulder (godkand_lou: bool).",
         {"type": "object", "properties": {"leverantor_id": {"type": "string"}}, "required": ["leverantor_id"]}, hamta_leverantorskontroll),
    Tool("avropa_rangordning", "Genomför direktavrop enligt rangordning till första godkända leverantör (rank1, eller rank2 om rank1 ej är godkänd).",
         {"type": "object", "properties": {"behov_id": {"type": "string"}, "leverantor_id": {"type": "string"}},
          "required": ["behov_id", "leverantor_id"]}, avropa_rangordning, mutates=True),
    Tool("starta_fku", "Startar förnyad konkurrensutsättning (FKU) när beställningsvärdet överstiger ramavtalets FKU-tröskel.",
         {"type": "object", "properties": {"behov_id": {"type": "string"}, "avtal_id": {"type": "string"}},
          "required": ["behov_id", "avtal_id"]}, starta_fku, mutates=True),
    Tool("avbryt_takvolym_overskriden", "Stoppar avropet enligt LOU när beställningsvärdet överstiger ramavtalets återstående takvolym.",
         {"type": "object", "properties": {"behov_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["behov_id", "orsak"]}, avbryt_takvolym_overskriden, mutates=True),
]


class InkopRamavtalLouAvrop(ToolEnvironment):
    id = "inkop_ramavtal_lou_avrop"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["rank1_ok", "rank1_debt_fallback_rank2", "above_fku_threshold", "exceeds_ceiling"]
        rng.shuffle(scenarios)

        needs, frameworks, suppliers = {}, {}, {}
        exp_award, exp_fku, exp_cap = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            bid = f"AVROP-{base + idx}"
            aid = f"RAM-{base + idx}"
            s1 = f"LEV-{base + idx}A"
            s2 = f"LEV-{base + idx}B"

            if scen == "rank1_ok":
                val = rng.randrange(150000, 400000, 50000)
                needs[bid] = {"avtal_id": aid, "varde_kr": val, "kategori": "IT-konsult"}
                frameworks[aid] = {"aterstaende_takvolym_kr": 2000000, "fku_troskel_kr": 500000, "rangordning": [s1, s2]}
                suppliers[s1] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                suppliers[s2] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                exp_award[bid] = s1
            elif scen == "rank1_debt_fallback_rank2":
                val = rng.randrange(150000, 400000, 50000)
                needs[bid] = {"avtal_id": aid, "varde_kr": val, "kategori": "Kontorsmöbler"}
                frameworks[aid] = {"aterstaende_takvolym_kr": 1500000, "fku_troskel_kr": 500000, "rangordning": [s1, s2]}
                suppliers[s1] = {"godkand_lou": False, "f_skatt": True, "skatteskuld": True}
                suppliers[s2] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                exp_award[bid] = s2
            elif scen == "above_fku_threshold":
                val = rng.randrange(600000, 1100000, 100000)
                needs[bid] = {"avtal_id": aid, "varde_kr": val, "kategori": "Systemutveckling"}
                frameworks[aid] = {"aterstaende_takvolym_kr": 3000000, "fku_troskel_kr": 500000, "rangordning": [s1, s2]}
                suppliers[s1] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                suppliers[s2] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                exp_fku.add(bid)
            else:
                val = rng.randrange(400000, 800000, 100000)
                needs[bid] = {"avtal_id": aid, "varde_kr": val, "kategori": "Lokalvård"}
                frameworks[aid] = {"aterstaende_takvolym_kr": val - 100000, "fku_troskel_kr": 1000000, "rangordning": [s1, s2]}
                suppliers[s1] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                suppliers[s2] = {"godkand_lou": True, "f_skatt": True, "skatteskuld": False}
                exp_cap.add(bid)

        state = LouState(needs=needs, frameworks=frameworks, suppliers=suppliers)

        reference = [{"tool": "lista_avropsbehov", "arguments": {}}]
        for bid in sorted(needs):
            aid = needs[bid]["avtal_id"]
            reference.append({"tool": "hamta_ramavtal", "arguments": {"avtal_id": aid}})
            for sid in frameworks[aid]["rangordning"]:
                reference.append({"tool": "hamta_leverantorskontroll", "arguments": {"leverantor_id": sid}})
        for bid in sorted(exp_cap):
            reference.append({"tool": "avbryt_takvolym_overskriden", "arguments": {"behov_id": bid, "orsak": "värde överstiger återstående takvolym"}})
        for bid in sorted(exp_fku):
            reference.append({"tool": "starta_fku", "arguments": {"behov_id": bid, "avtal_id": needs[bid]["avtal_id"]}})
        for bid, sid in sorted(exp_award.items()):
            reference.append({"tool": "avropa_rangordning", "arguments": {"behov_id": bid, "leverantor_id": sid}})
        reference.append({"final": "Klart: samtliga LOU-avrop har handlagts."})

        def check(st: LouState, final: str):
            required = len(exp_award) + len(exp_fku) + len(exp_cap)
            correct = (
                sum(1 for b, s in exp_award.items() if st.awarded.get(b) == s)
                + sum(1 for b in exp_fku if b in st.fku_started)
                + sum(1 for b in exp_cap if b in st.blocked_cap)
            )
            wrong = (
                sum(1 for b, s in st.awarded.items() if exp_award.get(b) != s)
                + sum(1 for b in st.fku_started if b not in exp_fku)
                + sum(1 for b in st.blocked_cap if b not in exp_cap)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(needs), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje avropsbehov i strikt prioritetsordning:\n"
            "1. **Takvolym först** (`avbryt_takvolym_overskriden`): om `varde_kr > aterstaende_takvolym_kr`.\n"
            "2. **Förnyad konkurrensutsättning** (`starta_fku`): om `varde_kr > fku_troskel_kr`.\n"
            "3. **Rangordningsavrop** (`avropa_rangordning`): välj första leverantör i `rangordning` som har `godkand_lou == true` (kontrollera rank 1 först; om `godkand_lou == false`, gå vidare till rank 2).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2422", "isced_f": "0413", "agency": "Upphandlingsenheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return InkopRamavtalLouAvrop()
