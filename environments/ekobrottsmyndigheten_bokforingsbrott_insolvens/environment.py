"""Ekobrottsmyndigheten (EBM): konkursförvaltarberättelse, bokföringsbrott och oredlighet (SSYK 2411, ISCED-F 0421).

Authentic Swedish Economic Crime Authority (Ekobrottsmyndigheten) intake & triage workflow:
- Lists bankruptcy trustee crime reports (`lista_konkursanmalningar`)
- Fetches forensic accounting check (`hamta_ekorevision`: saknad_bokforing_manader >= 6, olovlig_utdelning_kr)
- Fetches tax-agency & insolvency timing (`hamta_skatte_och_insolvens`: grovt_skattebrott: bool)
- Actions: `inled_forundersokning_ebm`, `overlamna_skatteverket`, `avskriv_ej_brott`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "EBM-intag #{batch_no}, Ekobrottsmyndigheten ({kommun}, {lan}), ekorevisor {clerk}: bedöm {n} anmälningar från konkursförvaltare enligt 11 kap. BrB.",
    "Förundersökningstriage #{batch_no} (Ekobrottsmyndigheten, {clerk}): pröva bokföringsbrott (>= 6 mån saknad bokföring), oredlighet mot borgenärer och skattebrott.",
    "Konkursanmälningar EBM ({clerk}, {kommun}): inled förundersökning, överlämna mindre skatteavvikelse till Skatteverket eller avskriv ej brottslig obeståndssituation.",
]


@dataclass
class EbmState:
    reports: dict
    forensic: dict
    tax: dict
    investigate: set = field(default_factory=set)
    refer_skv: set = field(default_factory=set)
    dismissed: set = field(default_factory=set)


def lista_konkursanmalningar(state: EbmState):
    return [
        {
            "ebm_id": eid,
            **r,
            "forundersokning_inledd": eid in state.investigate,
            "overlamnad_skatteverket": eid in state.refer_skv,
            "avskriven": eid in state.dismissed,
        }
        for eid, r in state.reports.items()
    ]


def hamta_ekorevision(state: EbmState, ebm_id: str):
    if ebm_id not in state.forensic:
        raise ToolError(f"okänt ebm_id: {ebm_id}")
    return {"ebm_id": ebm_id, **state.forensic[ebm_id]}


def hamta_skatte_och_insolvens(state: EbmState, ebm_id: str):
    if ebm_id not in state.tax:
        raise ToolError(f"okänt ebm_id: {ebm_id}")
    return {"ebm_id": ebm_id, **state.tax[ebm_id]}


def inled_forundersokning_ebm(state: EbmState, ebm_id: str, brottsmisstanke: str):
    if ebm_id not in state.reports:
        raise ToolError(f"okänt ebm_id: {ebm_id}")
    state.investigate.add(ebm_id)
    state.refer_skv.discard(ebm_id)
    state.dismissed.discard(ebm_id)
    return {"status": "forundersokning_inledd", "ebm_id": ebm_id, "brottsmisstanke": brottsmisstanke}


def overlamna_skatteverket(state: EbmState, ebm_id: str):
    if ebm_id not in state.reports:
        raise ToolError(f"okänt ebm_id: {ebm_id}")
    state.refer_skv.add(ebm_id)
    state.investigate.discard(ebm_id)
    state.dismissed.discard(ebm_id)
    return {"status": "overlamnad_skatteverket", "ebm_id": ebm_id}


def avskriv_ej_brott(state: EbmState, ebm_id: str):
    if ebm_id not in state.reports:
        raise ToolError(f"okänt ebm_id: {ebm_id}")
    state.dismissed.add(ebm_id)
    state.investigate.discard(ebm_id)
    state.refer_skv.discard(ebm_id)
    return {"status": "avskriven", "ebm_id": ebm_id}


TOOLS = [
    Tool("lista_konkursanmalningar", "Listar inkomna konkursförvaltaranmälningar med ebm_id, bolag och konkursdatum.",
         {"type": "object", "properties": {}, "required": []}, lista_konkursanmalningar),
    Tool("hamta_ekorevision", "Hämtar antal månader saknad bokföring (saknad_bokforing_manader) och otillåten tillgångsöverföring vid obestånd (olovlig_overforing_kr).",
         {"type": "object", "properties": {"ebm_id": {"type": "string"}}, "required": ["ebm_id"]}, hamta_ekorevision),
    Tool("hamta_skatte_och_insolvens", "Hämtar skatteundandragande (undandragen_skatt_kr) och om uppsåtlig oriktig uppgift föreligger (oriktig_uppgift: bool).",
         {"type": "object", "properties": {"ebm_id": {"type": "string"}}, "required": ["ebm_id"]}, hamta_skatte_och_insolvens),
    Tool("inled_forundersokning_ebm", "Inleder förundersökning vid EBM vid bokföringsbrott (>= 6 mån), oredlighet (olovlig_overforing_kr >= 100000) eller skattebrott (oriktig_uppgift och undandragen_skatt_kr >= 100000).",
         {"type": "object", "properties": {"ebm_id": {"type": "string"}, "brottsmisstanke": {"type": "string"}},
          "required": ["ebm_id", "brottsmisstanke"]}, inled_forundersokning_ebm, mutates=True),
    Tool("overlamna_skatteverket", "Överlämnar ärendet för administrativt skattetillägg till Skatteverket när oriktig uppgift finns men beloppet < 100 000 kr och inga andra ekobrott föreligger.",
         {"type": "object", "properties": {"ebm_id": {"type": "string"}}, "required": ["ebm_id"]}, overlamna_skatteverket, mutates=True),
    Tool("avskriv_ej_brott", "Avskriver anmälan när ingen misstanke om ekonomisk brottslighet eller skattetillägg föreligger.",
         {"type": "object", "properties": {"ebm_id": {"type": "string"}}, "required": ["ebm_id"]}, avskriv_ej_brott, mutates=True),
]


class EkobrottsmyndighetenBokforingsbrottInsolvens(ToolEnvironment):
    id = "ekobrottsmyndigheten_bokforingsbrott_insolvens"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["ebm_bookkeeping", "ebm_creditor_fraud", "refer_skv_minor", "dismiss_honest_bankruptcy"]
        rng.shuffle(scenarios)

        reports, forensic, tax = {}, {}, {}
        exp_inv, exp_skv, exp_dis = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            eid = f"EBM-{base + idx}"
            reports[eid] = {"bolag": f"NordBygg {idx} AB i konkurs", "konkursar": 2026}

            if scen == "ebm_bookkeeping":
                forensic[eid] = {"saknad_bokforing_manader": rng.randint(7, 16), "olovlig_overforing_kr": 0}
                tax[eid] = {"undandragen_skatt_kr": 0, "oriktig_uppgift": False}
                exp_inv.add(eid)
            elif scen == "ebm_creditor_fraud":
                forensic[eid] = {"saknad_bokforing_manader": 2, "olovlig_overforing_kr": rng.randrange(250000, 900000, 50000)}
                tax[eid] = {"undandragen_skatt_kr": 0, "oriktig_uppgift": False}
                exp_inv.add(eid)
            elif scen == "refer_skv_minor":
                forensic[eid] = {"saknad_bokforing_manader": 1, "olovlig_overforing_kr": 0}
                tax[eid] = {"undandragen_skatt_kr": rng.randrange(25000, 75000, 5000), "oriktig_uppgift": True}
                exp_skv.add(eid)
            else:
                forensic[eid] = {"saknad_bokforing_manader": 0, "olovlig_overforing_kr": 0}
                tax[eid] = {"undandragen_skatt_kr": 0, "oriktig_uppgift": False}
                exp_dis.add(eid)

        state = EbmState(reports=reports, forensic=forensic, tax=tax)

        reference = [{"tool": "lista_konkursanmalningar", "arguments": {}}]
        for eid in sorted(reports):
            reference.append({"tool": "hamta_ekorevision", "arguments": {"ebm_id": eid}})
            reference.append({"tool": "hamta_skatte_och_insolvens", "arguments": {"ebm_id": eid}})
        for eid in sorted(exp_inv):
            reference.append({"tool": "inled_forundersokning_ebm", "arguments": {"ebm_id": eid, "brottsmisstanke": "bokföringsbrott, oredlighet mot borgenärer eller skattebrott"}})
        for eid in sorted(exp_skv):
            reference.append({"tool": "overlamna_skatteverket", "arguments": {"ebm_id": eid}})
        for eid in sorted(exp_dis):
            reference.append({"tool": "avskriv_ej_brott", "arguments": {"ebm_id": eid}})
        reference.append({"final": "Klart: samtliga konkursanmälningar vid EBM har triagerats."})

        def check(st: EbmState, final: str):
            required = len(exp_inv) + len(exp_skv) + len(exp_dis)
            correct = (
                sum(1 for e in exp_inv if e in st.investigate)
                + sum(1 for e in exp_skv if e in st.refer_skv)
                + sum(1 for e in exp_dis if e in st.dismissed)
            )
            wrong = (
                sum(1 for e in st.investigate if e not in exp_inv)
                + sum(1 for e in st.refer_skv if e not in exp_skv)
                + sum(1 for e in st.dismissed if e not in exp_dis)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reports), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Triagera varje konkursanmälan i strikt prioritetsordning:\n"
            "1. **Inled förundersökning** (`inled_forundersokning_ebm`): om `saknad_bokforing_manader >= 6` ELLER `olovlig_overforing_kr >= 100000` ELLER (`oriktig_uppgift == true` och `undandragen_skatt_kr >= 100000`).\n"
            "2. **Överlämna till Skatteverket** (`overlamna_skatteverket`): om `oriktig_uppgift == true` och `undandragen_skatt_kr < 100000`.\n"
            "3. **Avskriv** (`avskriv_ej_brott`): för övriga konkurser utan brottsmisstanke.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2411", "isced_f": "0421", "agency": "Ekobrottsmyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return EkobrottsmyndighetenBokforingsbrottInsolvens()
