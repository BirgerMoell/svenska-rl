"""Kundservice / Reklamation: konsumentköplagen (2022:260), 3-årsfrist, 24 mån omvänd bevisbörda och hävning (SSYK 4225, ISCED-F 0414).

Authentic Swedish retail/e-commerce customer service workflow under Konsumentköplagen (KKL 2022:260):
- Lists customer warranty/defect claims (`lista_reklamationer`)
- Fetches order & age (`hamta_orderhistorik`: months since delivery <= 36; <= 24 -> reversed burden of proof!)
- Fetches service workshop log (`hamta_verkstadslogg`: prior repair attempts >= 2 -> hävning/refund; customer misuse proven?)
- Actions: `avvisa_reklamation`, `godkann_havning_aterbetalning`, `boka_reparation_eller_omleverans`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Reklamationskö #{batch_no} ({kommun}, {lan}), handläggare {clerk}: pröva {n} konsumentreklamationer enligt Konsumentköplagen (2022:260).",
    "KKL-granskning #{batch_no} (Kundservice, {clerk}): kontrollera 36-månaders reklamationsfrist, 24 mån omvänd bevisbörda och hävningsrätt efter 2 misslyckade reparationer.",
    "Ärendelista Reklamation ({clerk}, {kommun}): avvisa preskriberade/handhavandefel, bevilja hävning eller boka avhjälpande/omleverans.",
]


@dataclass
class KklState:
    claims: dict
    orders: dict
    service: dict
    rejected: set = field(default_factory=set)
    refunded: dict = field(default_factory=dict)   # rek_id -> kr
    repaired: set = field(default_factory=set)


def lista_reklamationer(state: KklState):
    return [
        {
            "rek_id": rid,
            **c,
            "avvisad": rid in state.rejected,
            "havning_kr": state.refunded.get(rid),
            "reparation_bokad": rid in state.repaired,
        }
        for rid, c in state.claims.items()
    ]


def hamta_orderhistorik(state: KklState, order_id: str):
    if order_id not in state.orders:
        raise ToolError(f"okänt order_id: {order_id}")
    return {"order_id": order_id, **state.orders[order_id]}


def hamta_verkstadslogg(state: KklState, rek_id: str):
    if rek_id not in state.service:
        raise ToolError(f"okänt rek_id: {rek_id}")
    return {"rek_id": rek_id, **state.service[rek_id]}


def avvisa_reklamation(state: KklState, rek_id: str, orsak: str):
    if rek_id not in state.claims:
        raise ToolError(f"okänt rek_id: {rek_id}")
    state.rejected.add(rek_id)
    state.refunded.pop(rek_id, None)
    state.repaired.discard(rek_id)
    return {"status": "avvisad", "rek_id": rek_id, "orsak": orsak}


def godkann_havning_aterbetalning(state: KklState, rek_id: str, belopp_kr: int):
    if rek_id not in state.claims:
        raise ToolError(f"okänt rek_id: {rek_id}")
    if belopp_kr <= 0:
        raise ToolError("belopp_kr måste vara positivt")
    state.refunded[rek_id] = int(belopp_kr)
    state.rejected.discard(rek_id)
    state.repaired.discard(rek_id)
    return {"status": "havning_godkand", "rek_id": rek_id, "belopp_kr": int(belopp_kr)}


def boka_reparation_eller_omleverans(state: KklState, rek_id: str):
    if rek_id not in state.claims:
        raise ToolError(f"okänt rek_id: {rek_id}")
    state.repaired.add(rek_id)
    state.rejected.discard(rek_id)
    state.refunded.pop(rek_id, None)
    return {"status": "reparation_bokad", "rek_id": rek_id}


TOOLS = [
    Tool("lista_reklamationer", "Listar inkomna kundreklamationer med rek_id, order_id och produkt.",
         {"type": "object", "properties": {}, "required": []}, lista_reklamationer),
    Tool("hamta_orderhistorik", "Hämtar antal månader sedan leverans (manader_sedan_leverans) och inköpspris (pris_kr).",
         {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}, hamta_orderhistorik),
    Tool("hamta_verkstadslogg", "Hämtar antal tidigare avhjälpandeförsök för samma fel (tidigare_reparationer), om yttre åverkan/handhavandefel är bevisat (bevisat_handhavandefel: bool) och om kunden bevisat ursprungsfel vid > 24 mån (kund_bevisat_ursprungsfel: bool).",
         {"type": "object", "properties": {"rek_id": {"type": "string"}}, "required": ["rek_id"]}, hamta_verkstadslogg),
    Tool("avvisa_reklamation", "Avvisar reklamation vid > 36 mån, bevisat handhavandefel, eller 25–36 mån utan bevisat ursprungsfel.",
         {"type": "object", "properties": {"rek_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["rek_id", "orsak"]}, avvisa_reklamation, mutates=True),
    Tool("godkann_havning_aterbetalning", "Godkänner hävning och full återbetalning (`pris_kr`) när samma fel återkommit efter >= 2 tidigare reparationsförsök.",
         {"type": "object", "properties": {"rek_id": {"type": "string"}, "belopp_kr": {"type": "integer"}},
          "required": ["rek_id", "belopp_kr"]}, godkann_havning_aterbetalning, mutates=True),
    Tool("boka_reparation_eller_omleverans", "Bokar kostnadsfritt avhjälpande eller omleverans för godkänd reklamation med < 2 tidigare reparationer.",
         {"type": "object", "properties": {"rek_id": {"type": "string"}}, "required": ["rek_id"]}, boka_reparation_eller_omleverans, mutates=True),
]


class KundserviceReklamationKonsumentkoplagen(ToolEnvironment):
    id = "kundservice_reklamation_konsumentkoplagen"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["repair_under_24m", "refund_after_2_repairs", "reject_over_36m", "reject_misuse"]
        rng.shuffle(scenarios)

        claims, orders, service = {}, {}, {}
        exp_rej, exp_ref, exp_rep = set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            rid = f"REK-{base + idx}"
            oid = f"ORD-{base + idx}"
            price = rng.randrange(1990, 9990, 500)

            if scen == "repair_under_24m":
                claims[rid] = {"order_id": oid, "produkt": "Diskmaskin 60 cm"}
                orders[oid] = {"manader_sedan_leverans": rng.randint(6, 22), "pris_kr": price}
                service[rid] = {"tidigare_reparationer": rng.choice([0, 1]), "bevisat_handhavandefel": False, "kund_bevisat_ursprungsfel": False}
                exp_rep.add(rid)
            elif scen == "refund_after_2_repairs":
                claims[rid] = {"order_id": oid, "produkt": "Bärbar dator 14 tum"}
                orders[oid] = {"manader_sedan_leverans": rng.randint(8, 20), "pris_kr": price}
                service[rid] = {"tidigare_reparationer": 2, "bevisat_handhavandefel": False, "kund_bevisat_ursprungsfel": False}
                exp_ref[rid] = price
            elif scen == "reject_over_36m":
                claims[rid] = {"order_id": oid, "produkt": "Espressomaskin"}
                orders[oid] = {"manader_sedan_leverans": rng.randint(38, 52), "pris_kr": price}
                service[rid] = {"tidigare_reparationer": 0, "bevisat_handhavandefel": False, "kund_bevisat_ursprungsfel": False}
                exp_rej.add(rid)
            else:
                claims[rid] = {"order_id": oid, "produkt": "Mobiltelefon"}
                orders[oid] = {"manader_sedan_leverans": rng.randint(3, 14), "pris_kr": price}
                service[rid] = {"tidigare_reparationer": 0, "bevisat_handhavandefel": True, "kund_bevisat_ursprungsfel": False}
                exp_rej.add(rid)

        state = KklState(claims=claims, orders=orders, service=service)

        reference = [{"tool": "lista_reklamationer", "arguments": {}}]
        for rid in sorted(claims):
            oid = claims[rid]["order_id"]
            reference.append({"tool": "hamta_orderhistorik", "arguments": {"order_id": oid}})
            reference.append({"tool": "hamta_verkstadslogg", "arguments": {"rek_id": rid}})
        for rid in sorted(exp_rej):
            reference.append({"tool": "avvisa_reklamation", "arguments": {"rek_id": rid, "orsak": "utanför 36-månadersfrist eller bevisat handhavandefel"}})
        for rid, amt in sorted(exp_ref.items()):
            reference.append({"tool": "godkann_havning_aterbetalning", "arguments": {"rek_id": rid, "belopp_kr": amt}})
        for rid in sorted(exp_rep):
            reference.append({"tool": "boka_reparation_eller_omleverans", "arguments": {"rek_id": rid}})
        reference.append({"final": "Klart: samtliga reklamationer har prövats enligt Konsumentköplagen."})

        def check(st: KklState, final: str):
            required = len(exp_rej) + len(exp_ref) + len(exp_rep)
            correct = (
                sum(1 for r in exp_rej if r in st.rejected)
                + sum(1 for r, a in exp_ref.items() if st.refunded.get(r) == a)
                + sum(1 for r in exp_rep if r in st.repaired)
            )
            wrong = (
                sum(1 for r in st.rejected if r not in exp_rej)
                + sum(1 for r, a in st.refunded.items() if exp_ref.get(r) != a)
                + sum(1 for r in st.repaired if r not in exp_rep)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(claims), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje reklamation i strikt prioritetsordning:\n"
            "1. **Avvisa** (`avvisa_reklamation`): om `manader_sedan_leverans > 36` ELLER `bevisat_handhavandefel == true` ELLER (`manader_sedan_leverans > 24` och `kund_bevisat_ursprungsfel == false`).\n"
            "2. **Hävning + återbetalning** (`godkann_havning_aterbetalning(pris_kr)`): om godkänd reklamation och `tidigare_reparationer >= 2`.\n"
            "3. **Avhjälpande/omleverans** (`boka_reparation_eller_omleverans`): för övriga godkända reklamationer.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "4225", "isced_f": "0414", "agency": "Kundservice",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KundserviceReklamationKonsumentkoplagen()
