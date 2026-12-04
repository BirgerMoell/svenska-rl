"""Avtalsgranskning och klausulkontroll för affärsjurist (SSYK 2614, ISCED-F 0421).

Grounded in `task_catalogue` blueprint `2614-01` (Affärs- och företagsjurister:
"Granska och förhandla kommersiella leverantörs- och kundavtal avseende
ansvarsbegränsning, dataskydd, betalningsvillkor och lagval") +
`naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class ContractState:
    clauses: dict
    approved: set = field(default_factory=set)
    flagged: set = field(default_factory=set)


def lista_klausuler(state: ContractState):
    return [
        {
            "klausul_id": cid,
            **c,
            "godkand": cid in state.approved,
            "flaggad_omforhandling": cid in state.flagged,
        }
        for cid, c in state.clauses.items()
    ]


def godkann_klausul(state: ContractState, klausul_id: str):
    if klausul_id not in state.clauses:
        raise ToolError(f"klausul_id {klausul_id} finns inte")
    state.approved.add(klausul_id)
    state.flagged.discard(klausul_id)
    return {"status": "godkand", "klausul_id": klausul_id}


def flagga_omforhandling(state: ContractState, klausul_id: str):
    if klausul_id not in state.clauses:
        raise ToolError(f"klausul_id {klausul_id} finns inte")
    state.flagged.add(klausul_id)
    state.approved.discard(klausul_id)
    return {"status": "flaggad", "klausul_id": klausul_id}


TOOLS = [
    Tool("lista_klausuler", "Listar avtalsutkastets nyckelklausuler med aktuella villkor.",
         {"type": "object", "properties": {}, "required": []}, lista_klausuler),
    Tool("godkann_klausul", "Godkänner en avtalsklausul som uppfyller bolagets avtalspolicy.",
         {"type": "object", "properties": {"klausul_id": {"type": "string"}}, "required": ["klausul_id"]},
         godkann_klausul, mutates=True),
    Tool("flagga_omforhandling", "Flaggar en avtalsklausul för omförhandling då den bryter mot bolagets policy.",
         {"type": "object", "properties": {"klausul_id": {"type": "string"}}, "required": ["klausul_id"]},
         flagga_omforhandling, mutates=True),
]


class AffarsjuristAvtalsgranskningKlausul(ToolEnvironment):
    id = "affarsjurist_avtalsgranskning_klausul"

    def generate(self, rng):
        lawyer = sample_persona(rng, split=self._split, employed_only=True)
        base = rng.randint(10, 89)
        clauses, exp_ok, exp_flag = {}, set(), set()

        # 4 distinct clause types randomized in compliance
        cap_pct = rng.choice([50, 75, 100, 150, 200])
        c1 = f"KL-{base}-1"
        clauses[c1] = {"typ": "ansvarsbegransning", "ansvarstak_pct_av_avtalsvarde": cap_pct}
        (exp_ok if cap_pct >= 100 else exp_flag).add(c1)

        pay_days = rng.choice([20, 30, 45, 60, 90])
        c2 = f"KL-{base}-2"
        clauses[c2] = {"typ": "betalningsvillkor", "betalningstid_dagar": pay_days}
        (exp_ok if pay_days <= 30 else exp_flag).add(c2)

        has_pd = rng.choice([True, False])
        has_pub = rng.choice([True, False])
        c3 = f"KL-{base}-3"
        clauses[c3] = {"typ": "dataskydd", "behandlar_personuppgifter": has_pd, "pub_avtal_bifogat": has_pub}
        (exp_ok if ((not has_pd) or has_pub) else exp_flag).add(c3)

        law = rng.choice(["svensk rätt", "svensk rätt", "engelsk rätt", "tysk rätt"])
        c4 = f"KL-{base}-4"
        clauses[c4] = {"typ": "lagval", "tillamplig_lag": law}
        (exp_ok if law == "svensk rätt" else exp_flag).add(c4)

        # Ensure at least 1 flagged and 1 approved
        if not exp_flag:
            clauses[c2]["betalningstid_dagar"] = 60
            exp_ok.discard(c2)
            exp_flag.add(c2)
        if not exp_ok:
            clauses[c4]["tillamplig_lag"] = "svensk rätt"
            exp_flag.discard(c4)
            exp_ok.add(c4)

        state = ContractState(clauses=clauses)
        reference = [{"tool": "lista_klausuler", "arguments": {}}]
        for cid in sorted(exp_ok):
            reference.append({"tool": "godkann_klausul", "arguments": {"klausul_id": cid}})
        for cid in sorted(exp_flag):
            reference.append({"tool": "flagga_omforhandling", "arguments": {"klausul_id": cid}})
        reference.append({"final": "Klart: samtliga avtalsklausuler har granskats mot bolagets avtalspolicy."})

        def check(st: ContractState, final: str):
            required = len(exp_ok) + len(exp_flag)
            correct = sum(1 for cid in exp_ok if cid in st.approved) + sum(1 for cid in exp_flag if cid in st.flagged)
            wrong = sum(1 for cid in st.approved if cid not in exp_ok) + sum(1 for cid in st.flagged if cid not in exp_flag)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som affärsjurist ({lawyer.name}) i {lawyer.kommun} ({lawyer.lan}) och granskar ett nytt B2B-avtal. "
            "Anropa `godkann_klausul` för klausuler som uppfyller policyn och `flagga_omforhandling` för avvikande klausuler:\n"
            "- `ansvarsbegransning`: godkänd om `ansvarstak_pct_av_avtalsvarde >= 100`.\n"
            "- `betalningsvillkor`: godkänd om `betalningstid_dagar <= 30`.\n"
            "- `dataskydd`: godkänd om `behandlar_personuppgifter == false` ELLER `pub_avtal_bifogat == true`.\n"
            "- `lagval`: godkänd om `tillamplig_lag == \"svensk rätt\"`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop när alla klausuler granskats."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=12,
            meta={"ssyk_code": "2614", "isced_f": "0421", "task_catalogue_id": "2614-01",
                  "persona_uuids": [lawyer.uuid]},
        )


def create():
    return AffarsjuristAvtalsgranskningKlausul()
