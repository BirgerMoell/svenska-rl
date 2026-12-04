"""Lagerförflyttning och FEFO-plock i svenskt WMS (SSYK 4322, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `4322-06` (Lager- och terminalpersonal:
"Registrerar lagerförflyttningar och uppdaterar lagersaldon i systemet") and
`naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the agent inspects open customer orders and warehouse bin
lots (each with expiry date and stock), executes FEFO (First Expired, First Out) picks
ignoring expired lots, and marks unfillable orders as `restnoterad`. Scored on final state.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

ARTICLES = [
    ("ART-101", "Havredryck 1L (kartong 12 st)"),
    ("ART-204", "Knäckebröd fullkorn (kolli 24 st)"),
    ("ART-309", "Kaffe mellanrost 500g (kolli 12 st)"),
    ("ART-412", "Rapsolja kallpressad (kolli 6 st)"),
    ("ART-518", "Müsli bär (kolli 10 st)"),
]


@dataclass
class WmsState:
    today: str
    orders: dict          # order_id -> {"artikel", "antal", "status"}
    bins: dict            # bin_id -> {"artikel", "saldo", "bast_fore"}
    picks: list = field(default_factory=list)          # [{"order_id", "bin_id", "antal"}]
    backorders: set = field(default_factory=set)       # {order_id}


def lista_ordrar(state: WmsState):
    return [
        {"order_id": oid, **o, "restnoterad": oid in state.backorders}
        for oid, o in state.orders.items()
    ]


def lista_lagerplatser(state: WmsState, artikel: str | None = None):
    rows = [{"lagerplats": bid, **b} for bid, b in state.bins.items()]
    return [r for r in rows if artikel is None or r["artikel"] == artikel]


def plocka_fran_plats(state: WmsState, order_id: str, lagerplats: str, antal: int):
    if order_id not in state.orders:
        raise ToolError(f"order {order_id} finns inte")
    if lagerplats not in state.bins:
        raise ToolError(f"lagerplats {lagerplats} finns inte")
    if antal <= 0:
        raise ToolError("antal måste vara positivt")
    order = state.orders[order_id]
    b = state.bins[lagerplats]
    if b["artikel"] != order["artikel"]:
        raise ToolError(f"fel artikel på {lagerplats}: {b['artikel']} != {order['artikel']}")
    if b["saldo"] < antal:
        raise ToolError(f"otillräckligt saldo på {lagerplats}: {b['saldo']} < {antal}")
    b["saldo"] -= antal
    state.picks.append({"order_id": order_id, "lagerplats": lagerplats, "antal": antal})
    return {"status": "plockat", "lagerplats": lagerplats, "kvar_pa_plats": b["saldo"]}


def markera_restorder(state: WmsState, order_id: str):
    if order_id not in state.orders:
        raise ToolError(f"order {order_id} finns inte")
    state.backorders.add(order_id)
    return {"status": "restnoterad", "order_id": order_id}


TOOLS = [
    Tool("lista_ordrar", "Listar dagens utgående kundordrar.",
         {"type": "object", "properties": {}, "required": []}, lista_ordrar),
    Tool("lista_lagerplatser", "Listar lagerplatser med saldo och bäst-före-datum, valfritt per artikel.",
         {"type": "object", "properties": {"artikel": {"type": "string"}}, "required": []}, lista_lagerplatser),
    Tool("plocka_fran_plats", "Plockar ett antal kolli från en lagerplats till en kundorder och uppdaterar lagersaldot.",
         {"type": "object", "properties": {
             "order_id": {"type": "string"},
             "lagerplats": {"type": "string"},
             "antal": {"type": "integer"},
         }, "required": ["order_id", "lagerplats", "antal"]}, plocka_fran_plats, mutates=True),
    Tool("markera_restorder", "Markerar en order som restnoterad när giltigt lagersaldo inte räcker.",
         {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]},
         markera_restorder, mutates=True),
]


class LagerForflyttningWms(ToolEnvironment):
    id = "lager_forflyttning_wms"

    def generate(self, rng):
        worker = sample_persona(rng, split=self._split, ssyk_prefix=("432", "834"))
        today = dt.date(2026, 6, 1) + dt.timedelta(days=rng.randint(0, 180))
        today_s = today.isoformat()

        chosen_articles = rng.sample(ARTICLES, k=rng.randint(3, 4))
        orders, bins = {}, {}
        expected_picks = {}      # (order_id, bin_id) -> qty
        expected_backorders = set()

        bin_counter = 1
        for idx, (art_id, art_name) in enumerate(chosen_articles, 1):
            oid = f"ORD-{idx:02d}"
            # Create 2-3 bins: possibly one expired, plus 1-2 valid bins with distinct expiry dates
            art_bins = []
            if rng.random() < 0.6:
                bid = f"P{bin_counter:02d}"
                bin_counter += 1
                exp = (today - dt.timedelta(days=rng.randint(2, 20))).isoformat()
                bins[bid] = {"artikel": art_id, "saldo": rng.randint(5, 20), "bast_fore": exp}

            for offset in sorted(rng.sample([10, 25, 45, 75, 110], k=2)):
                bid = f"P{bin_counter:02d}"
                bin_counter += 1
                exp = (today + dt.timedelta(days=offset)).isoformat()
                qty = rng.randint(6, 18)
                bins[bid] = {"artikel": art_id, "saldo": qty, "bast_fore": exp}
                art_bins.append((exp, bid, qty))

            total_valid = sum(q for _, _, q in art_bins)
            # Make ~30% backorder (insufficient valid stock)
            make_short = (idx == len(chosen_articles)) or (rng.random() < 0.25)
            if make_short:
                req = total_valid + rng.randint(3, 12)
                expected_backorders.add(oid)
            else:
                req = rng.randint(max(3, art_bins[0][2] + 1), total_valid)
                rem = req
                for _, bid, q in art_bins:
                    take = min(rem, q)
                    if take > 0:
                        expected_picks[(oid, bid)] = take
                        rem -= take

            orders[oid] = {"artikel": art_id, "beskrivning": art_name, "antal": req}

        state = WmsState(today=today_s, orders=orders, bins=bins)
        reference = [{"tool": "lista_ordrar", "arguments": {}}, {"tool": "lista_lagerplatser", "arguments": {}}]
        for (oid, bid), qty in sorted(expected_picks.items()):
            reference.append({"tool": "plocka_fran_plats", "arguments": {"order_id": oid, "lagerplats": bid, "antal": qty}})
        for oid in sorted(expected_backorders):
            reference.append({"tool": "markera_restorder", "arguments": {"order_id": oid}})
        reference.append({"final": "Klart: ordrar är plockade enligt FEFO och otillräckliga ordrar är restnoterade."})

        def check(st: WmsState, final: str):
            got_picks = {}
            for p in st.picks:
                key = (p["order_id"], p["lagerplats"])
                got_picks[key] = got_picks.get(key, 0) + p["antal"]
            required = len(expected_picks) + len(expected_backorders)
            correct = sum(1 for k, q in expected_picks.items() if got_picks.get(k) == q)
            wrong = sum(1 for k, q in got_picks.items() if expected_picks.get(k) != q)
            correct += sum(1 for oid in expected_backorders if oid in st.backorders)
            wrong += sum(1 for oid in st.backorders if oid not in expected_backorders)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som lager- och terminalpersonal ({worker.name}) i {worker.kommun} ({worker.lan}). "
            f"Dagens datum är **{today_s}**.\n"
            "Hantera dagens kundordrar i lagerhanteringssystemet enligt följande regler:\n"
            "1. Plocka aldrig från lagerplatser där `bast_fore` har passerat (dvs. `bast_fore < dagens datum`).\n"
            "2. För varje order som kan uppfyllas helt av giltigt saldo: plocka enligt **FEFO** (tidigast giltiga "
            "`bast_fore` först; töm den platsen innan du tar från nästa).\n"
            "3. Om det sammanlagda giltiga saldot för en artikel är mindre än orderns `antal`: plocka **ingenting** "
            "för den ordern, utan markera den i stället med `markera_restorder`.\n"
            "4. Avsluta med ett kort meddelande utan verktygsanrop när allt är klart."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=8 + 3 * len(orders),
            meta={
                "ssyk_code": "4322",
                "isced_f": "1041",
                "persona_uuids": [worker.uuid],
                "orders": len(orders),
                "backorders": len(expected_backorders),
            },
        )


def create():
    return LagerForflyttningWms()
