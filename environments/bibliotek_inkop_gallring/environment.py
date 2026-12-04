"""Beståndsutveckling: inköp och gallring på svenskt folkbibliotek (SSYK 2622, ISCED-F 0322).

Grounded in `naiss-se/swedish-personas-v3` (kommun, bibliotekarie).
Multi-turn ToolEnvironment: the municipal librarian reviews catalog titles and:
1. Orders additional copies (`bestall_exemplar`) whenever `reservationer > 3 * exemplar`
   (ordering the minimum extra copies so `reservationer <= 3 * total_exemplar`).
2. Weeds (`gallra_titel`) titles with `ar_sedan_senaste_lan >= 5` AND `lokalhistoria == False`
   AND `reservationer == 0`.
3. Leaves all other titles untouched (never weeds local history!).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class LibraryState:
    titles: dict
    ordered: dict = field(default_factory=dict)   # title_id -> extra_copies
    weeded: set = field(default_factory=set)      # {title_id}


def lista_titlar(state: LibraryState):
    return [
        {"titel_id": tid, **t, "bestallda_ex": state.ordered.get(tid, 0), "gallrad": tid in state.weeded}
        for tid, t in state.titles.items()
    ]


def bestall_exemplar(state: LibraryState, titel_id: str, antal: int):
    if titel_id not in state.titles:
        raise ToolError(f"titel {titel_id} finns inte")
    if antal <= 0:
        raise ToolError("antal måste vara positivt")
    state.ordered[titel_id] = state.ordered.get(titel_id, 0) + antal
    return {"status": "bestallt", "titel_id": titel_id, "antal": antal}


def gallra_titel(state: LibraryState, titel_id: str):
    if titel_id not in state.titles:
        raise ToolError(f"titel {titel_id} finns inte")
    state.weeded.add(titel_id)
    return {"status": "gallrad", "titel_id": titel_id}


TOOLS = [
    Tool("lista_titlar", "Listar bibliotekets katalogtitlar med antal exemplar, reservationer, år sedan senaste lån och lokalhistoria-flagga.",
         {"type": "object", "properties": {}, "required": []}, lista_titlar),
    Tool("bestall_exemplar", "Beställer ett visst antal extra exemplar av en högt reserverad titel.",
         {"type": "object", "properties": {"titel_id": {"type": "string"}, "antal": {"type": "integer"}},
          "required": ["titel_id", "antal"]}, bestall_exemplar, mutates=True),
    Tool("gallra_titel", "Gallrar (tar bort) en utdaterad titel ur beståndet.",
         {"type": "object", "properties": {"titel_id": {"type": "string"}}, "required": ["titel_id"]},
         gallra_titel, mutates=True),
]


class BibliotekInkopGallring(ToolEnvironment):
    id = "bibliotek_inkop_gallring"

    def generate(self, rng):
        librarian = sample_persona(rng, split=self._split, employed_only=True)
        scenarios = ["order", "weed", "keep_local", "keep_normal", rng.choice(["order", "weed"])]
        rng.shuffle(scenarios)

        titles, exp_order, exp_weed = {}, {}, set()
        base = rng.randint(100, 800)
        names = [
            "Skärgårdsmysteriet", "Handbok i odling", f"Lokalhistorisk årsbok – {librarian.kommun}",
            "Introduktion till programmering", "Vinterresa i Norrland",
        ]
        rng.shuffle(names)

        for idx, (scen, tname) in enumerate(zip(scenarios, names), 1):
            tid = f"BIB-{base + idx}"
            if scen == "order":
                ex = rng.randint(1, 3)
                res = ex * 3 + rng.randint(2, 10)
                need_total = math.ceil(res / 3)
                extra = need_total - ex
                titles[tid] = {"titel": tname, "exemplar": ex, "reservationer": res, "ar_sedan_senaste_lan": 0, "lokalhistoria": False}
                exp_order[tid] = extra
            elif scen == "weed":
                titles[tid] = {"titel": tname, "exemplar": rng.randint(1, 2), "reservationer": 0, "ar_sedan_senaste_lan": rng.randint(5, 9), "lokalhistoria": False}
                exp_weed.add(tid)
            elif scen == "keep_local":
                titles[tid] = {"titel": f"Lokalhistoria: {librarian.kommun} ({rng.randint(1960, 1995)})", "exemplar": 1, "reservationer": 0, "ar_sedan_senaste_lan": rng.randint(6, 12), "lokalhistoria": True}
            else:
                ex = rng.randint(2, 4)
                titles[tid] = {"titel": tname, "exemplar": ex, "reservationer": rng.randint(0, ex * 3), "ar_sedan_senaste_lan": rng.randint(0, 4), "lokalhistoria": False}

        state = LibraryState(titles=titles)
        reference = [{"tool": "lista_titlar", "arguments": {}}]
        for tid, qty in sorted(exp_order.items()):
            reference.append({"tool": "bestall_exemplar", "arguments": {"titel_id": tid, "antal": qty}})
        for tid in sorted(exp_weed):
            reference.append({"tool": "gallra_titel", "arguments": {"titel_id": tid}})
        reference.append({"final": "Klart: beståndsöversynen är genomförd med inköp och gallring."})

        def check(st: LibraryState, final: str):
            required = len(exp_order) + len(exp_weed)
            correct = sum(1 for tid, q in exp_order.items() if st.ordered.get(tid) == q)
            wrong = sum(1 for tid, q in st.ordered.items() if exp_order.get(tid) != q)
            correct += sum(1 for tid in exp_weed if tid in st.weeded)
            wrong += sum(1 for tid in st.weeded if tid not in exp_weed)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som bibliotekarie ({librarian.name}) på folkbiblioteket i {librarian.kommun} ({librarian.lan}). "
            "Genomför beståndsöversyn i bibliotekssystemet enligt kommunens medieplan:\n"
            "1. **Inköp**: om `reservationer > 3 × exemplar`, beställ med `bestall_exemplar` exakt det **minsta** "
            "antal extra exemplar som krävs för att `reservationer <= 3 × (exemplar + antal)` (dvs. `ceil(reservationer / 3) - exemplar`).\n"
            "2. **Gallring**: anropa `gallra_titel` OM OCH ENDAST OM `ar_sedan_senaste_lan >= 5`, `reservationer == 0` "
            "OCH `lokalhistoria == false`. Gallra ALDRIG lokalhistoria.\n"
            "3. Lämna övriga titlar oförändrade och avsluta med ett kort meddelande utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "2622", "isced_f": "0322", "persona_uuids": [librarian.uuid]},
        )


def create():
    return BibliotekInkopGallring()
