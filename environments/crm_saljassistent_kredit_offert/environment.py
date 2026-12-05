"""CRM-offertkontroll: kreditupplysning, rabattgräns och säljchefsundantag (SSYK 4114, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4114-01` (Marknads- och
försäljningsassistenter: "Administrera kunduppgifter, kreditkontroller och
offerter i CRM-systemet för säljteamet") + `naiss-se/swedish-personas-v3`.

Deep 8-tool CRM workflow requiring cross-referencing 4 sources:
- Open deals (`lista_affarer`)
- Credit check (`hamta_kreditupplysning`)
- Product price list (`hamta_prislista`)
- Sales director email inbox (`hamta_saljchefsmejl` — hidden approved discount exception!)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "CRM-offertkö #{batch_no} hos försäljningsassistent {staff} i {kommun} ({lan}): kontrollera kreditvärdighet, prislista och mejlgodkännanden för {n} företagsaffärer.",
    "Offertgenomgång #{batch_no} ({staff}, {kommun}): verifiera rabattgränsen (max 15 % utan säljchefsmejl), räkna exakt nettopris och kontrollera kreditpoäng före utskick.",
    "Säljsupport {kommun} ({staff}): {n} kundofferter väntar på kreditprövning, förskottskrav eller rabatteskalering innan dagens utskick.",
]


@dataclass
class CrmState:
    deals: dict
    credits: dict
    prices: dict
    emails: list
    sent_quote: dict = field(default_factory=dict)       # affar_id -> totalpris_kr
    prepay_req: dict = field(default_factory=dict)       # affar_id -> totalpris_kr
    rejected_credit: set = field(default_factory=set)
    escalated_disc: set = field(default_factory=set)


def lista_affarer(state: CrmState):
    return [
        {
            "affar_id": aid,
            **d,
            "offert_skickad": state.sent_quote.get(aid),
            "forskott_begart": state.prepay_req.get(aid),
            "avvisad_kredit": aid in state.rejected_credit,
            "rabatt_eskalerad": aid in state.escalated_disc,
        }
        for aid, d in state.deals.items()
    ]


def hamta_kreditupplysning(state: CrmState, org_nr: str):
    if org_nr not in state.credits:
        raise ToolError(f"okänt org_nr: {org_nr}")
    return {"org_nr": org_nr, **state.credits[org_nr]}


def hamta_prislista(state: CrmState):
    return dict(state.prices)


def hamta_saljchefsmejl(state: CrmState):
    return list(state.emails)


def skicka_offert(state: CrmState, affar_id: str, totalpris_kr: int):
    if affar_id not in state.deals:
        raise ToolError(f"okänd affar_id: {affar_id}")
    state.sent_quote[affar_id] = int(totalpris_kr)
    state.prepay_req.pop(affar_id, None)
    state.rejected_credit.discard(affar_id)
    state.escalated_disc.discard(affar_id)
    return {"status": "offert_skickad", "affar_id": affar_id, "totalpris_kr": int(totalpris_kr)}


def begar_forhandsbetalning(state: CrmState, affar_id: str, totalpris_kr: int):
    if affar_id not in state.deals:
        raise ToolError(f"okänd affar_id: {affar_id}")
    state.prepay_req[affar_id] = int(totalpris_kr)
    state.sent_quote.pop(affar_id, None)
    state.rejected_credit.discard(affar_id)
    state.escalated_disc.discard(affar_id)
    return {"status": "forskott_begart", "affar_id": affar_id, "totalpris_kr": int(totalpris_kr)}


def avvisa_kreditrisk(state: CrmState, affar_id: str, orsak: str):
    if affar_id not in state.deals:
        raise ToolError(f"okänd affar_id: {affar_id}")
    state.rejected_credit.add(affar_id)
    state.sent_quote.pop(affar_id, None)
    state.prepay_req.pop(affar_id, None)
    state.escalated_disc.discard(affar_id)
    return {"status": "avvisad", "affar_id": affar_id, "orsak": orsak}


def eskalera_rabatt(state: CrmState, affar_id: str):
    if affar_id not in state.deals:
        raise ToolError(f"okänd affar_id: {affar_id}")
    state.escalated_disc.add(affar_id)
    state.sent_quote.pop(affar_id, None)
    state.prepay_req.pop(affar_id, None)
    state.rejected_credit.discard(affar_id)
    return {"status": "rabatt_eskalerad", "affar_id": affar_id}


TOOLS = [
    Tool("lista_affarer", "Listar aktuella affärsmöjligheter med kundens org_nr, produkt, antal licenser och begärd rabatt (%).",
         {"type": "object", "properties": {}, "required": []}, lista_affarer),
    Tool("hamta_kreditupplysning", "Hämtar kreditpoäng (0–100) och om kunden är i konkurs/rekonstruktion.",
         {"type": "object", "properties": {"org_nr": {"type": "string"}}, "required": ["org_nr"]}, hamta_kreditupplysning),
    Tool("hamta_prislista", "Hämtar ordinarie styckpris i kr för varje produkt.",
         {"type": "object", "properties": {}, "required": []}, hamta_prislista),
    Tool("hamta_saljchefsmejl", "Läser mejl från säljchefen (kan innehålla godkända rabattundantag > 15 % för specifika affar_id).",
         {"type": "object", "properties": {}, "required": []}, hamta_saljchefsmejl),
    Tool("skicka_offert", "Skickar offert med exakt beräknat nettopris (`round(antal * styckpris * (1 - rabatt_pct/100))`) på ordinarie 30-dagarsfaktura.",
         {"type": "object", "properties": {"affar_id": {"type": "string"}, "totalpris_kr": {"type": "integer"}},
          "required": ["affar_id", "totalpris_kr"]}, skicka_offert, mutates=True),
    Tool("begar_forhandsbetalning", "Skickar offert med krav på förskottsbetalning (vid kreditpoäng 40–59 utan konkurs).",
         {"type": "object", "properties": {"affar_id": {"type": "string"}, "totalpris_kr": {"type": "integer"}},
          "required": ["affar_id", "totalpris_kr"]}, begar_forhandsbetalning, mutates=True),
    Tool("avvisa_kreditrisk", "Avvisar affären vid kreditpoäng < 40 eller pågående konkurs/rekonstruktion.",
         {"type": "object", "properties": {"affar_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["affar_id", "orsak"]}, avvisa_kreditrisk, mutates=True),
    Tool("eskalera_rabatt", "Eskalerar till säljchefen när begärd rabatt > 15 % och inget skriftligt mejlgodkännande finns.",
         {"type": "object", "properties": {"affar_id": {"type": "string"}}, "required": ["affar_id"]},
         eskalera_rabatt, mutates=True),
]


class CrmSaljassistentKreditOffert(ToolEnvironment):
    id = "crm_saljassistent_kredit_offert"

    def generate(self, rng):
        staff = sample_persona(rng, split=self._split, employed_only=True)
        director = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        prices = {
            "CRM-Bas": rng.choice([2000, 2500, 3000]),
            "CRM-Pro": rng.choice([4500, 5000, 6000]),
        }

        scenarios = ["ok_exc_disc", "prepay_mid", "reject_low", "escalate_disc"]
        rng.shuffle(scenarios)

        deals, credits = {}, {}
        exp_send, exp_pre, exp_rej, exp_esc = {}, {}, set(), set()
        exc_aid, exc_disc = None, 20

        for idx, scen in enumerate(scenarios, 1):
            aid = f"CRM-{base + idx}"
            org = f"556{base + idx}-{1000 + idx}"
            qty = rng.randint(10, 30)
            prod = rng.choice(["CRM-Bas", "CRM-Pro"])
            unit = prices[prod]

            if scen == "ok_exc_disc":
                exc_aid = aid
                exc_disc = rng.choice([20, 25])
                deals[aid] = {"org_nr": org, "produkt": prod, "antal": qty, "rabatt_pct": exc_disc}
                credits[org] = {"kreditpoang": rng.randint(68, 95), "konkurs_rekonstruktion": False}
                exp_send[aid] = round(qty * unit * (1 - exc_disc / 100))
            elif scen == "prepay_mid":
                disc = rng.choice([0, 5, 10])
                deals[aid] = {"org_nr": org, "produkt": prod, "antal": qty, "rabatt_pct": disc}
                credits[org] = {"kreditpoang": rng.randint(42, 57), "konkurs_rekonstruktion": False}
                exp_pre[aid] = round(qty * unit * (1 - disc / 100))
            elif scen == "reject_low":
                deals[aid] = {"org_nr": org, "produkt": prod, "antal": qty, "rabatt_pct": 10}
                credits[org] = {"kreditpoang": rng.randint(15, 36), "konkurs_rekonstruktion": rng.choice([True, False])}
                exp_rej.add(aid)
            else:
                deals[aid] = {"org_nr": org, "produkt": prod, "antal": qty, "rabatt_pct": rng.choice([20, 25, 30])}
                credits[org] = {"kreditpoang": rng.randint(70, 92), "konkurs_rekonstruktion": False}
                exp_esc.add(aid)

        emails = [
            {
                "fran": f"{director.name} (Säljchef)",
                "amne": f"Godkänd specialrabatt för {exc_aid}",
                "text": f"Hej {staff.name}, jag godkänner {exc_disc} % rabatt på affär {exc_aid} som strategisk referenskund. Kör på!",
            }
        ]

        state = CrmState(deals=deals, credits=credits, prices=prices, emails=emails)

        reference = [
            {"tool": "lista_affarer", "arguments": {}},
            {"tool": "hamta_prislista", "arguments": {}},
            {"tool": "hamta_saljchefsmejl", "arguments": {}},
        ]
        for aid in sorted(deals):
            reference.append({"tool": "hamta_kreditupplysning", "arguments": {"org_nr": deals[aid]["org_nr"]}})
        for aid, pr in sorted(exp_send.items()):
            reference.append({"tool": "skicka_offert", "arguments": {"affar_id": aid, "totalpris_kr": pr}})
        for aid, pr in sorted(exp_pre.items()):
            reference.append({"tool": "begar_forhandsbetalning", "arguments": {"affar_id": aid, "totalpris_kr": pr}})
        for aid in sorted(exp_rej):
            reference.append({"tool": "avvisa_kreditrisk", "arguments": {"affar_id": aid, "orsak": "för låg kreditpoäng eller konkurs"}})
        for aid in sorted(exp_esc):
            reference.append({"tool": "eskalera_rabatt", "arguments": {"affar_id": aid}})
        reference.append({"final": "Klart: alla CRM-offerter har kreditprövats, prisberäknats och handlagts."})

        def check(st: CrmState, final: str):
            required = len(exp_send) + len(exp_pre) + len(exp_rej) + len(exp_esc)
            correct = (
                sum(1 for aid, p in exp_send.items() if st.sent_quote.get(aid) == p)
                + sum(1 for aid, p in exp_pre.items() if st.prepay_req.get(aid) == p)
                + sum(1 for aid in exp_rej if aid in st.rejected_credit)
                + sum(1 for aid in exp_esc if aid in st.escalated_disc)
            )
            wrong = (
                sum(1 for aid, p in st.sent_quote.items() if exp_send.get(aid) != p)
                + sum(1 for aid, p in st.prepay_req.items() if exp_pre.get(aid) != p)
                + sum(1 for aid in st.rejected_credit if aid not in exp_rej)
                + sum(1 for aid in st.escalated_disc if aid not in exp_esc)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(staff=staff.name, kommun=staff.kommun, lan=staff.lan, n=len(deals), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje affär i följande prioritetsordning:\n"
            "1. **Avvisa kreditrisk** (`avvisa_kreditrisk`): om `kreditpoang < 40` ELLER `konkurs_rekonstruktion == true`.\n"
            "2. **Eskalera rabatt** (`eskalera_rabatt`): om krediten är ok, men `rabatt_pct > 15` OCH inget skriftligt godkännande för det specifika `affar_id` finns i säljchefens mejl.\n"
            "3. **Skicka offert eller förskott**: beräkna `totalpris_kr = round(antal × styckpris × (1 - rabatt_pct / 100))`. Anropa `begar_forhandsbetalning` om `40 <= kreditpoang <= 59`, annars `skicka_offert`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "4114", "isced_f": "0415", "task_catalogue_id": "4114-01",
                  "persona_uuids": [staff.uuid, director.uuid], "level": "hard"},
        )


def create():
    return CrmSaljassistentKreditOffert()
