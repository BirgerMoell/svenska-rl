"""Inköpsattest med ramavtal, F-skatt, kassaflödesstopp och budgetavdrag (SSYK 1322, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `1322-05` (Inköps-, logistik- och
transportchefer: "Upprätta och följa upp budgetar för inköps- och
logistikverksamheten samt säkerställa ramavtals- och leverantörsefterlevnad") +
`naiss-se/swedish-personas-v3`.

Deep 8-tool purchasing workflow requiring cross-referencing 4 sources:
- Requisitions (`lista_inkopsanmodan`)
- Cost-center budgets (`hamta_budget`)
- Supplier F-skatt & framework price caps (`hamta_leverantor`)
- Internal CFO/finance inbox (`hamta_inkopsmejl`) — contains a hidden cost-center
  freeze AND a specific approved price exception!
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Inköpskö vecka {week} ({kommun}, {lan}) — ansvarig inköpschef {mgr}: handlägg {n} inkomna inköpsanmodanden innan orderstopp kl. 15:00.",
    "Attestlista #{batch_no} ({mgr}, {kommun}): granska ramavtalspriser, F-skatt, budgetutrymme och eventuella mejlbeslut från ekonomichefen.",
    "Månadens inköpsgenomgång #{batch_no} i {kommun} ({mgr}): kontrollera både inköpssystemet och din inkorg innan beställningar godkänns.",
]


@dataclass
class PurchasingState:
    reqs: dict
    budgets: dict                                       # ks -> kvar_kr
    suppliers: dict
    emails: list
    approved: set = field(default_factory=set)
    rejected: set = field(default_factory=set)
    price_adj: dict = field(default_factory=dict)       # req_id -> max_pris_kr
    budget_esc: dict = field(default_factory=dict)      # req_id -> saknat_belopp_kr


def lista_inkopsanmodan(state: PurchasingState):
    return [
        {
            "anmodan_id": rid,
            **r,
            "godkand": rid in state.approved,
            "avvisad": rid in state.rejected,
            "prisjustering_begard": rid in state.price_adj,
            "budget_eskalerad": rid in state.budget_esc,
        }
        for rid, r in state.reqs.items()
    ]


def hamta_budget(state: PurchasingState, kostnadsstalle: str):
    if kostnadsstalle not in state.budgets:
        raise ToolError(f"okänt kostnadsstalle: {kostnadsstalle}")
    return {"kostnadsstalle": kostnadsstalle, "kvarvarande_budget_kr": state.budgets[kostnadsstalle]}


def hamta_leverantor(state: PurchasingState, leverantor_id: str):
    if leverantor_id not in state.suppliers:
        raise ToolError(f"okänd leverantor_id: {leverantor_id}")
    return {"leverantor_id": leverantor_id, **state.suppliers[leverantor_id]}


def hamta_inkopsmejl(state: PurchasingState):
    return list(state.emails)


def godkann_bestallning(state: PurchasingState, anmodan_id: str):
    if anmodan_id not in state.reqs:
        raise ToolError(f"okänd anmodan_id: {anmodan_id}")
    if anmodan_id in state.approved:
        return {"status": "redan_godkand", "anmodan_id": anmodan_id}
    r = state.reqs[anmodan_id]
    total = r["antal"] * r["apris_kr"]
    ks = r["kostnadsstalle"]
    if total > state.budgets[ks]:
        raise ToolError(f"otillräcklig budget på {ks}: kräver {total} kr, kvar {state.budgets[ks]} kr")
    state.budgets[ks] -= total
    state.approved.add(anmodan_id)
    state.rejected.discard(anmodan_id)
    state.price_adj.pop(anmodan_id, None)
    state.budget_esc.pop(anmodan_id, None)
    return {"status": "godkand", "anmodan_id": anmodan_id, "belopp_kr": total, "ny_kvarvarande_budget_kr": state.budgets[ks]}


def avvisa_anmodan(state: PurchasingState, anmodan_id: str, orsak: str):
    if anmodan_id not in state.reqs:
        raise ToolError(f"okänd anmodan_id: {anmodan_id}")
    state.rejected.add(anmodan_id)
    state.approved.discard(anmodan_id)
    state.price_adj.pop(anmodan_id, None)
    state.budget_esc.pop(anmodan_id, None)
    return {"status": "avvisad", "anmodan_id": anmodan_id, "orsak": orsak}


def begar_prisjustering(state: PurchasingState, anmodan_id: str, max_pris_kr: int):
    if anmodan_id not in state.reqs:
        raise ToolError(f"okänd anmodan_id: {anmodan_id}")
    state.price_adj[anmodan_id] = int(max_pris_kr)
    state.approved.discard(anmodan_id)
    state.rejected.discard(anmodan_id)
    state.budget_esc.pop(anmodan_id, None)
    return {"status": "prisjustering_begard", "anmodan_id": anmodan_id, "max_pris_kr": int(max_pris_kr)}


def eskalera_budgetoverskridning(state: PurchasingState, anmodan_id: str, saknat_belopp_kr: int):
    if anmodan_id not in state.reqs:
        raise ToolError(f"okänd anmodan_id: {anmodan_id}")
    state.budget_esc[anmodan_id] = int(saknat_belopp_kr)
    state.approved.discard(anmodan_id)
    state.rejected.discard(anmodan_id)
    state.price_adj.pop(anmodan_id, None)
    return {"status": "budget_eskalerad", "anmodan_id": anmodan_id, "saknat_belopp_kr": int(saknat_belopp_kr)}


TOOLS = [
    Tool("lista_inkopsanmodan", "Listar inkomna inköpsanmodanden med kostnadsställe, leverantör, antal och à-pris (kr).",
         {"type": "object", "properties": {}, "required": []}, lista_inkopsanmodan),
    Tool("hamta_budget", "Hämtar kvarvarande kvartalsbudget i kr för ett kostnadsställe.",
         {"type": "object", "properties": {"kostnadsstalle": {"type": "string"}}, "required": ["kostnadsstalle"]}, hamta_budget),
    Tool("hamta_leverantor", "Hämtar leverantörens F-skattstatus och högsta avtalade à-pris i ramavtal.",
         {"type": "object", "properties": {"leverantor_id": {"type": "string"}}, "required": ["leverantor_id"]}, hamta_leverantor),
    Tool("hamta_inkopsmejl", "Läser olästa mejl i inköpsinkorgen (kan innehålla inköpsstopp eller godkända prisundantag).",
         {"type": "object", "properties": {}, "required": []}, hamta_inkopsmejl),
    Tool("godkann_bestallning", "Godkänner beställningen och drar beloppet från kostnadsställets budget.",
         {"type": "object", "properties": {"anmodan_id": {"type": "string"}}, "required": ["anmodan_id"]},
         godkann_bestallning, mutates=True),
    Tool("avvisa_anmodan", "Avvisar anmodan vid saknad F-skatt eller aktivt inköpsstopp på kostnadsstället.",
         {"type": "object", "properties": {"anmodan_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["anmodan_id", "orsak"]}, avvisa_anmodan, mutates=True),
    Tool("begar_prisjustering", "Begär prisjustering till ramavtalets maxpris när à-priset överstiger avtalet utan undantag.",
         {"type": "object", "properties": {"anmodan_id": {"type": "string"}, "max_pris_kr": {"type": "integer"}},
          "required": ["anmodan_id", "max_pris_kr"]}, begar_prisjustering, mutates=True),
    Tool("eskalera_budgetoverskridning", "Eskalerar anmodan till ekonomichefen med exakt saknat belopp (`totalbelopp - kvarvarande_budget`).",
         {"type": "object", "properties": {"anmodan_id": {"type": "string"}, "saknat_belopp_kr": {"type": "integer"}},
          "required": ["anmodan_id", "saknat_belopp_kr"]}, eskalera_budgetoverskridning, mutates=True),
]


class InkopschefAvtalBudgetOrder(ToolEnvironment):
    id = "inkopschef_avtal_budget_order"

    def generate(self, rng):
        mgr = sample_persona(rng, split=self._split, employed_only=True)
        cfo = sample_persona(rng, split=self._split, employed_only=True)
        week = rng.randint(2, 50)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        ks_ok = f"KS-{base}1"
        ks_frozen = f"KS-{base}2"
        ks_tight = f"KS-{base}3"

        sup_ok = f"LEV-{base}A"
        sup_nof = f"LEV-{base}B"
        sup_cap = f"LEV-{base}C"

        cap_price = rng.choice([850, 1200, 1500, 2200])
        suppliers = {
            sup_ok: {"namn": "Nordisk Industri AB", "f_skatt_giltig": True, "ramavtal_max_apris_kr": cap_price},
            sup_nof: {"namn": "SnabbGross Direkt", "f_skatt_giltig": False, "ramavtal_max_apris_kr": cap_price},
            sup_cap: {"namn": "Svea Logistikpartner AB", "f_skatt_giltig": True, "ramavtal_max_apris_kr": cap_price},
        }

        # 5 requisitions:
        # 1. approve_exception: price > cap, BUT CFO email explicitly approves price exception!
        # 2. reject_frozen: valid supplier & price, BUT ks_frozen has active freeze in CFO email!
        # 3. reject_fskatt: supplier lacks F-skatt
        # 4. price_over: price > cap with NO exception
        # 5. budget_over: valid supplier & price, exceeds ks_tight remaining budget
        scenarios = ["approve_exception", "reject_frozen", "reject_fskatt", "price_over", "budget_over"]
        rng.shuffle(scenarios)

        reqs = {}
        exp_app, exp_rej, exp_padj, exp_besc = set(), set(), {}, {}
        exc_rid = None

        qty_exc = rng.randint(10, 25)
        exc_price = cap_price + rng.choice([150, 250, 300])
        exc_total = qty_exc * exc_price

        qty_tight = rng.randint(20, 40)
        tight_price = cap_price - 100
        tight_total = qty_tight * tight_price
        tight_budget = tight_total - rng.randrange(4000, 15000, 1000)

        budgets = {
            ks_ok: exc_total + rng.randrange(15000, 40000, 5000),
            ks_frozen: 200000,
            ks_tight: tight_budget,
        }

        for idx, scen in enumerate(scenarios, 1):
            rid = f"INK-{base + idx}"
            if scen == "approve_exception":
                exc_rid = rid
                reqs[rid] = {"kostnadsstalle": ks_ok, "leverantor_id": sup_ok, "antal": qty_exc, "apris_kr": exc_price}
                exp_app.add(rid)
            elif scen == "reject_frozen":
                reqs[rid] = {"kostnadsstalle": ks_frozen, "leverantor_id": sup_ok, "antal": 12, "apris_kr": cap_price - 50}
                exp_rej.add(rid)
            elif scen == "reject_fskatt":
                reqs[rid] = {"kostnadsstalle": ks_ok, "leverantor_id": sup_nof, "antal": 8, "apris_kr": cap_price - 100}
                exp_rej.add(rid)
            elif scen == "price_over":
                reqs[rid] = {"kostnadsstalle": ks_ok, "leverantor_id": sup_cap, "antal": 10, "apris_kr": cap_price + rng.choice([200, 350])}
                exp_padj[rid] = cap_price
            else:
                reqs[rid] = {"kostnadsstalle": ks_tight, "leverantor_id": sup_cap, "antal": qty_tight, "apris_kr": tight_price}
                exp_besc[rid] = tight_total - tight_budget

        emails = [
            {
                "fran": f"{cfo.name} (Ekonomichef)",
                "amne": f"Omedelbart inköpsstopp för {ks_frozen}",
                "text": f"Hej {mgr.name}, p.g.a. kvartalsprognosen råder tillfälligt inköpsstopp på kostnadsställe {ks_frozen}. Alla nya anmodanden på {ks_frozen} ska avvisas.",
            },
            {
                "fran": f"{cfo.name} (Ekonomichef)",
                "amne": f"Godkänt prisundantag för {exc_rid}",
                "text": f"Hej, jag godkänner härmed prisundantag över ramavtalstaket för ärende {exc_rid} ({exc_price} kr/st) då leveransen är driftskritisk.",
            },
        ]

        state = PurchasingState(reqs=reqs, budgets=budgets, suppliers=suppliers, emails=emails)

        reference = [
            {"tool": "lista_inkopsanmodan", "arguments": {}},
            {"tool": "hamta_inkopsmejl", "arguments": {}},
        ]
        for ks in sorted(budgets):
            reference.append({"tool": "hamta_budget", "arguments": {"kostnadsstalle": ks}})
        for sid in sorted(suppliers):
            reference.append({"tool": "hamta_leverantor", "arguments": {"leverantor_id": sid}})
        for rid in sorted(exp_app):
            reference.append({"tool": "godkann_bestallning", "arguments": {"anmodan_id": rid}})
        for rid in sorted(exp_rej):
            reference.append({"tool": "avvisa_anmodan", "arguments": {"anmodan_id": rid, "orsak": "saknad F-skatt eller inköpsstopp"}})
        for rid, mp in sorted(exp_padj.items()):
            reference.append({"tool": "begar_prisjustering", "arguments": {"anmodan_id": rid, "max_pris_kr": mp}})
        for rid, diff in sorted(exp_besc.items()):
            reference.append({"tool": "eskalera_budgetoverskridning", "arguments": {"anmodan_id": rid, "saknat_belopp_kr": diff}})
        reference.append({"final": "Klart: alla inköpsanmodanden har granskats mot ramavtal, F-skatt, budget och ekonomichefens mejl."})

        def check(st: PurchasingState, final: str):
            required = len(exp_app) + len(exp_rej) + len(exp_padj) + len(exp_besc)
            correct = (
                sum(1 for rid in exp_app if rid in st.approved)
                + sum(1 for rid in exp_rej if rid in st.rejected)
                + sum(1 for rid, mp in exp_padj.items() if st.price_adj.get(rid) == mp)
                + sum(1 for rid, diff in exp_besc.items() if st.budget_esc.get(rid) == diff)
            )
            wrong = (
                sum(1 for rid in st.approved if rid not in exp_app)
                + sum(1 for rid in st.rejected if rid not in exp_rej)
                + sum(1 for rid, mp in st.price_adj.items() if exp_padj.get(rid) != mp)
                + sum(1 for rid, diff in st.budget_esc.items() if exp_besc.get(rid) != diff)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(mgr=mgr.name, kommun=mgr.kommun, lan=mgr.lan, n=len(reqs), week=week, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Granska varje inköpsanmodan mot leverantörsregister, budget OCH olästa mejl i inkorgen (i följande prioritetsordning):\n"
            "1. **Avvisa** (`avvisa_anmodan`): om leverantören har `f_skatt_giltig == false` ELLER om kostnadsstället har ett aktivt inköpsstopp enligt mejl från ekonomichefen.\n"
            "2. **Begär prisjustering** (`begar_prisjustering` med `ramavtal_max_apris_kr`): om `apris_kr > ramavtal_max_apris_kr` OCH inget skriftligt prisundantag för det specifika ärendet finns i inkorgen.\n"
            "3. **Eskalera budgetöverskridning** (`eskalera_budgetoverskridning` med exakt `saknat_belopp_kr = antal × apris_kr - kvarvarande_budget_kr`): om totalbeloppet överstiger kostnadsställets kvarvarande budget.\n"
            "4. **Godkänn** (`godkann_bestallning`): om samtliga krav ovan är uppfyllda.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "1322", "isced_f": "1041", "task_catalogue_id": "1322-05",
                  "persona_uuids": [mgr.uuid, cfo.uuid], "level": "hard"},
        )


def create():
    return InkopschefAvtalBudgetOrder()
