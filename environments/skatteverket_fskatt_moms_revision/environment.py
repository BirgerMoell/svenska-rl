"""Skatteverket: företagsrevision, F-skattåterkallelse och efterbeskattning moms (SSYK 3352, ISCED-F 0421).

Authentic Swedish government agency workflow (Skatteverket — Företagsbeskattning):
Cross-references audited companies (`lista_foretag`) against:
- Tax-account arrears & unfiled returns (`hamta_skattekonto`)
- Declared VAT vs bank-verified sales (`hamta_momsunderlag`)
Decides F-tax approval (`godkann_fskatt`), F-tax revocation (`aterkalla_fskatt`),
VAT reassessment (`besluta_moms_efterbeskattning(belopp_kr)`), or bookkeeping
audit request (`begar_bokforing`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Företagskontroll Skatteverket ({kommun}, {lan}), skatterevisor {auditor}, bunt #{batch_no}: granska {n} bolag avseende F-skatt och momsdeklaration enligt SFL.",
    "Revisionsuppdrag Skatteverket #{batch_no} ({auditor}, {kommun}): stäm av skattekonto, saknade deklarationer och redovisad utgående moms (25 %) mot bankinsättningar.",
    "F-skatt och momsrevision Skatteverket ({auditor}, {kommun}): fatta beslut om godkännande, återkallelse av F-skatt, momsefterbeskattning eller föreläggande om bokföring.",
]


@dataclass
class SkvCorpState:
    companies: dict
    accounts: dict
    vat_data: dict
    approved: set = field(default_factory=set)
    revoked_f: set = field(default_factory=set)
    vat_reassessed: dict = field(default_factory=dict)   # arende_id -> saknad_moms_kr
    books_req: set = field(default_factory=set)


def lista_foretag(state: SkvCorpState):
    return [
        {
            "arende_id": aid,
            **c,
            "godkant": aid in state.approved,
            "fskatt_aterkallad": aid in state.revoked_f,
            "efterbeskattad_moms_kr": state.vat_reassessed.get(aid),
            "bokforing_begard": aid in state.books_req,
        }
        for aid, c in state.companies.items()
    ]


def hamta_skattekonto(state: SkvCorpState, org_nr: str):
    if org_nr not in state.accounts:
        raise ToolError(f"okänt org_nr: {org_nr}")
    return {"org_nr": org_nr, **state.accounts[org_nr]}


def hamta_momsunderlag(state: SkvCorpState, arende_id: str):
    if arende_id not in state.vat_data:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.vat_data[arende_id]}


def godkann_utan_anmarkning(state: SkvCorpState, arende_id: str):
    if arende_id not in state.companies:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.approved.add(arende_id)
    state.revoked_f.discard(arende_id)
    state.vat_reassessed.pop(arende_id, None)
    state.books_req.discard(arende_id)
    return {"status": "godkant", "arende_id": arende_id}


def aterkalla_fskatt(state: SkvCorpState, arende_id: str, orsak: str):
    if arende_id not in state.companies:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.revoked_f.add(arende_id)
    state.approved.discard(arende_id)
    return {"status": "fskatt_aterkallad", "arende_id": arende_id, "orsak": orsak}


def besluta_moms_efterbeskattning(state: SkvCorpState, arende_id: str, saknad_moms_kr: int):
    if arende_id not in state.companies:
        raise ToolError(f"okänd arende_id: {arende_id}")
    if saknad_moms_kr <= 0:
        raise ToolError("saknad_moms_kr måste vara positivt")
    state.vat_reassessed[arende_id] = int(saknad_moms_kr)
    state.approved.discard(arende_id)
    return {"status": "efterbeskattad", "arende_id": arende_id, "saknad_moms_kr": int(saknad_moms_kr)}


def begar_bokforing(state: SkvCorpState, arende_id: str):
    if arende_id not in state.companies:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.books_req.add(arende_id)
    state.approved.discard(arende_id)
    return {"status": "bokforing_begard", "arende_id": arende_id}


TOOLS = [
    Tool("lista_foretag", "Listar granskade företag med org_nr och företagsnamn.",
         {"type": "object", "properties": {}, "required": []}, lista_foretag),
    Tool("hamta_skattekonto", "Hämtar skatteskuld hos Kronofogden (kr) och antal ej inlämnade skattedeklarationer.",
         {"type": "object", "properties": {"org_nr": {"type": "string"}}, "required": ["org_nr"]}, hamta_skattekonto),
    Tool("hamta_momsunderlag", "Hämtar bankverifierad momspliktig omsättning exkl. moms (25 % momssats), redovisad utgående moms (kr) och om bokföring inkommit.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_momsunderlag),
    Tool("godkann_utan_anmarkning", "Avslutar granskningen utan anmärkning när F-skatt och moms stämmer.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         godkann_utan_anmarkning, mutates=True),
    Tool("aterkalla_fskatt", "Återkallar godkännande för F-skatt enligt 9 kap. 4 § SFL vid skatteskuld >= 20 000 kr eller >= 2 ej inlämnade deklarationer.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, aterkalla_fskatt, mutates=True),
    Tool("besluta_moms_efterbeskattning", "Beslutar om efterbeskattning av saknad utgående moms (`round(0.25 * omsattning) - redovisad_moms`).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "saknad_moms_kr": {"type": "integer"}},
          "required": ["arende_id", "saknad_moms_kr"]}, besluta_moms_efterbeskattning, mutates=True),
    Tool("begar_bokforing", "Förelägger bolaget att inkomma med komplett bokföring när `bokforing_inkommen == false`.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         begar_bokforing, mutates=True),
]


class SkatteverketFskattMomsRevision(ToolEnvironment):
    id = "skatteverket_fskatt_moms_revision"

    def generate(self, rng):
        auditor = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["ok_clean", "revoke_fskatt_debt", "vat_reassess", "need_books"]
        rng.shuffle(scenarios)

        companies, accounts, vat_data = {}, {}, {}
        exp_ok, exp_rev, exp_vat, exp_books = set(), set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"REV-{base + idx}"
            org = f"556{base + idx}-{2000 + idx}"
            companies[aid] = {"org_nr": org, "bolag": f"{auditor.kommun} Entreprenad {idx} AB"}

            if scen == "ok_clean":
                sales = rng.randrange(400000, 900000, 20000)
                accounts[org] = {"skatteskuld_kfm_kr": 0, "saknade_deklarationer": 0}
                vat_data[aid] = {"bokforing_inkommen": True, "verifierad_omsattning_kr": sales, "redovisad_utgaende_moms_kr": round(0.25 * sales)}
                exp_ok.add(aid)
            elif scen == "revoke_fskatt_debt":
                sales = 500000
                accounts[org] = {"skatteskuld_kfm_kr": rng.randrange(35000, 120000, 5000), "saknade_deklarationer": rng.choice([1, 2, 3])}
                vat_data[aid] = {"bokforing_inkommen": True, "verifierad_omsattning_kr": sales, "redovisad_utgaende_moms_kr": round(0.25 * sales)}
                exp_rev.add(aid)
            elif scen == "vat_reassess":
                sales = rng.randrange(600000, 1200000, 40000)
                true_vat = round(0.25 * sales)
                under = rng.randrange(20000, 65000, 5000)
                accounts[org] = {"skatteskuld_kfm_kr": 0, "saknade_deklarationer": 0}
                vat_data[aid] = {"bokforing_inkommen": True, "verifierad_omsattning_kr": sales, "redovisad_utgaende_moms_kr": true_vat - under}
                exp_vat[aid] = under
            else:
                accounts[org] = {"skatteskuld_kfm_kr": 0, "saknade_deklarationer": 0}
                vat_data[aid] = {"bokforing_inkommen": False, "verifierad_omsattning_kr": None, "redovisad_utgaende_moms_kr": 45000}
                exp_books.add(aid)

        state = SkvCorpState(companies=companies, accounts=accounts, vat_data=vat_data)

        reference = [{"tool": "lista_foretag", "arguments": {}}]
        for aid in sorted(companies):
            reference.append({"tool": "hamta_skattekonto", "arguments": {"org_nr": companies[aid]["org_nr"]}})
            reference.append({"tool": "hamta_momsunderlag", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_ok):
            reference.append({"tool": "godkann_utan_anmarkning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_rev):
            reference.append({"tool": "aterkalla_fskatt", "arguments": {"arende_id": aid, "orsak": "skatteskuld hos KFM eller saknade deklarationer"}})
        for aid, v in sorted(exp_vat.items()):
            reference.append({"tool": "besluta_moms_efterbeskattning", "arguments": {"arende_id": aid, "saknad_moms_kr": v}})
        for aid in sorted(exp_books):
            reference.append({"tool": "begar_bokforing", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: företagsrevisionen avseende F-skatt och moms är slutförd."})

        def check(st: SkvCorpState, final: str):
            required = len(exp_ok) + len(exp_rev) + len(exp_vat) + len(exp_books)
            correct = (
                sum(1 for aid in exp_ok if aid in st.approved)
                + sum(1 for aid in exp_rev if aid in st.revoked_f)
                + sum(1 for aid, v in exp_vat.items() if st.vat_reassessed.get(aid) == v)
                + sum(1 for aid in exp_books if aid in st.books_req)
            )
            wrong = (
                sum(1 for aid in st.approved if aid not in exp_ok)
                + sum(1 for aid in st.revoked_f if aid not in exp_rev)
                + sum(1 for aid, v in st.vat_reassessed.items() if exp_vat.get(aid) != v)
                + sum(1 for aid in st.books_req if aid not in exp_books)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=auditor.kommun, lan=auditor.lan, auditor=auditor.name, n=len(companies), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje bolag i följande ordning:\n"
            "1. **Återkalla F-skatt** (`aterkalla_fskatt`): om `skatteskuld_kfm_kr >= 20000` ELLER `saknade_deklarationer >= 2`.\n"
            "2. **Begär bokföring** (`begar_bokforing`): om `bokforing_inkommen == false`.\n"
            "3. **Momsavstämning** (om bokföring inkommit): beräkna förväntad utgående moms = `round(0.25 × verifierad_omsattning_kr)`. Om `forvantad_moms > redovisad_utgaende_moms_kr` -> `besluta_moms_efterbeskattning` med differensen `saknad_moms_kr`.\n"
            "4. Om inga brister föreligger enligt 1–3 -> `godkann_utan_anmarkning`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "3352", "isced_f": "0421", "agency": "Skatteverket",
                  "persona_uuids": [auditor.uuid], "level": "hard"},
        )


def create():
    return SkatteverketFskattMomsRevision()
