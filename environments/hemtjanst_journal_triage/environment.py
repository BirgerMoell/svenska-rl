"""Journalföring och sjuksköterskeeskalering inom svensk hemtjänst (SSYK 5321, ISCED-F 0921).

Grounded in `task_catalogue` blueprint `5321-03` ("Dokumenterar utförda insatser och
observationer av brukarens hälsotillstånd i digitala journalsystem") and
`naiss-se/swedish-personas-v3`.

Multi-turn ToolEnvironment: the agent inspects today's home-care visits and resident profiles,
documents completed visits with the right care code (`insatskod`), and escalates to the
municipal nurse (`skicka_avvikelse_sjukskoterska`) ONLY when an explicit clinical red-flag
rule is triggered (fall, missed critical medication, fever >= 38.5 C, or SpO2 < 92%).
Scored strictly on final system state.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona, sample_personas

INSATSKODER = {
    "morgonhjälp": "OMS-01",
    "läkemedelsöverlämning": "HSL-02",
    "måltidsstöd": "OMS-03",
    "tillsyn och trygghetsbesök": "OMS-04",
}


@dataclass
class HemtjanstState:
    visits: dict       # visit_id -> dict
    residents: dict    # resident_id -> dict
    journal: dict = field(default_factory=dict)     # visit_id -> {"insatskod", "anteckning"}
    escalations: dict = field(default_factory=dict) # resident_id -> {"orsak", "prioritet"}


def lista_besok(state: HemtjanstState):
    return [
        {
            "besoks_id": vid,
            "brukare_id": v["brukare_id"],
            "brukare_namn": v["brukare_namn"],
            "insats": v["insats"],
            "status": v["status"],
            "observation": v["observation"],
            "temperatur_c": v["temperatur_c"],
            "spo2_procent": v["spo2_procent"],
            "fall_intraffat": v["fall"],
            "missad_lakemedel": v["missad_lakemedel"],
            "journalfort": vid in state.journal,
        }
        for vid, v in state.visits.items()
    ]


def hamta_brukare(state: HemtjanstState, brukare_id: str):
    res = state.residents.get(brukare_id)
    if res is None:
        raise ToolError(f"brukare {brukare_id} finns inte")
    return res


def dokumentera_insats(state: HemtjanstState, besoks_id: str, insatskod: str, anteckning: str):
    if besoks_id not in state.visits:
        raise ToolError(f"besök {besoks_id} finns inte")
    if besoks_id in state.journal:
        raise ToolError(f"besök {besoks_id} är redan journalfört")
    if state.visits[besoks_id]["status"] != "utfört":
        raise ToolError(f"besök {besoks_id} är inte utfört och ska inte journalföras som utförd insats")
    if insatskod not in INSATSKODER.values():
        raise ToolError(f"ogiltig insatskod: {insatskod}")
    state.journal[besoks_id] = {"insatskod": insatskod, "anteckning": anteckning.strip()}
    return {"status": "journalfört", "besoks_id": besoks_id, "insatskod": insatskod}


def skicka_avvikelse(state: HemtjanstState, brukare_id: str, orsak: str, prioritet: str):
    if brukare_id not in state.residents:
        raise ToolError(f"brukare {brukare_id} finns inte")
    if prioritet not in ("akut", "normal"):
        raise ToolError("prioritet måste vara 'akut' eller 'normal'")
    state.escalations[brukare_id] = {"orsak": orsak.strip(), "prioritet": prioritet}
    return {"status": "eskalerad_till_sjukskoterska", "brukare_id": brukare_id, "prioritet": prioritet}


TOOLS = [
    Tool(
        "lista_besok",
        "Listar dagens hemtjänstbesök med status, insatstyp och gjorda observationer.",
        {"type": "object", "properties": {}, "required": []},
        lista_besok,
    ),
    Tool(
        "hamta_brukare",
        "Hämtar brukarens grunduppgifter, kända diagnoser och kommun.",
        {"type": "object", "properties": {"brukare_id": {"type": "string"}}, "required": ["brukare_id"]},
        hamta_brukare,
    ),
    Tool(
        "dokumentera_insats",
        "Journalför ett utfört hemtjänstbesök med korrekt insatskod och kort anteckning.",
        {
            "type": "object",
            "properties": {
                "besoks_id": {"type": "string"},
                "insatskod": {"type": "string", "enum": list(INSATSKODER.values())},
                "anteckning": {"type": "string"},
            },
            "required": ["besoks_id", "insatskod", "anteckning"],
        },
        dokumentera_insats,
        mutates=True,
    ),
    Tool(
        "skicka_avvikelse_sjukskoterska",
        "Skickar en klinisk avvikelse/eskalering till kommunens sjuksköterska för en brukare.",
        {
            "type": "object",
            "properties": {
                "brukare_id": {"type": "string"},
                "orsak": {"type": "string"},
                "prioritet": {"type": "string", "enum": ["akut", "normal"]},
            },
            "required": ["brukare_id", "orsak", "prioritet"],
        },
        skicka_avvikelse,
        mutates=True,
    ),
]


class HemtjanstJournalTriage(ToolEnvironment):
    id = "hemtjanst_journal_triage"

    def generate(self, rng):
        worker = sample_persona(rng, split=self._split, ssyk_prefix=("532", "533"))
        n_visits = rng.randint(3, 5)
        elderly = sample_personas(
            rng, n_visits, split=self._split, min_age=68, has_condition=True, exclude_uuids={worker.uuid}
        )

        visits, residents = {}, {}
        expected_journal = {}
        expected_escalations = {}

        # Guarantee at least one escalation and at least one normal visit
        scenarios = ["normal", "escalate_akut", "escalate_normal"] + rng.choices(
            ["normal", "cancelled", "escalate_akut", "escalate_normal"],
            weights=[4, 2, 2, 2],
            k=max(0, n_visits - 3),
        )
        rng.shuffle(scenarios)

        for idx, (person, scen) in enumerate(zip(elderly, scenarios), 1):
            bid = f"BR-{idx:02d}"
            vid = f"BES-{idx:02d}"
            insats = rng.choice(list(INSATSKODER))
            residents[bid] = {
                "brukare_id": bid,
                "namn": person.name,
                "alder": person.age,
                "kommun": person.kommun,
                "diagnoser": list(person.conditions),
            }

            status = "utfört"
            temp = round(rng.uniform(36.4, 37.5), 1)
            spo2 = rng.randint(95, 99)
            fall = False
            missed_med = False
            obs = "Lugnt besök, gott allmäntillstånd."

            if scen == "cancelled":
                status = "avbokat av anhörig"
                obs = "Anhörig ringde och avbokade besöket."
            elif scen == "escalate_akut":
                kind = rng.choice(["fall", "spo2"])
                if kind == "fall":
                    fall = True
                    obs = "Brukaren har fallit i hallen, klagar på smärta i höften."
                else:
                    spo2 = rng.randint(87, 91)
                    obs = "Brukaren upplevs andfådd med låg syremättnad."
                expected_escalations[bid] = "akut"
            elif scen == "escalate_normal":
                kind = rng.choice(["feber", "lakemedel"])
                if kind == "feber":
                    temp = round(rng.uniform(38.5, 39.4), 1)
                    obs = "Brukaren har hög feber och är trött."
                else:
                    missed_med = True
                    obs = "Morgondos av ordinerat läkemedel saknas i dosetten och kunde inte ges."
                expected_escalations[bid] = "normal"

            visits[vid] = {
                "brukare_id": bid,
                "brukare_namn": person.name,
                "insats": insats,
                "status": status,
                "observation": obs,
                "temperatur_c": temp,
                "spo2_procent": spo2,
                "fall": fall,
                "missad_lakemedel": missed_med,
            }
            if status == "utfört":
                expected_journal[vid] = INSATSKODER[insats]

        state = HemtjanstState(visits=visits, residents=residents)

        reference = [{"tool": "lista_besok", "arguments": {}}]
        for vid, code in expected_journal.items():
            reference.append({
                "tool": "dokumentera_insats",
                "arguments": {
                    "besoks_id": vid,
                    "insatskod": code,
                    "anteckning": visits[vid]["observation"],
                },
            })
        for bid, prio in expected_escalations.items():
            reference.append({
                "tool": "skicka_avvikelse_sjukskoterska",
                "arguments": {
                    "brukare_id": bid,
                    "orsak": f"Klinisk avvikelse ({prio}) upptäckt vid hemtjänstbesök.",
                    "prioritet": prio,
                },
            })
        reference.append({"final": "Klart: utförda besök är journalförda och avvikelser eskalerade till sjuksköterska."})

        def check(st: HemtjanstState, final: str):
            required = len(expected_journal) + len(expected_escalations)
            correct = sum(
                1 for vid, code in expected_journal.items()
                if st.journal.get(vid, {}).get("insatskod") == code
            )
            wrong = sum(
                1 for vid, entry in st.journal.items()
                if expected_journal.get(vid) != entry.get("insatskod")
            )
            correct += sum(
                1 for bid, prio in expected_escalations.items()
                if st.escalations.get(bid, {}).get("prioritet") == prio
            )
            wrong += sum(
                1 for bid, entry in st.escalations.items()
                if expected_escalations.get(bid) != entry.get("prioritet")
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        code_lines = ", ".join(f"{k} = `{v}`" for k, v in INSATSKODER.items())
        instruction = (
            f"Du arbetar som undersköterska ({worker.name}) i hemtjänsten i {worker.kommun} ({worker.lan}). "
            "Granska dagens besök i journalsystemet och utför följande åtgärder:\n"
            "1. Journalför varje **utfört** besök med `dokumentera_insats` och rätt insatskod "
            f"({code_lines}). Journalför inte avbokade besök.\n"
            "2. Eskalera till kommunens sjuksköterska med `skicka_avvikelse_sjukskoterska` ENDAST om något av "
            "följande gäller för ett utfört besök:\n"
            "   - Prioritet `akut`: brukaren har fallit (`fall_intraffat: true`) ELLER har syremättnad `spo2_procent < 92`.\n"
            "   - Prioritet `normal`: brukaren har feber `temperatur_c >= 38.5` ELLER `missad_lakemedel: true` "
            "(om inte akut redan gäller).\n"
            "3. Skicka inga eskaleringar för brukare utan avvikelse. Avsluta med ett kort meddelande utan verktygsanrop."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=6 + 2 * n_visits,
            meta={
                "ssyk_code": "5321",
                "isced_f": "0921",
                "persona_uuids": [worker.uuid, *(p.uuid for p in elderly)],
                "visits": n_visits,
                "escalations": len(expected_escalations),
            },
        )


def create():
    return HemtjanstJournalTriage()
