"""Felanmälan och arbetsorderprioritering i fastighetssystem (SSYK 5152, ISCED-F 1011).

Grounded in `task_catalogue` blueprint `5152-05` (Fastighetsskötare: "Administrerar
felanmälningar och arbetsorder via fastighetssystemet för hyresgäster och förvaltningen")
+ `naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the property caretaker inspects incoming tenant fault reports
and routes each ticket to either `bestall_jour` (acute water leak, power outage, broken
exterior lock, indoor temp < 16 C), `skapa_arbetsorder` (normal maintenance), or
`avsluta_hyresgastansvar` (tenant's own lightbulb/fuse/personal appliance).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona, sample_personas


@dataclass
class PropertyState:
    tickets: dict
    jour: set = field(default_factory=set)
    orders: dict = field(default_factory=dict)     # ticket_id -> "vvs" | "el" | "fastighet"
    closed_tenant: set = field(default_factory=set)


def lista_felanmalningar(state: PropertyState):
    return [
        {
            "arende_id": tid,
            **t,
            "hanterad": tid in state.jour or tid in state.orders or tid in state.closed_tenant,
        }
        for tid, t in state.tickets.items()
    ]


def bestall_jour(state: PropertyState, arende_id: str):
    if arende_id not in state.tickets:
        raise ToolError(f"ärende {arende_id} finns inte")
    state.jour.add(arende_id)
    return {"status": "jour_bestalld", "arende_id": arende_id}


def skapa_arbetsorder(state: PropertyState, arende_id: str, yrkesgrupp: str):
    if arende_id not in state.tickets:
        raise ToolError(f"ärende {arende_id} finns inte")
    if yrkesgrupp not in ("vvs", "el", "fastighet"):
        raise ToolError("yrkesgrupp måste vara 'vvs', 'el' eller 'fastighet'")
    state.orders[arende_id] = yrkesgrupp
    return {"status": "arbetsorder_skapad", "arende_id": arende_id, "yrkesgrupp": yrkesgrupp}


def avsluta_hyresgastansvar(state: PropertyState, arende_id: str):
    if arende_id not in state.tickets:
        raise ToolError(f"ärende {arende_id} finns inte")
    state.closed_tenant.add(arende_id)
    return {"status": "avslutad_hyresgastansvar", "arende_id": arende_id}


TOOLS = [
    Tool("lista_felanmalningar", "Listar inkomna felanmälningar från hyresgäster.",
         {"type": "object", "properties": {}, "required": []}, lista_felanmalningar),
    Tool("bestall_jour", "Beställer akut fastighetsjour för brådskande skada/driftstopp.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bestall_jour, mutates=True),
    Tool("skapa_arbetsorder", "Skapar ordinarie arbetsorder till rätt yrkesgrupp (vvs, el, fastighet).",
         {"type": "object", "properties": {
             "arende_id": {"type": "string"},
             "yrkesgrupp": {"type": "string", "enum": ["vvs", "el", "fastighet"]},
         }, "required": ["arende_id", "yrkesgrupp"]}, skapa_arbetsorder, mutates=True),
    Tool("avsluta_hyresgastansvar", "Avslutar ärende som faller under hyresgästens eget underhållsansvar.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         avsluta_hyresgastansvar, mutates=True),
]


class FastighetFelanmalanPrio(ToolEnvironment):
    id = "fastighet_felanmalan_prio"

    def generate(self, rng):
        caretaker = sample_persona(rng, split=self._split, employed_only=True)
        n_tickets = rng.randint(4, 5)
        tenants = sample_personas(rng, n_tickets, split=self._split, exclude_uuids={caretaker.uuid})

        pool = [
            ("jour", "Pågående vattenläcka under diskbänk, vatten rinner ut på golvet.", None),
            ("jour", "Strömlöst i hela trapphuset och lägenheten.", None),
            ("jour", "Ytterdörrens lås går inte att låsa efter skada.", None),
            ("vvs", "Droppande blandare i badrummet, ingen pågående översvämning.", "vvs"),
            ("el", "Vägguttag i sovrummet sitter löst, ström fungerar i övrigt.", "el"),
            ("fastighet", "Trög balkongdörr behöver justeras.", "fastighet"),
            ("tenant", "Trasig glödlampa i egen taklampa i vardagsrummet.", None),
            ("tenant", "Egen diskmaskin (inköpt av hyresgäst) startar inte.", None),
        ]
        chosen = rng.sample(pool, k=n_tickets)

        tickets = {}
        exp_jour, exp_orders, exp_tenant = set(), {}, set()
        for idx, (tenant, (kind, desc, trade)) in enumerate(zip(tenants, chosen), 1):
            tid = f"FA-{rng.randint(100, 899)}-{idx}"
            apt = f"Lgh {rng.randint(1001, 1404)}"
            tickets[tid] = {"hyresgast": tenant.name, "lagenhet": apt, "beskrivning": desc}
            if kind == "jour":
                exp_jour.add(tid)
            elif kind == "tenant":
                exp_tenant.add(tid)
            else:
                exp_orders[tid] = trade

        state = PropertyState(tickets=tickets)
        reference = [{"tool": "lista_felanmalningar", "arguments": {}}]
        for tid in sorted(exp_jour):
            reference.append({"tool": "bestall_jour", "arguments": {"arende_id": tid}})
        for tid, tr in sorted(exp_orders.items()):
            reference.append({"tool": "skapa_arbetsorder", "arguments": {"arende_id": tid, "yrkesgrupp": tr}})
        for tid in sorted(exp_tenant):
            reference.append({"tool": "avsluta_hyresgastansvar", "arguments": {"arende_id": tid}})
        reference.append({"final": "Klart: alla felanmälningar är prioriterade och tilldelade."})

        def check(st: PropertyState, final: str):
            required = len(tickets)
            correct = sum(1 for tid in exp_jour if tid in st.jour)
            correct += sum(1 for tid, tr in exp_orders.items() if st.orders.get(tid) == tr)
            correct += sum(1 for tid in exp_tenant if tid in st.closed_tenant)
            wrong = sum(1 for tid in st.jour if tid not in exp_jour)
            wrong += sum(1 for tid, tr in st.orders.items() if exp_orders.get(tid) != tr)
            wrong += sum(1 for tid in st.closed_tenant if tid not in exp_tenant)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som fastighetsskötare ({caretaker.name}) i {caretaker.kommun} ({caretaker.lan}). "
            "Granska inkomna felanmälningar och hantera varje ärende med exakt ett beslut:\n"
            "1. Anropa `bestall_jour` vid akuta fel: pågående vattenläcka, strömlöst i trapphus/lägenhet eller trasigt ytterdörrslås.\n"
            "2. Anropa `avsluta_hyresgastansvar` när felet gäller hyresgästens egna glödlampor eller egeninköpta vitvaror.\n"
            "3. För övriga ordinarie fastighetsfel: anropa `skapa_arbetsorder` med rätt `yrkesgrupp` (`vvs` för vatten/kran/blandare, `el` för fasta eluttag/belysning, `fastighet` för dörrar/fönster/snickeri).\n"
            "4. Avsluta med ett kort meddelande utan verktygsanrop när allt är klart."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=6 + 2 * n_tickets,
            meta={
                "ssyk_code": "5152",
                "isced_f": "1011",
                "task_catalogue_id": "5152-05",
                "persona_uuids": [caretaker.uuid, *(t.uuid for t in tenants)],
                "tickets": n_tickets,
            },
        )


def create():
    return FastighetFelanmalanPrio()
