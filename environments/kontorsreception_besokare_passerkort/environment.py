"""Besökshantering och passerkort i kontorsreception (SSYK 4225, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4225-04` (Kontorsreceptionister:
"Registrera besökare, kontrollera legitimation och värdbekräftelse samt utfärda
tillfälliga passerkort") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class ReceptionState:
    visitors: dict
    badges: dict = field(default_factory=dict)    # besok_id -> zon
    rejected: set = field(default_factory=set)    # {besok_id}


def lista_besokare(state: ReceptionState):
    return [
        {
            "besok_id": bid,
            **v,
            "passerkort_zon": state.badges.get(bid),
            "avvisad": bid in state.rejected,
        }
        for bid, v in state.visitors.items()
    ]


def utfarda_passerkort(state: ReceptionState, besok_id: str, korttyp: str):
    if besok_id not in state.visitors:
        raise ToolError(f"besok_id {besok_id} finns inte")
    if korttyp not in ("besokskort_allman", "eskortkort_skyddszon"):
        raise ToolError("korttyp måste vara 'besokskort_allman' eller 'eskortkort_skyddszon'")
    state.badges[besok_id] = korttyp
    state.rejected.discard(besok_id)
    return {"status": "utfardat", "besok_id": besok_id, "korttyp": korttyp}


def avvisa_besokare(state: ReceptionState, besok_id: str):
    if besok_id not in state.visitors:
        raise ToolError(f"besok_id {besok_id} finns inte")
    state.rejected.add(besok_id)
    state.badges.pop(besok_id, None)
    return {"status": "avvisad", "besok_id": besok_id}


TOOLS = [
    Tool("lista_besokare", "Listar väntande besökare i receptionen med ID-kontroll, föranmälan, värdbekräftelse och målzon.",
         {"type": "object", "properties": {}, "required": []}, lista_besokare),
    Tool("utfarda_passerkort", "Utfärdar passerkort ('besokskort_allman' eller 'eskortkort_skyddszon') till godkänd besökare.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}, "korttyp": {"type": "string"}},
          "required": ["besok_id", "korttyp"]}, utfarda_passerkort, mutates=True),
    Tool("avvisa_besokare", "Avvisar en besökare som inte uppfyller kraven på legitimation eller värdbekräftelse.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}}, "required": ["besok_id"]},
         avvisa_besokare, mutates=True),
]


class KontorsreceptionBesokarePasserkort(ToolEnvironment):
    id = "kontorsreception_besokare_passerkort"

    def generate(self, rng):
        receptionist = sample_persona(rng, split=self._split, employed_only=True)
        scenarios = ["allman", "skydd", "reject_id", "reject_host", rng.choice(["allman", "skydd", "reject_id"])]
        rng.shuffle(scenarios)
        base = rng.randint(100, 890)
        visitors, exp_badges, exp_reject = {}, {}, set()

        for idx, scen in enumerate(scenarios, 1):
            bid = f"BES-{base + idx}"
            guest = sample_persona(rng, split=self._split)
            host = sample_persona(rng, split=self._split, employed_only=True)
            if scen == "allman":
                visitors[bid] = {
                    "besokare": guest.name, "vard": host.name,
                    "giltig_legitimation": True, "vard_bekraftat": True, "skyddszon": False,
                }
                exp_badges[bid] = "besokskort_allman"
            elif scen == "skydd":
                visitors[bid] = {
                    "besokare": guest.name, "vard": host.name,
                    "giltig_legitimation": True, "vard_bekraftat": True, "skyddszon": True,
                }
                exp_badges[bid] = "eskortkort_skyddszon"
            elif scen == "reject_id":
                visitors[bid] = {
                    "besokare": guest.name, "vard": host.name,
                    "giltig_legitimation": False, "vard_bekraftat": True, "skyddszon": rng.choice([True, False]),
                }
                exp_reject.add(bid)
            else:
                visitors[bid] = {
                    "besokare": guest.name, "vard": host.name,
                    "giltig_legitimation": True, "vard_bekraftat": False, "skyddszon": rng.choice([True, False]),
                }
                exp_reject.add(bid)

        state = ReceptionState(visitors=visitors)
        reference = [{"tool": "lista_besokare", "arguments": {}}]
        for bid, kt in sorted(exp_badges.items()):
            reference.append({"tool": "utfarda_passerkort", "arguments": {"besok_id": bid, "korttyp": kt}})
        for bid in sorted(exp_reject):
            reference.append({"tool": "avvisa_besokare", "arguments": {"besok_id": bid}})
        reference.append({"final": "Klart: alla besökare i receptionen har hanterats enligt säkerhetsrutinen."})

        def check(st: ReceptionState, final: str):
            required = len(exp_badges) + len(exp_reject)
            correct = sum(1 for bid, kt in exp_badges.items() if st.badges.get(bid) == kt)
            wrong = sum(1 for bid, kt in st.badges.items() if exp_badges.get(bid) != kt)
            correct += sum(1 for bid in exp_reject if bid in st.rejected)
            wrong += sum(1 for bid in st.rejected if bid not in exp_reject)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som kontorsreceptionist ({receptionist.name}) i {receptionist.kommun} ({receptionist.lan}). "
            "Hantera alla väntande besökare i besökssystemet enligt säkerhetsrutinen:\n"
            "1. Om `giltig_legitimation == false` ELLER `vard_bekraftat == false`: anropa `avvisa_besokare`.\n"
            "2. Om både `giltig_legitimation == true` OCH `vard_bekraftat == true`: anropa `utfarda_passerkort` med "
            "`korttyp = \"eskortkort_skyddszon\"` om `skyddszon == true`, annars `\"besokskort_allman\"`.\n"
            "3. Avsluta med en kort sammanfattning utan verktygsanrop när alla besökare hanterats."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "4225", "isced_f": "0415", "task_catalogue_id": "4225-04",
                  "persona_uuids": [receptionist.uuid]},
        )


def create():
    return KontorsreceptionBesokarePasserkort()
