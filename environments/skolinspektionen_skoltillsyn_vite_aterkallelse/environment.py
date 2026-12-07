"""Skolinspektionen: skoltillsyn (26 kap. Skollagen), vite och återkallelse av friskolegodkännande (SSYK 2351, ISCED-F 0111).

Authentic Swedish Schools Inspectorate (Skolinspektionen) supervision workflow under 26 kap. Skollagen:
- Lists inspected schools (`lista_skoltillsyn`)
- Fetches quality/compliance audit (`hamta_skolgranskning`: allvarlig_brist_sarskilt_stod, brist_trygghet)
- Fetches prior orders & school type (`hamta_tillsynshistorik`: huvudman 'kommunal' vs 'fristående', tidigare_forelaggande_ej_atgardat)
- Actions: `avsluta_godkand`, `forelaggande_ratta`, `forelaggande_med_vite`, `aterkalla_godkannande`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Skoltillsynsbunt #{batch_no}, Skolinspektionen ({kommun}, {lan}), utredare {clerk}: fatta tillsynsbeslut för {n} skolenheter enligt 26 kap. skollagen.",
    "Tillsynsgranskning #{batch_no} (Skolinspektionen, {clerk}): pröva föreläggande, vitesföreläggande och återkallelse av godkännande för fristående skolor.",
    "Ärendelista Skolinspektionen ({clerk}, {kommun}): avsluta godkända skolor, förelägg om rättelse (med eller utan vite) eller återkalla tillstånd.",
]


@dataclass
class SkolInspState:
    schools: dict
    audits: dict
    history: dict
    closed_ok: set = field(default_factory=set)
    order_plain: set = field(default_factory=set)
    order_vite: set = field(default_factory=set)
    revoked: set = field(default_factory=set)


def lista_skoltillsyn(state: SkolInspState):
    return [
        {
            "skol_id": sid,
            **s,
            "avslutad_godkand": sid in state.closed_ok,
            "forelaggande": sid in state.order_plain,
            "forelaggande_vite": sid in state.order_vite,
            "godkannande_aterkallat": sid in state.revoked,
        }
        for sid, s in state.schools.items()
    ]


def hamta_skolgranskning(state: SkolInspState, skol_id: str):
    if skol_id not in state.audits:
        raise ToolError(f"okänt skol_id: {skol_id}")
    return {"skol_id": skol_id, **state.audits[skol_id]}


def hamta_tillsynshistorik(state: SkolInspState, skol_id: str):
    if skol_id not in state.history:
        raise ToolError(f"okänt skol_id: {skol_id}")
    return {"skol_id": skol_id, **state.history[skol_id]}


def avsluta_godkand(state: SkolInspState, skol_id: str):
    if skol_id not in state.schools:
        raise ToolError(f"okänt skol_id: {skol_id}")
    state.closed_ok.add(skol_id)
    state.order_plain.discard(skol_id)
    state.order_vite.discard(skol_id)
    state.revoked.discard(skol_id)
    return {"status": "avslutad_godkand", "skol_id": skol_id}


def forelaggande_ratta(state: SkolInspState, skol_id: str, orsak: str):
    if skol_id not in state.schools:
        raise ToolError(f"okänt skol_id: {skol_id}")
    state.order_plain.add(skol_id)
    state.closed_ok.discard(skol_id)
    state.order_vite.discard(skol_id)
    state.revoked.discard(skol_id)
    return {"status": "forelaggande", "skol_id": skol_id, "orsak": orsak}


def forelaggande_med_vite(state: SkolInspState, skol_id: str, orsak: str):
    if skol_id not in state.schools:
        raise ToolError(f"okänt skol_id: {skol_id}")
    state.order_vite.add(skol_id)
    state.closed_ok.discard(skol_id)
    state.order_plain.discard(skol_id)
    state.revoked.discard(skol_id)
    return {"status": "forelaggande_vite", "skol_id": skol_id, "orsak": orsak}


def aterkalla_godkannande(state: SkolInspState, skol_id: str, orsak: str):
    if skol_id not in state.schools:
        raise ToolError(f"okänt skol_id: {skol_id}")
    state.revoked.add(skol_id)
    state.closed_ok.discard(skol_id)
    state.order_plain.discard(skol_id)
    state.order_vite.discard(skol_id)
    return {"status": "godkannande_aterkallat", "skol_id": skol_id, "orsak": orsak}


TOOLS = [
    Tool("lista_skoltillsyn", "Listar granskade skolenheter med skol_id, skola och huvudman ('kommunal' eller 'fristaende').",
         {"type": "object", "properties": {}, "required": []}, lista_skoltillsyn),
    Tool("hamta_skolgranskning", "Hämtar allvarlig_brist (bool — t.ex. särskilt stöd/trygghet) och mindre_brist (bool).",
         {"type": "object", "properties": {"skol_id": {"type": "string"}}, "required": ["skol_id"]}, hamta_skolgranskning),
    Tool("hamta_tillsynshistorik", "Hämtar om tidigare föreläggande för samma brist ej åtgärdats (obestridd_passivitet_efter_forelaggande: bool).",
         {"type": "object", "properties": {"skol_id": {"type": "string"}}, "required": ["skol_id"]}, hamta_tillsynshistorik),
    Tool("avsluta_godkand", "Avslutar tillsynen utan åtgärd när inga brister konstaterats.",
         {"type": "object", "properties": {"skol_id": {"type": "string"}}, "required": ["skol_id"]}, avsluta_godkand, mutates=True),
    Tool("forelaggande_ratta", "Utfärdar vanligt föreläggande (26 kap. 10 §) vid förstagångsbrist.",
         {"type": "object", "properties": {"skol_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["skol_id", "orsak"]}, forelaggande_ratta, mutates=True),
    Tool("forelaggande_med_vite", "Utfärdar föreläggande med vite (26 kap. 27 §) för kommunal skola som inte följt tidigare föreläggande, eller fristående skola med mindre brist efter föreläggande.",
         {"type": "object", "properties": {"skol_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["skol_id", "orsak"]}, forelaggande_med_vite, mutates=True),
    Tool("aterkalla_godkannande", "Återkallar godkännande (26 kap. 13 §) för fristående skola med allvarlig brist som inte följt tidigare föreläggande.",
         {"type": "object", "properties": {"skol_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["skol_id", "orsak"]}, aterkalla_godkannande, mutates=True),
]


class SkolinspektionenSkoltillsynViteAterkallelse(ToolEnvironment):
    id = "skolinspektionen_skoltillsyn_vite_aterkallelse"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["clean_ok", "first_order", "muni_vite", "private_revoke"]
        rng.shuffle(scenarios)

        schools, audits, history = {}, {}, {}
        exp_ok, exp_pl, exp_vt, exp_rv = set(), set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            sid = f"SKI-{base + idx}"
            if scen == "clean_ok":
                schools[sid] = {"skola": f"Björkskolan {idx}", "huvudman": "kommunal"}
                audits[sid] = {"allvarlig_brist": False, "mindre_brist": False}
                history[sid] = {"obestridd_passivitet_efter_forelaggande": False}
                exp_ok.add(sid)
            elif scen == "first_order":
                schools[sid] = {"skola": f"Nordiska Kunskapsskolan {idx}", "huvudman": "fristaende"}
                audits[sid] = {"allvarlig_brist": True, "mindre_brist": False}
                history[sid] = {"obestridd_passivitet_efter_forelaggande": False}
                exp_pl.add(sid)
            elif scen == "muni_vite":
                schools[sid] = {"skola": f"Centralskolan {idx}", "huvudman": "kommunal"}
                audits[sid] = {"allvarlig_brist": True, "mindre_brist": False}
                history[sid] = {"obestridd_passivitet_efter_forelaggande": True}
                exp_vt.add(sid)
            else:
                schools[sid] = {"skola": f"Svea Friskola {idx}", "huvudman": "fristaende"}
                audits[sid] = {"allvarlig_brist": True, "mindre_brist": False}
                history[sid] = {"obestridd_passivitet_efter_forelaggande": True}
                exp_rv.add(sid)

        state = SkolInspState(schools=schools, audits=audits, history=history)

        reference = [{"tool": "lista_skoltillsyn", "arguments": {}}]
        for sid in sorted(schools):
            reference.append({"tool": "hamta_skolgranskning", "arguments": {"skol_id": sid}})
            reference.append({"tool": "hamta_tillsynshistorik", "arguments": {"skol_id": sid}})
        for sid in sorted(exp_ok):
            reference.append({"tool": "avsluta_godkand", "arguments": {"skol_id": sid}})
        for sid in sorted(exp_rv):
            reference.append({"tool": "aterkalla_godkannande", "arguments": {"skol_id": sid, "orsak": "allvarlig brist ej åtgärdad efter föreläggande (26 kap. 13 §)"}})
        for sid in sorted(exp_vt):
            reference.append({"tool": "forelaggande_med_vite", "arguments": {"skol_id": sid, "orsak": "tidigare föreläggande ej följt (26 kap. 27 §)"}})
        for sid in sorted(exp_pl):
            reference.append({"tool": "forelaggande_ratta", "arguments": {"skol_id": sid, "orsak": "förstagångsbrist enligt 26 kap. 10 § skollagen"}})
        reference.append({"final": "Klart: samtliga skoltillsynsärenden vid Skolinspektionen har beslutats."})

        def check(st: SkolInspState, final: str):
            required = len(exp_ok) + len(exp_pl) + len(exp_vt) + len(exp_rv)
            correct = (
                sum(1 for s in exp_ok if s in st.closed_ok)
                + sum(1 for s in exp_pl if s in st.order_plain)
                + sum(1 for s in exp_vt if s in st.order_vite)
                + sum(1 for s in exp_rv if s in st.revoked)
            )
            wrong = (
                sum(1 for s in st.closed_ok if s not in exp_ok)
                + sum(1 for s in st.order_plain if s not in exp_pl)
                + sum(1 for s in st.order_vite if s not in exp_vt)
                + sum(1 for s in st.revoked if s not in exp_rv)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(schools), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Fatta beslut för varje skola i strikt prioritetsordning:\n"
            "1. **Avsluta godkänd** (`avsluta_godkand`): om `allvarlig_brist == false` och `mindre_brist == false`.\n"
            "2. **Återkalla godkännande** (`aterkalla_godkannande`): om `huvudman == \"fristaende\"`, `allvarlig_brist == true` och `obestridd_passivitet_efter_forelaggande == true`.\n"
            "3. **Föreläggande med vite** (`forelaggande_med_vite`): om `obestridd_passivitet_efter_forelaggande == true` (kommunal skola eller mindre brist).\n"
            "4. **Vanligt föreläggande** (`forelaggande_ratta`): om brist föreligger men `obestridd_passivitet_efter_forelaggande == false`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2351", "isced_f": "0111", "agency": "Skolinspektionen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return SkolinspektionenSkoltillsynViteAterkallelse()
