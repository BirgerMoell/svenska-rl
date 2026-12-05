"""Optiker: ögonmätning, ögonläkarremiss och glasbeställning (SSYK 2284, ISCED-F 0916).

Grounded in `task_catalogue` blueprint `2284-06` (Optiker: "Utföra
synundersökning, upptäcka patologiska fynd för ögonläkarremiss och beställa
glas från eget lager eller sliperi") + `naiss-se/swedish-personas-v3`.

Deep 7-tool optometry workflow requiring cross-referencing 4 tables:
- Completed eye exams (`lista_synundersokningar`)
- Clinical eye measurements: IOP, flashes/floaters, refraction (`hamta_ogonmatning`)
- Local lens stock (`lista_lagerglas`)
- External lab/supplier price list (`hamta_sliperipris`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Dagens synundersökningar #{batch_no} hos optiker {opt} i {kommun} ({lan}): avgör vilka kunder som ska remitteras till ögonläkare och beställ rätt glas.",
    "Order- och remisslista optikbutiken i {kommun} ({opt}): kontrollera ögontryck (IOP), varningssymtom, eget glaslager och sliperipriser för {n} kunder.",
    "Klinisk uppföljning #{batch_no} ({opt}, {kommun}): skicka remiss vid förhöjt ögontryck eller ljusblixtar, annars beställ lagerglas eller specialslipning.",
]


@dataclass
class OpticianState:
    exams: dict
    measurements: dict
    stock: dict
    lab_prices: dict
    referred: set = field(default_factory=set)
    stock_ordered: dict = field(default_factory=dict)     # besok_id -> glas_id
    custom_ordered: dict = field(default_factory=dict)    # besok_id -> (glastyp, pris_kr)


def lista_synundersokningar(state: OpticianState):
    return [
        {
            "besok_id": bid,
            **e,
            "remitterad": bid in state.referred,
            "lagerglas": state.stock_ordered.get(bid),
            "specialglas": state.custom_ordered.get(bid),
        }
        for bid, e in state.exams.items()
    ]


def hamta_ogonmatning(state: OpticianState, besok_id: str):
    if besok_id not in state.measurements:
        raise ToolError(f"okänd besok_id: {besok_id}")
    return {"besok_id": besok_id, **state.measurements[besok_id]}


def lista_lagerglas(state: OpticianState):
    return [{"glas_id": gid, **g} for gid, g in state.stock.items()]


def hamta_sliperipris(state: OpticianState, glastyp: str):
    if glastyp not in state.lab_prices:
        raise ToolError(f"okänd glastyp: {glastyp}")
    return {"glastyp": glastyp, "pris_kr": state.lab_prices[glastyp]}


def skicka_ogonlakarremiss(state: OpticianState, besok_id: str, orsak: str):
    if besok_id not in state.exams:
        raise ToolError(f"okänd besok_id: {besok_id}")
    state.referred.add(besok_id)
    state.stock_ordered.pop(besok_id, None)
    state.custom_ordered.pop(besok_id, None)
    return {"status": "remitterad", "besok_id": besok_id, "orsak": orsak}


def bestall_lagerglas(state: OpticianState, besok_id: str, glas_id: str):
    if besok_id not in state.exams:
        raise ToolError(f"okänd besok_id: {besok_id}")
    if glas_id not in state.stock:
        raise ToolError(f"okänd glas_id: {glas_id}")
    if state.stock[glas_id]["antal_i_lager"] <= 0:
        raise ToolError(f"glas {glas_id} är slut i lager")
    state.stock_ordered[besok_id] = glas_id
    state.referred.discard(besok_id)
    state.custom_ordered.pop(besok_id, None)
    return {"status": "lagerglas_bestallt", "besok_id": besok_id, "glas_id": glas_id}


def specialbestall_glas(state: OpticianState, besok_id: str, glastyp: str, pris_kr: int):
    if besok_id not in state.exams:
        raise ToolError(f"okänd besok_id: {besok_id}")
    if glastyp not in state.lab_prices:
        raise ToolError(f"okänd glastyp: {glastyp}")
    state.custom_ordered[besok_id] = (glastyp, int(pris_kr))
    state.referred.discard(besok_id)
    state.stock_ordered.pop(besok_id, None)
    return {"status": "specialbestallt", "besok_id": besok_id, "glastyp": glastyp, "pris_kr": int(pris_kr)}


TOOLS = [
    Tool("lista_synundersokningar", "Listar dagens synundersökningar med kundnamn och önskad glastyp ('enkelslipat'/'progressivt').",
         {"type": "object", "properties": {}, "required": []}, lista_synundersokningar),
    Tool("hamta_ogonmatning", "Hämtar ögontryck IOP (mmHg), ljusblixtar/grumlingar, sfärstyrka (dioptrier) och cylinder/astigmatism.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}}, "required": ["besok_id"]}, hamta_ogonmatning),
    Tool("lista_lagerglas", "Listar färdiga lagerglas med glastyp, styrka_min/max, max_cylinder och antal_i_lager.",
         {"type": "object", "properties": {}, "required": []}, lista_lagerglas),
    Tool("hamta_sliperipris", "Hämtar sliperiets pris i kr för specialbeställda glas ('enkelslipat'/'progressivt').",
         {"type": "object", "properties": {"glastyp": {"type": "string"}}, "required": ["glastyp"]}, hamta_sliperipris),
    Tool("skicka_ogonlakarremiss", "Remitterar patient till ögonläkare vid IOP > 21 mmHg eller akuta ljusblixtar (beställ ej glas).",
         {"type": "object", "properties": {"besok_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["besok_id", "orsak"]}, skicka_ogonlakarremiss, mutates=True),
    Tool("bestall_lagerglas", "Plockar matchande glas ur eget lager när glastyp, styrka och cylinder täcks och antal_i_lager > 0.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}, "glas_id": {"type": "string"}},
          "required": ["besok_id", "glas_id"]}, bestall_lagerglas, mutates=True),
    Tool("specialbestall_glas", "Specialbeställer glas från sliperiet med exakt sliperipris när lagerglas ej passar.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}, "glastyp": {"type": "string"}, "pris_kr": {"type": "integer"}},
          "required": ["besok_id", "glastyp", "pris_kr"]}, specialbestall_glas, mutates=True),
]


class OptikerGlasogonRemissOrder(ToolEnvironment):
    id = "optiker_glasogon_remiss_order"

    def generate(self, rng):
        opt = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        g_std = f"GLS-{base}A"
        g_out = f"GLS-{base}B"
        stock = {
            g_std: {"glastyp": "enkelslipat", "styrka_min": -4.0, "styrka_max": 4.0, "max_cylinder": 1.5, "antal_i_lager": rng.randint(4, 12)},
            g_out: {"glastyp": "enkelslipat", "styrka_min": -8.0, "styrka_max": -4.25, "max_cylinder": 2.0, "antal_i_lager": 0},
        }
        lab_prices = {
            "enkelslipat": rng.choice([1490, 1690, 1890]),
            "progressivt": rng.choice([3890, 4290, 4690]),
        }

        scenarios = ["refer_iop", "refer_flashes", "stock_ok", "custom_prog", "custom_outofstock"]
        rng.shuffle(scenarios)

        exams, measurements = {}, {}
        exp_ref, exp_stock, exp_custom = set(), {}, {}

        for idx, scen in enumerate(scenarios, 1):
            bid = f"OPT-{base + idx}"
            cust = sample_persona(rng, split=self._split)
            if scen == "refer_iop":
                exams[bid] = {"kund": cust.name, "glastyp": "enkelslipat"}
                measurements[bid] = {"iop_mmhg": rng.randint(23, 30), "ljusblixtar": False, "styrka": -1.5, "cylinder": 0.5}
                exp_ref.add(bid)
            elif scen == "refer_flashes":
                exams[bid] = {"kund": cust.name, "glastyp": "progressivt"}
                measurements[bid] = {"iop_mmhg": 16, "ljusblixtar": True, "styrka": 1.25, "cylinder": 0.25}
                exp_ref.add(bid)
            elif scen == "stock_ok":
                exams[bid] = {"kund": cust.name, "glastyp": "enkelslipat"}
                measurements[bid] = {"iop_mmhg": rng.randint(12, 19), "ljusblixtar": False, "styrka": rng.choice([-2.5, -1.75, 1.5, 2.25]), "cylinder": 0.75}
                exp_stock[bid] = g_std
            elif scen == "custom_prog":
                exams[bid] = {"kund": cust.name, "glastyp": "progressivt"}
                measurements[bid] = {"iop_mmhg": rng.randint(13, 20), "ljusblixtar": False, "styrka": 1.5, "cylinder": 0.5}
                exp_custom[bid] = ("progressivt", lab_prices["progressivt"])
            else:
                exams[bid] = {"kund": cust.name, "glastyp": "enkelslipat"}
                measurements[bid] = {"iop_mmhg": rng.randint(13, 19), "ljusblixtar": False, "styrka": -5.5, "cylinder": 1.0}
                exp_custom[bid] = ("enkelslipat", lab_prices["enkelslipat"])

        state = OpticianState(exams=exams, measurements=measurements, stock=stock, lab_prices=lab_prices)

        reference = [
            {"tool": "lista_synundersokningar", "arguments": {}},
            {"tool": "lista_lagerglas", "arguments": {}},
            {"tool": "hamta_sliperipris", "arguments": {"glastyp": "enkelslipat"}},
            {"tool": "hamta_sliperipris", "arguments": {"glastyp": "progressivt"}},
        ]
        for bid in sorted(exams):
            reference.append({"tool": "hamta_ogonmatning", "arguments": {"besok_id": bid}})
        for bid in sorted(exp_ref):
            reference.append({"tool": "skicka_ogonlakarremiss", "arguments": {"besok_id": bid, "orsak": "förhöjt IOP eller ljusblixtar"}})
        for bid, gid in sorted(exp_stock.items()):
            reference.append({"tool": "bestall_lagerglas", "arguments": {"besok_id": bid, "glas_id": gid}})
        for bid, (gt, pr) in sorted(exp_custom.items()):
            reference.append({"tool": "specialbestall_glas", "arguments": {"besok_id": bid, "glastyp": gt, "pris_kr": pr}})
        reference.append({"final": "Klart: alla synundersökningar har remitterats eller fått korrekt glasbeställning."})

        def check(st: OpticianState, final: str):
            required = len(exp_ref) + len(exp_stock) + len(exp_custom)
            correct = (
                sum(1 for bid in exp_ref if bid in st.referred)
                + sum(1 for bid, g in exp_stock.items() if st.stock_ordered.get(bid) == g)
                + sum(1 for bid, v in exp_custom.items() if st.custom_ordered.get(bid) == v)
            )
            wrong = (
                sum(1 for bid in st.referred if bid not in exp_ref)
                + sum(1 for bid, g in st.stock_ordered.items() if exp_stock.get(bid) != g)
                + sum(1 for bid, v in st.custom_ordered.items() if exp_custom.get(bid) != v)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(opt=opt.name, kommun=opt.kommun, lan=opt.lan, n=len(exams), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje synundersökning i följande ordning:\n"
            "1. **Ögonläkarremiss** (`skicka_ogonlakarremiss`, beställ EJ glas): om `iop_mmhg > 21` ELLER `ljusblixtar == true`.\n"
            "2. **Lagerglas** (`bestall_lagerglas`): om ingen remiss och det finns ett lagerglas med `antal_i_lager > 0`, samma `glastyp`, `styrka_min <= styrka <= styrka_max` och `cylinder <= max_cylinder`.\n"
            "3. **Specialbeställning** (`specialbestall_glas` med exakt `pris_kr` från sliperiet): för övriga fall utan remiss.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "2284", "isced_f": "0916", "task_catalogue_id": "2284-06",
                  "persona_uuids": [opt.uuid], "level": "hard"},
        )


def create():
    return OptikerGlasogonRemissOrder()
