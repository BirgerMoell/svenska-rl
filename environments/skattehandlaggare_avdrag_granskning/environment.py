"""Skattegranskning av deklarationsavdrag, KU och bilagor (SSYK 3352, ISCED-F 0421).

Grounded in `task_catalogue` blueprint `3352-01` (Skattehandläggare: "Granska
inkomster och avdrag i deklarationer för privatpersoner och företag mot
kontrolluppgifter och underlag") + `naiss-se/swedish-personas-v3`.

Deep 8-tool tax-audit workflow requiring cross-referencing 4 sources:
- Tax return queue (`lista_deklarationer`)
- Employer control statements (`hamta_kontrolluppgift`)
- Submitted receipts & verifications (`hamta_bilagor`)
- Skatteverket deduction rules (`hamta_avdragsregler`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Granskningskö inkomstdeklaration #{batch_no} ({kommun}, {lan}) — handläggare {clerk}: pröva yrkade reseavdrag mot kontrolluppgifter, bilagor och Skatteverkets regler.",
    "Urvalsärenden beskattningsår {year} ({clerk}, {kommun}): {n} deklarationer har flaggats för manuell avdragskontroll.",
    "Skattekontroll #{batch_no} ({kommun}, {clerk}): stäm av deklarerade inkomster och reseavdrag mot arbetsgivarens kontrolluppgift och inskickade kvitton.",
]


@dataclass
class TaxAuditState:
    returns: dict
    ku: dict
    docs: dict
    rules: dict
    approved: set = field(default_factory=set)
    adjusted: dict = field(default_factory=dict)          # arende_id -> godkant_avdrag_kr
    info_requested: set = field(default_factory=set)
    surcharge_flagged: set = field(default_factory=set)


def lista_deklarationer(state: TaxAuditState):
    return [
        {
            "arende_id": aid,
            **r,
            "godkand": aid in state.approved,
            "justerat_avdrag_kr": state.adjusted.get(aid),
            "komplettering_begard": aid in state.info_requested,
            "skattetillagg_utreds": aid in state.surcharge_flagged,
        }
        for aid, r in state.returns.items()
    ]


def hamta_kontrolluppgift(state: TaxAuditState, person_id: str):
    if person_id not in state.ku:
        raise ToolError(f"saknar kontrolluppgift för {person_id}")
    return {"person_id": person_id, **state.ku[person_id]}


def hamta_bilagor(state: TaxAuditState, arende_id: str):
    if arende_id not in state.docs:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.docs[arende_id]}


def hamta_avdragsregler(state: TaxAuditState):
    return dict(state.rules)


def godkann_deklaration(state: TaxAuditState, arende_id: str):
    if arende_id not in state.returns:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.adjusted.pop(arende_id, None)
    state.info_requested.discard(arende_id)
    state.surcharge_flagged.discard(arende_id)
    return {"status": "godkand", "arende_id": arende_id}


def justera_avdrag(state: TaxAuditState, arende_id: str, godkant_avdrag_kr: int):
    if arende_id not in state.returns:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if godkant_avdrag_kr < 0:
        raise ToolError("godkant_avdrag_kr får inte vara negativt")
    state.adjusted[arende_id] = int(godkant_avdrag_kr)
    state.approved.discard(arende_id)
    state.info_requested.discard(arende_id)
    state.surcharge_flagged.discard(arende_id)
    return {"status": "justerad", "arende_id": arende_id, "godkant_avdrag_kr": int(godkant_avdrag_kr)}


def begar_komplettering(state: TaxAuditState, arende_id: str, orsak: str):
    if arende_id not in state.returns:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.info_requested.add(arende_id)
    state.approved.discard(arende_id)
    state.adjusted.pop(arende_id, None)
    state.surcharge_flagged.discard(arende_id)
    return {"status": "komplettering_begard", "arende_id": arende_id, "orsak": orsak}


def skicka_skattetillagg_utredning(state: TaxAuditState, arende_id: str, orsak: str):
    if arende_id not in state.returns:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.surcharge_flagged.add(arende_id)
    state.approved.discard(arende_id)
    state.adjusted.pop(arende_id, None)
    state.info_requested.discard(arende_id)
    return {"status": "skattetillagg_utreds", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_deklarationer", "Listar flaggade deklarationer med person_id, deklarerad lön och yrkat reseavdrag (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_deklarationer),
    Tool("hamta_kontrolluppgift", "Hämtar arbetsgivarens kontrolluppgift (utbetald lön, tjänstebil/förmånsbil).",
         {"type": "object", "properties": {"person_id": {"type": "string"}}, "required": ["person_id"]}, hamta_kontrolluppgift),
    Tool("hamta_bilagor", "Hämtar inskickade reseunderlag (styrkt körsträcka i mil, tidsvinst i timmar, om körjournal finns).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_bilagor),
    Tool("hamta_avdragsregler", "Hämtar årets gällande regler för reseavdrag (kr/mil egen bil, kr/mil förmånsbil, beloppsgräns och minsta tidsvinst).",
         {"type": "object", "properties": {}, "required": []}, hamta_avdragsregler),
    Tool("godkann_deklaration", "Godkänner deklarationen utan ändring när inkomst och yrkat avdrag stämmer exakt.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         godkann_deklaration, mutates=True),
    Tool("justera_avdrag", "Fastställer korrekt reseavdrag (efter ev. 11 000 kr-avräkning eller 0 kr om villkor ej uppfylls) när yrkat belopp avviker.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "godkant_avdrag_kr": {"type": "integer"}},
          "required": ["arende_id", "godkant_avdrag_kr"]}, justera_avdrag, mutates=True),
    Tool("begar_komplettering", "Begär kompletterande körjournal när underlag saknas och ingen oriktig löneuppgift föreligger.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, begar_komplettering, mutates=True),
    Tool("skicka_skattetillagg_utredning", "Skickar ärendet till utredning om skattetillägg vid oredovisad lön gentemot kontrolluppgift.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, skicka_skattetillagg_utredning, mutates=True),
]


class SkattehandlaggareAvdragGranskning(ToolEnvironment):
    id = "skattehandlaggare_avdrag_granskning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        year = rng.choice([2024, 2025])
        base = rng.randint(200, 880)

        rules = {
            "egen_bil_kr_per_mil": 25,
            "formansbil_kr_per_mil": 12,
            "beloppsgrans_kr": 11000,
            "minsta_tidsvinst_timmar": 2.0,
        }

        scenarios = ["exact_ok", "adjust_formansbil", "adjust_no_timesave", "missing_log", "underreported_income"]
        rng.shuffle(scenarios)

        returns, ku, docs = {}, {}, {}
        exp_ok, exp_adj, exp_info, exp_sur = set(), {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"SKV-{base + idx}"
            pid = f"PER-{base + idx}"
            taxpayer = sample_persona(rng, split=self._split)
            sal = rng.randrange(360000, 680000, 10000)

            if scen == "exact_ok":
                mil = rng.randrange(700, 1400, 100)
                allowed = max(0, mil * 25 - 11000)
                returns[aid] = {"person_id": pid, "namn": taxpayer.name, "deklarerad_lon_kr": sal, "yrkat_reseavdrag_kr": allowed}
                ku[pid] = {"ku_lon_kr": sal, "har_formansbil": False}
                docs[aid] = {"korjournal_bifogad": True, "styrkt_korstracka_mil": mil, "tidsvinst_timmar": rng.choice([2.0, 2.5, 3.0])}
                exp_ok.add(aid)
            elif scen == "adjust_formansbil":
                mil = rng.randrange(1100, 1800, 100)
                claimed = mil * 25 - 11000  # taxpayer mistakenly used 25 kr/mil despite company car!
                allowed = max(0, mil * 12 - 11000)
                returns[aid] = {"person_id": pid, "namn": taxpayer.name, "deklarerad_lon_kr": sal, "yrkat_reseavdrag_kr": claimed}
                ku[pid] = {"ku_lon_kr": sal, "har_formansbil": True}
                docs[aid] = {"korjournal_bifogad": True, "styrkt_korstracka_mil": mil, "tidsvinst_timmar": 2.5}
                exp_adj[aid] = allowed
            elif scen == "adjust_no_timesave":
                mil = rng.randrange(700, 1100, 100)
                claimed = mil * 25 - 11000
                returns[aid] = {"person_id": pid, "namn": taxpayer.name, "deklarerad_lon_kr": sal, "yrkat_reseavdrag_kr": claimed}
                ku[pid] = {"ku_lon_kr": sal, "har_formansbil": False}
                docs[aid] = {"korjournal_bifogad": True, "styrkt_korstracka_mil": mil, "tidsvinst_timmar": rng.choice([1.0, 1.5])}
                exp_adj[aid] = 0
            elif scen == "missing_log":
                returns[aid] = {"person_id": pid, "namn": taxpayer.name, "deklarerad_lon_kr": sal, "yrkat_reseavdrag_kr": 18500}
                ku[pid] = {"ku_lon_kr": sal, "har_formansbil": False}
                docs[aid] = {"korjournal_bifogad": False, "styrkt_korstracka_mil": None, "tidsvinst_timmar": 2.5}
                exp_info.add(aid)
            else:
                diff = rng.randrange(40000, 120000, 10000)
                returns[aid] = {"person_id": pid, "namn": taxpayer.name, "deklarerad_lon_kr": sal - diff, "yrkat_reseavdrag_kr": 14000}
                ku[pid] = {"ku_lon_kr": sal, "har_formansbil": False}
                docs[aid] = {"korjournal_bifogad": True, "styrkt_korstracka_mil": 1000, "tidsvinst_timmar": 2.5}
                exp_sur.add(aid)

        state = TaxAuditState(returns=returns, ku=ku, docs=docs, rules=rules)

        reference = [
            {"tool": "lista_deklarationer", "arguments": {}},
            {"tool": "hamta_avdragsregler", "arguments": {}},
        ]
        for aid in sorted(returns):
            pid = returns[aid]["person_id"]
            reference.append({"tool": "hamta_kontrolluppgift", "arguments": {"person_id": pid}})
            reference.append({"tool": "hamta_bilagor", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "godkann_deklaration", "arguments": {"arende_id": aid}})
        for aid, val in sorted(exp_adj.items()):
            reference.append({"tool": "justera_avdrag", "arguments": {"arende_id": aid, "godkant_avdrag_kr": val}})
        for aid in sorted(exp_info):
            reference.append({"tool": "begar_komplettering", "arguments": {"arende_id": aid, "orsak": "körjournal saknas"}})
        for aid in sorted(exp_sur):
            reference.append({"tool": "skicka_skattetillagg_utredning", "arguments": {"arende_id": aid, "orsak": "deklarerad lön understiger KU"}})
        reference.append({"final": "Klart: samtliga deklarationsärenden är granskade och beslutade."})

        def check(st: TaxAuditState, final: str):
            required = len(exp_ok) + len(exp_adj) + len(exp_info) + len(exp_sur)
            correct = (
                sum(1 for aid in exp_ok if aid in st.approved)
                + sum(1 for aid, v in exp_adj.items() if st.adjusted.get(aid) == v)
                + sum(1 for aid in exp_info if aid in st.info_requested)
                + sum(1 for aid in exp_sur if aid in st.surcharge_flagged)
            )
            wrong = (
                sum(1 for aid in st.approved if aid not in exp_ok)
                + sum(1 for aid, v in st.adjusted.items() if exp_adj.get(aid) != v)
                + sum(1 for aid in st.info_requested if aid not in exp_info)
                + sum(1 for aid in st.surcharge_flagged if aid not in exp_sur)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(clerk=clerk.name, kommun=clerk.kommun, lan=clerk.lan, n=len(returns), batch_no=batch_no, year=year)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje ärende i följande prioritetsordning:\n"
            "1. **Skattetilläggsutredning** (`skicka_skattetillagg_utredning`): om `deklarerad_lon_kr < ku_lon_kr`.\n"
            "2. **Begär komplettering** (`begar_komplettering`): om lönen stämmer men `korjournal_bifogad == false`.\n"
            "3. **Beräkna berättigat reseavdrag**: om `tidsvinst_timmar < minsta_tidsvinst_timmar` är berättigat avdrag `0` kr. Annars använd schablonen för förmånsbil (`formansbil_kr_per_mil`) om `har_formansbil == true`, annars `egen_bil_kr_per_mil`, och dra av `beloppsgrans_kr` (lägst 0 kr).\n"
            "4. Anropa `godkann_deklaration` om yrkat avdrag == berättigat avdrag, annars `justera_avdrag` med exakt berättigat belopp.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "3352", "isced_f": "0421", "task_catalogue_id": "3352-01",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SkattehandlaggareAvdragGranskning()
