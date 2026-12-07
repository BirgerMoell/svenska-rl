"""Transportstyrelsen: körkortsingripande, spärrtid, varning och alkolås (SSYK 3359, ISCED-F 0421).

Authentic Swedish government agency workflow (Transportstyrelsen):
Cross-references traffic-offense reports (`lista_rapporter`) against:
- Police offense details (`hamta_polisrapport`: speed limit, measured speed, BAC promille)
- Driver record (`hamta_korkortsregister`: active 2-year prövotid, prior warnings in 24 months)
- Alcolock application (`hamta_alkolas_ansokan`: eligible for conditional alcolock instead of revocation)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Körkortsingripande Transportstyrelsen ({kommun}, {lan}), handläggare {clerk}, ärendelista #{batch_no}: pröva {n} polisrapporter enligt 5 kap. körkortslagen.",
    "Beslutskö Transportstyrelsen #{batch_no} ({clerk}, {kommun}): bedöm hastighetsöverträdelser (30-sträcka vs landsväg), rattfylleri, prövotid och alkolåsvillkor.",
    "Körkortsprövning Transportstyrelsen ({clerk}, {kommun}): fastställ återkallelse med spärrtid, varning, villkor om alkolås eller lämna utan åtgärd.",
]


@dataclass
class TsState:
    reports: dict
    police: dict
    drivers: dict
    alcolock: dict
    revoked: dict = field(default_factory=dict)          # arende_id -> sparrrtid_manader
    warned: set = field(default_factory=set)
    alco_cond: set = field(default_factory=set)
    no_action: set = field(default_factory=set)


def lista_rapporter(state: TsState):
    return [
        {
            "arende_id": aid,
            **r,
            "aterkallat_manader": state.revoked.get(aid),
            "varning": aid in state.warned,
            "alkolas_beviljat": aid in state.alco_cond,
            "ingen_atgard": aid in state.no_action,
        }
        for aid, r in state.reports.items()
    ]


def hamta_polisrapport(state: TsState, arende_id: str):
    if arende_id not in state.police:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.police[arende_id]}


def hamta_korkortsregister(state: TsState, forare_id: str):
    if forare_id not in state.drivers:
        raise ToolError(f"okänd forare_id: {forare_id}")
    return {"forare_id": forare_id, **state.drivers[forare_id]}


def hamta_alkolas_ansokan(state: TsState, arende_id: str):
    if arende_id not in state.alcolock:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.alcolock[arende_id]}


def aterkalla_korkort(state: TsState, arende_id: str, sparrrtid_manader: int):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.revoked[arende_id] = int(sparrrtid_manader)
    state.warned.discard(arende_id)
    state.alco_cond.discard(arende_id)
    state.no_action.discard(arende_id)
    return {"status": "aterkallat", "arende_id": arende_id, "sparrrtid_manader": int(sparrrtid_manader)}


def meddela_varning(state: TsState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.warned.add(arende_id)
    state.revoked.pop(arende_id, None)
    state.alco_cond.discard(arende_id)
    state.no_action.discard(arende_id)
    return {"status": "varning", "arende_id": arende_id}


def bevilja_alkolas_villkor(state: TsState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.alco_cond.add(arende_id)
    state.revoked.pop(arende_id, None)
    state.warned.discard(arende_id)
    state.no_action.discard(arende_id)
    return {"status": "alkolas_villkor", "arende_id": arende_id}


def lamna_utan_atgard(state: TsState, arende_id: str):
    if arende_id not in state.reports:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.no_action.add(arende_id)
    state.revoked.pop(arende_id, None)
    state.warned.discard(arende_id)
    state.alco_cond.discard(arende_id)
    return {"status": "ingen_atgard", "arende_id": arende_id}


TOOLS = [
    Tool("lista_rapporter", "Listar inkomna polisrapporter om trafikbrott med forare_id och brottstyp ('hastighet'/'rattfylleri').",
         {"type": "object", "properties": {}, "required": []}, lista_rapporter),
    Tool("hamta_polisrapport", "Hämtar väggräns (km/h), uppmätt hastighet (km/h) eller alkoholhalt (promille).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_polisrapport),
    Tool("hamta_korkortsregister", "Hämtar om föraren har pågående 2-årig prövotid eller tidigare varning senaste 2 åren.",
         {"type": "object", "properties": {"forare_id": {"type": "string"}}, "required": ["forare_id"]}, hamta_korkortsregister),
    Tool("hamta_alkolas_ansokan", "Kontrollerar om godkänd ansökan om villkor om alkolås (inkl. läkarintyg) inkommit vid rattfylleri.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_alkolas_ansokan),
    Tool("aterkalla_korkort", "Återkallar körkortet med spärrtid (2 mån för fortkörning, 12 mån för rattfylleri, 24 mån för grovt rattfylleri >= 1.0 promille).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "sparrrtid_manader": {"type": "integer"}},
          "required": ["arende_id", "sparrrtid_manader"]}, aterkalla_korkort, mutates=True),
    Tool("meddela_varning", "Meddelar skriftlig varning vid gränsfall utan prövotid eller tidigare varning.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         meddela_varning, mutates=True),
    Tool("bevilja_alkolas_villkor", "Beviljar villkor om alkolås istället för återkallelse vid rattfylleri med godkänd ansökan och < 1.0 promille.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_alkolas_villkor, mutates=True),
    Tool("lamna_utan_atgard", "Lämnar ärendet utan körkortsingripande vid lindrig hastighetsöverträdelse under ingripandegränsen.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         lamna_utan_atgard, mutates=True),
]


class TransportstyrelsenKorkortsingripande(ToolEnvironment):
    id = "transportstyrelsen_korkortsingripande"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        scenarios = ["speed_30_revoke", "speed_warn", "dui_alcolock", "dui_gross_revoke", "speed_minor_ok"]
        rng.shuffle(scenarios)

        reports, police, drivers, alcolock = {}, {}, {}, {}
        exp_rev, exp_warn, exp_alco, exp_none = {}, set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"TS-{base + idx}"
            fid = f"FOR-{base + idx}"
            drv = sample_persona(rng, split=self._split)

            if scen == "speed_30_revoke":
                # On 30 km/h road, > 20 km/h over -> revocation (2 months)!
                over = rng.randint(22, 32)
                reports[aid] = {"forare_id": fid, "forare": drv.name, "typ": "hastighet"}
                police[aid] = {"hastighetsgrans": 30, "uppmatt_hastighet": 30 + over, "promille": 0.0}
                drivers[fid] = {"provotid": False, "tidigare_varning": False}
                alcolock[aid] = {"godkand_alkolas_ansokan": False}
                exp_rev[aid] = 2
            elif scen == "speed_warn":
                # On 70 km/h road, 26-30 over without prior warning/prövotid -> warning!
                over = rng.randint(26, 30)
                reports[aid] = {"forare_id": fid, "forare": drv.name, "typ": "hastighet"}
                police[aid] = {"hastighetsgrans": 70, "uppmatt_hastighet": 70 + over, "promille": 0.0}
                drivers[fid] = {"provotid": False, "tidigare_varning": False}
                alcolock[aid] = {"godkand_alkolas_ansokan": False}
                exp_warn.add(aid)
            elif scen == "dui_alcolock":
                reports[aid] = {"forare_id": fid, "forare": drv.name, "typ": "rattfylleri"}
                police[aid] = {"hastighetsgrans": 50, "uppmatt_hastighet": 50, "promille": round(rng.uniform(0.35, 0.85), 2)}
                drivers[fid] = {"provotid": False, "tidigare_varning": False}
                alcolock[aid] = {"godkand_alkolas_ansokan": True}
                exp_alco.add(aid)
            elif scen == "dui_gross_revoke":
                reports[aid] = {"forare_id": fid, "forare": drv.name, "typ": "rattfylleri"}
                police[aid] = {"hastighetsgrans": 70, "uppmatt_hastighet": 70, "promille": round(rng.uniform(1.15, 1.85), 2)}
                drivers[fid] = {"provotid": False, "tidigare_varning": False}
                alcolock[aid] = {"godkand_alkolas_ansokan": True}  # >= 1.0 promille -> 24m revocation!
                exp_rev[aid] = 24
            else:
                over = rng.randint(10, 18)
                reports[aid] = {"forare_id": fid, "forare": drv.name, "typ": "hastighet"}
                police[aid] = {"hastighetsgrans": 90, "uppmatt_hastighet": 90 + over, "promille": 0.0}
                drivers[fid] = {"provotid": False, "tidigare_varning": False}
                alcolock[aid] = {"godkand_alkolas_ansokan": False}
                exp_none.add(aid)

        state = TsState(reports=reports, police=police, drivers=drivers, alcolock=alcolock)

        reference = [{"tool": "lista_rapporter", "arguments": {}}]
        for aid in sorted(reports):
            fid = reports[aid]["forare_id"]
            reference.append({"tool": "hamta_polisrapport", "arguments": {"arende_id": aid}})
            reference.append({"tool": "hamta_korkortsregister", "arguments": {"forare_id": fid}})
            reference.append({"tool": "hamta_alkolas_ansokan", "arguments": {"arende_id": aid}})
        for aid, m in sorted(exp_rev.items()):
            reference.append({"tool": "aterkalla_korkort", "arguments": {"arende_id": aid, "sparrrtid_manader": m}})
        for aid in sorted(exp_warn):
            reference.append({"tool": "meddela_varning", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_alco):
            reference.append({"tool": "bevilja_alkolas_villkor", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_none):
            reference.append({"tool": "lamna_utan_atgard", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga körkortsingripanden har prövats enligt 5 kap. körkortslagen."})

        def check(st: TsState, final: str):
            required = len(exp_rev) + len(exp_warn) + len(exp_alco) + len(exp_none)
            correct = (
                sum(1 for aid, m in exp_rev.items() if st.revoked.get(aid) == m)
                + sum(1 for aid in exp_warn if aid in st.warned)
                + sum(1 for aid in exp_alco if aid in st.alco_cond)
                + sum(1 for aid in exp_none if aid in st.no_action)
            )
            wrong = (
                sum(1 for aid, m in st.revoked.items() if exp_rev.get(aid) != m)
                + sum(1 for aid in st.warned if aid not in exp_warn)
                + sum(1 for aid in st.alco_cond if aid not in exp_alco)
                + sum(1 for aid in st.no_action if aid not in exp_none)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(reports), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ärende enligt Transportstyrelsens praxis:\n"
            "- **Rattfylleri (`typ == \"rattfylleri\"`)**:\n"
            "  - Om `promille >= 1.0`: `aterkalla_korkort(sparrrtid_manader=24)` (grovt rattfylleri, ej alkolås i denna prövning).\n"
            "  - Om `0.2 <= promille < 1.0`: anropa `bevilja_alkolas_villkor` om `godkand_alkolas_ansokan == true`, annars `aterkalla_korkort(sparrrtid_manader=12)`.\n"
            "- **Hastighetsöverträdelse (`over = uppmatt_hastighet - hastighetsgrans`)**:\n"
            "  - På 30-väg (`hastighetsgrans <= 30`): om `over > 20` -> `aterkalla_korkort(2)`; om `16 <= over <= 20` -> `meddela_varning` (eller `aterkalla_korkort(2)` om `tidigare_varning == true`); annars `lamna_utan_atgard`.\n"
            "  - På väg >= 40 km/h: om `over > 30` -> `aterkalla_korkort(2)`; om `25 <= over <= 30` -> `meddela_varning` (eller `aterkalla_korkort(2)` om `tidigare_varning == true`); annars `lamna_utan_atgard`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=28,
            meta={"ssyk_code": "3359", "isced_f": "0421", "agency": "Transportstyrelsen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return TransportstyrelsenKorkortsingripande()
