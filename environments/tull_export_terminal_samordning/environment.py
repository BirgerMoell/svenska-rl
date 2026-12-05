"""Tullklarering, dokumentkontroll och containerlastning i hamnterminal (SSYK 4321, ISCED-F 1041).

Grounded in `task_catalogue` blueprint `4321-05` (Arbetsledare inom lager och
terminal: "Upprätta och kontrollera export- och importdokumentation för
internationella transporter") + `naiss-se/swedish-personas-v3`.

Deep 7-tool environment requiring cross-referencing across 4 tables:
- Shipments (`lista_sandningar`)
- Destination country customs/sanction rules (`hamta_tullregler`)
- Attached export documents & invoice values (`hamta_dokument`)
- Container weight capacity & destination port (`lista_containrar`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Morgonöverlämning från nattskiftet ({lead}, {kommun}): {n} exportförsändelser väntar på utklarering före avgång kl. 14:00.",
    "Terminalorder #{order_no} ({kommun}, {lan}) — ansvarig arbetsledare {lead}: samordna tullkontroll och containerlastning för dagens avgående gods.",
    "Ärendekö hamnterminalen i {kommun} ({lead}): kontrollera tulldokument, sanktionsregler och viktkapacitet innan godset frisläpps.",
]


@dataclass
class TerminalState:
    shipments: dict
    country_rules: dict
    documents: dict
    containers: dict
    cleared: set = field(default_factory=set)
    assigned: dict = field(default_factory=dict)      # sandning_id -> container_id
    blocked: set = field(default_factory=set)
    correction_req: set = field(default_factory=set)


def lista_sandningar(state: TerminalState):
    return [
        {
            "sandning_id": sid,
            **s,
            "tullklarerad": sid in state.cleared,
            "container_id": state.assigned.get(sid),
            "sparrad": sid in state.blocked,
            "korrigering_begard": sid in state.correction_req,
        }
        for sid, s in state.shipments.items()
    ]


def hamta_tullregler(state: TerminalState, land: str):
    if land not in state.country_rules:
        raise ToolError(f"saknar tullregler för land: {land}")
    return {"land": land, **state.country_rules[land]}


def hamta_dokument(state: TerminalState, sandning_id: str):
    if sandning_id not in state.documents:
        raise ToolError(f"okänd sandning_id: {sandning_id}")
    return {"sandning_id": sandning_id, **state.documents[sandning_id]}


def lista_containrar(state: TerminalState):
    out = []
    for cid, c in state.containers.items():
        used = sum(state.shipments[sid]["bruttovikt_kg"] for sid, ac in state.assigned.items() if ac == cid)
        out.append({
            "container_id": cid,
            "destination": c["destination"],
            "max_vikt_kg": c["max_vikt_kg"],
            "kvar_kapacitet_kg": c["max_vikt_kg"] - used,
        })
    return out


def godkann_tullklarering(state: TerminalState, sandning_id: str):
    if sandning_id not in state.shipments:
        raise ToolError(f"okänd sandning_id: {sandning_id}")
    state.cleared.add(sandning_id)
    state.blocked.discard(sandning_id)
    state.correction_req.discard(sandning_id)
    return {"status": "tullklarerad", "sandning_id": sandning_id}


def tilldela_container(state: TerminalState, sandning_id: str, container_id: str):
    if sandning_id not in state.shipments:
        raise ToolError(f"okänd sandning_id: {sandning_id}")
    if container_id not in state.containers:
        raise ToolError(f"okänd container_id: {container_id}")
    if sandning_id not in state.cleared:
        raise ToolError(f"försändelse {sandning_id} måste tullklareras före containerlastning")
    c = state.containers[container_id]
    s = state.shipments[sandning_id]
    if c["destination"] != s["land"]:
        raise ToolError(f"container {container_id} går till {c['destination']}, inte {s['land']}")
    used = sum(state.shipments[sid]["bruttovikt_kg"] for sid, ac in state.assigned.items() if ac == container_id and sid != sandning_id)
    if used + s["bruttovikt_kg"] > c["max_vikt_kg"]:
        raise ToolError(f"viktkapacitet överskrids i container {container_id}")
    state.assigned[sandning_id] = container_id
    return {"status": "lastad", "sandning_id": sandning_id, "container_id": container_id}


def sparra_sandning(state: TerminalState, sandning_id: str, orsak: str):
    if sandning_id not in state.shipments:
        raise ToolError(f"okänd sandning_id: {sandning_id}")
    state.blocked.add(sandning_id)
    state.cleared.discard(sandning_id)
    state.assigned.pop(sandning_id, None)
    return {"status": "sparrad", "sandning_id": sandning_id, "orsak": orsak}


def begar_korrigering(state: TerminalState, sandning_id: str, orsak: str):
    if sandning_id not in state.shipments:
        raise ToolError(f"okänd sandning_id: {sandning_id}")
    state.correction_req.add(sandning_id)
    state.cleared.discard(sandning_id)
    state.assigned.pop(sandning_id, None)
    return {"status": "korrigering_begard", "sandning_id": sandning_id, "orsak": orsak}


TOOLS = [
    Tool("lista_sandningar", "Listar dagens avgående exportförsändelser med destinationsland, HS-kod, deklarerat värde och bruttovikt.",
         {"type": "object", "properties": {}, "required": []}, lista_sandningar),
    Tool("hamta_tullregler", "Hämtar tull- och sanktionsregler för ett destinationsland (embargo, licenspliktiga HS-prefix).",
         {"type": "object", "properties": {"land": {"type": "string"}}, "required": ["land"]}, hamta_tullregler),
    Tool("hamta_dokument", "Hämtar bifogade exportdokument (handelsfaktura, fakturavärde, packlista, exportlicens) för en försändelse.",
         {"type": "object", "properties": {"sandning_id": {"type": "string"}}, "required": ["sandning_id"]}, hamta_dokument),
    Tool("lista_containrar", "Listar tillgängliga containrar med destinationsland och kvarvarande viktkapacitet i kg.",
         {"type": "object", "properties": {}, "required": []}, lista_containrar),
    Tool("godkann_tullklarering", "Godkänner tullklarering för en komplett och regelefterlevande försändelse.",
         {"type": "object", "properties": {"sandning_id": {"type": "string"}}, "required": ["sandning_id"]},
         godkann_tullklarering, mutates=True),
    Tool("tilldela_container", "Lastar en tullklarerad försändelse i en container med matchande destination och tillräcklig viktkapacitet.",
         {"type": "object", "properties": {"sandning_id": {"type": "string"}, "container_id": {"type": "string"}},
          "required": ["sandning_id", "container_id"]}, tilldela_container, mutates=True),
    Tool("sparra_sandning", "Spärrar en försändelse p.g.a. sanktion/embargo eller saknad obligatorisk exportlicens.",
         {"type": "object", "properties": {"sandning_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sandning_id", "orsak"]}, sparra_sandning, mutates=True),
    Tool("begar_korrigering", "Begär faktura- eller dokumentkorrigering från avsändaren vid avvikande fakturavärde eller saknad packlista.",
         {"type": "object", "properties": {"sandning_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["sandning_id", "orsak"]}, begar_korrigering, mutates=True),
]


class TullExportTerminalSamordning(ToolEnvironment):
    id = "tull_export_terminal_samordning"

    def generate(self, rng):
        lead = sample_persona(rng, split=self._split, employed_only=True)
        order_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        # Countries & rules
        country_rules = {
            "Norge": {"embargo": False, "licens_hs_prefix": ["9301"]},
            "Storbritannien": {"embargo": False, "licens_hs_prefix": ["8542", "9301"]},
            "USA": {"embargo": False, "licens_hs_prefix": ["8471", "8542"]},
            "Belarus": {"embargo": True, "licens_hs_prefix": []},
        }

        # 4 shipments: 1 valid heavy (only fits container B), 1 valid light, 1 invoice mismatch, 1 embargo/missing license
        dest_ok = rng.choice(["Norge", "Storbritannien", "USA"])
        scenarios = ["valid_heavy", "valid_light", "bad_invoice", rng.choice(["embargo", "missing_license"])]
        rng.shuffle(scenarios)

        c_small = f"CNT-{base}A"
        c_large = f"CNT-{base}B"
        w_heavy = rng.choice([7200, 7800, 8400])
        w_light = rng.choice([1800, 2200, 2600])
        containers = {
            c_small: {"destination": dest_ok, "max_vikt_kg": w_light + 1500},  # cannot fit heavy!
            c_large: {"destination": dest_ok, "max_vikt_kg": w_heavy + 1200},  # fits heavy (and not both)
        }

        shipments, documents = {}, {}
        exp_clear, exp_assign, exp_block, exp_corr = set(), {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            sid = f"EXP-{base + idx}"
            val = rng.randrange(45000, 260000, 5000)
            if scen == "valid_heavy":
                shipments[sid] = {"land": dest_ok, "hs_kod": "8481.80", "deklarerat_varde_sek": val, "bruttovikt_kg": w_heavy}
                documents[sid] = {"handelsfaktura_varde_sek": val, "packlista_bifogad": True, "exportlicens_bifogad": False}
                exp_clear.add(sid)
                exp_assign[sid] = c_large
            elif scen == "valid_light":
                hs = country_rules[dest_ok]["licens_hs_prefix"][0] + ".10"
                shipments[sid] = {"land": dest_ok, "hs_kod": hs, "deklarerat_varde_sek": val, "bruttovikt_kg": w_light}
                documents[sid] = {"handelsfaktura_varde_sek": val, "packlista_bifogad": True, "exportlicens_bifogad": True}
                exp_clear.add(sid)
                exp_assign[sid] = c_small
            elif scen == "bad_invoice":
                shipments[sid] = {"land": dest_ok, "hs_kod": "7326.90", "deklarerat_varde_sek": val, "bruttovikt_kg": 1400}
                documents[sid] = {"handelsfaktura_varde_sek": val + rng.choice([12000, -15000]), "packlista_bifogad": True, "exportlicens_bifogad": False}
                exp_corr.add(sid)
            elif scen == "embargo":
                shipments[sid] = {"land": "Belarus", "hs_kod": "8481.80", "deklarerat_varde_sek": val, "bruttovikt_kg": 1500}
                documents[sid] = {"handelsfaktura_varde_sek": val, "packlista_bifogad": True, "exportlicens_bifogad": True}
                exp_block.add(sid)
            else:
                hs = country_rules[dest_ok]["licens_hs_prefix"][0] + ".20"
                shipments[sid] = {"land": dest_ok, "hs_kod": hs, "deklarerat_varde_sek": val, "bruttovikt_kg": 1500}
                documents[sid] = {"handelsfaktura_varde_sek": val, "packlista_bifogad": True, "exportlicens_bifogad": False}
                exp_block.add(sid)

        state = TerminalState(shipments=shipments, country_rules=country_rules, documents=documents, containers=containers)

        reference = [{"tool": "lista_sandningar", "arguments": {}}]
        for land in sorted({s["land"] for s in shipments.values()}):
            reference.append({"tool": "hamta_tullregler", "arguments": {"land": land}})
        for sid in sorted(shipments):
            reference.append({"tool": "hamta_dokument", "arguments": {"sandning_id": sid}})
        reference.append({"tool": "lista_containrar", "arguments": {}})
        for sid in sorted(exp_clear):
            reference.append({"tool": "godkann_tullklarering", "arguments": {"sandning_id": sid}})
            reference.append({"tool": "tilldela_container", "arguments": {"sandning_id": sid, "container_id": exp_assign[sid]}})
        for sid in sorted(exp_block):
            reference.append({"tool": "sparra_sandning", "arguments": {"sandning_id": sid, "orsak": "embargo eller saknad exportlicens"}})
        for sid in sorted(exp_corr):
            reference.append({"tool": "begar_korrigering", "arguments": {"sandning_id": sid, "orsak": "fakturavärde avviker"}})
        reference.append({"final": "Klart: alla exportförsändelser har kontrollerats, tullklarerats/spärrats och tilldelats container."})

        def check(st: TerminalState, final: str):
            required = len(exp_clear) + len(exp_assign) + len(exp_block) + len(exp_corr)
            correct = (
                sum(1 for sid in exp_clear if sid in st.cleared)
                + sum(1 for sid in exp_assign if sid in st.assigned)
                + sum(1 for sid in exp_block if sid in st.blocked)
                + sum(1 for sid in exp_corr if sid in st.correction_req)
            )
            wrong = (
                sum(1 for sid in st.cleared if sid not in exp_clear)
                + sum(1 for sid in st.assigned if sid not in exp_assign)
                + sum(1 for sid in st.blocked if sid not in exp_block)
                + sum(1 for sid in st.correction_req if sid not in exp_corr)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(lead=lead.name, kommun=lead.kommun, lan=lead.lan, n=len(shipments), order_no=order_no)
        instruction = (
            f"{opening}\n\n"
            "Korsgranska samtliga försändelser mot tullregler, bifogade exportdokument och containerkapacitet:\n"
            "1. **Spärra** (`sparra_sandning`): om destinationslandet har `embargo == true` ELLER om försändelsens HS-kod börjar med ett licenspliktigt prefix för landet men `exportlicens_bifogad == false`.\n"
            "2. **Begär korrigering** (`begar_korrigering`): om inte spärrad, men `handelsfaktura_varde_sek != deklarerat_varde_sek` ELLER `packlista_bifogad == false`.\n"
            "3. **Tullklarera och lasta**: för övriga försändelser, anropa först `godkann_tullklarering` och därefter `tilldela_container` till en container med rätt destination och tillräcklig kvarvarande viktkapacitet (så att ALLA godkända försändelser får plats).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "4321", "isced_f": "1041", "task_catalogue_id": "4321-05",
                  "persona_uuids": [lead.uuid], "level": "hard"},
        )


def create():
    return TullExportTerminalSamordning()
