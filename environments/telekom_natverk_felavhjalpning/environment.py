"""Telekom-NOC: larmkorrelation, optisk telemetri, underhållsfönster och fältutryckning (SSYK 7420, ISCED-F 0732).

Grounded in `task_catalogue` blueprint `7420-03` (Elektronikreparatörer och
kommunikationselektriker m.fl.: "Konfigurerar routingprotokoll och
nätverksutrustning i accessnät för teleoperatör samt felsöker larm") +
`naiss-se/swedish-personas-v3`.

Deep 8-tool NOC workflow requiring cross-referencing 4 operational systems:
- Active alarms (`lista_larm`)
- Node telemetry: optical dBm, BGP state, PSU (`hamta_nodstatus`)
- Planned maintenance windows (`lista_underhallsfonster` — hidden distractor!)
- Customer SLA tier (`hamta_kund_sla`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "NOC-larmlista skift #{shift_no} ({kommun}, {lan}), drifttekniker {tech}: felsök {n} aktiva accessnätslarm mot telemetri, underhållsfönster och kund-SLA.",
    "Nätverksövervakningen i {kommun} ({tech}): kontrollera alltid pågående servicefönster och optisk signalnivå innan fälttekniker skickas ut.",
    "Larmkö accessnät #{shift_no} — {tech}, {kommun}: särskilj planerat underhåll, mjukvarufel (BGP), fysiska fiber/kraftfel och falsklarm.",
]


@dataclass
class NocState:
    alarms: dict
    telemetry: dict
    maintenance: list
    slas: dict
    linked_maint: dict = field(default_factory=dict)     # larm_id -> underhall_id
    bgp_restarted: set = field(default_factory=set)      # {larm_id}
    dispatched: dict = field(default_factory=dict)       # larm_id -> prioritet
    closed_false: set = field(default_factory=set)       # {larm_id}


def lista_larm(state: NocState):
    return [
        {
            "larm_id": lid,
            **a,
            "lankad_underhall": state.linked_maint.get(lid),
            "bgp_omstartad": lid in state.bgp_restarted,
            "falttekniker_prio": state.dispatched.get(lid),
            "stangt_falsklarm": lid in state.closed_false,
        }
        for lid, a in state.alarms.items()
    ]


def hamta_nodstatus(state: NocState, nod_id: str):
    if nod_id not in state.telemetry:
        raise ToolError(f"okänd nod_id: {nod_id}")
    return {"nod_id": nod_id, **state.telemetry[nod_id]}


def lista_underhallsfonster(state: NocState):
    return list(state.maintenance)


def hamta_kund_sla(state: NocState, kund_id: str):
    if kund_id not in state.slas:
        raise ToolError(f"okänd kund_id: {kund_id}")
    return {"kund_id": kund_id, **state.slas[kund_id]}


def lanka_till_underhall(state: NocState, larm_id: str, underhall_id: str):
    if larm_id not in state.alarms:
        raise ToolError(f"okänd larm_id: {larm_id}")
    valid_ids = {m["underhall_id"] for m in state.maintenance}
    if underhall_id not in valid_ids:
        raise ToolError(f"okänd underhall_id: {underhall_id}")
    state.linked_maint[larm_id] = underhall_id
    state.bgp_restarted.discard(larm_id)
    state.dispatched.pop(larm_id, None)
    state.closed_false.discard(larm_id)
    return {"status": "lankad", "larm_id": larm_id, "underhall_id": underhall_id}


def starta_om_bgp_session(state: NocState, larm_id: str):
    if larm_id not in state.alarms:
        raise ToolError(f"okänd larm_id: {larm_id}")
    state.bgp_restarted.add(larm_id)
    state.linked_maint.pop(larm_id, None)
    state.dispatched.pop(larm_id, None)
    state.closed_false.discard(larm_id)
    return {"status": "bgp_omstartad", "larm_id": larm_id}


def skicka_falttekniker(state: NocState, larm_id: str, prioritet: str):
    if larm_id not in state.alarms:
        raise ToolError(f"okänd larm_id: {larm_id}")
    if prioritet not in ("P1", "P2"):
        raise ToolError("prioritet måste vara 'P1' eller 'P2'")
    state.dispatched[larm_id] = prioritet
    state.linked_maint.pop(larm_id, None)
    state.bgp_restarted.discard(larm_id)
    state.closed_false.discard(larm_id)
    return {"status": "falttekniker_utskickad", "larm_id": larm_id, "prioritet": prioritet}


def stang_falsklarm(state: NocState, larm_id: str):
    if larm_id not in state.alarms:
        raise ToolError(f"okänd larm_id: {larm_id}")
    state.closed_false.add(larm_id)
    state.linked_maint.pop(larm_id, None)
    state.bgp_restarted.discard(larm_id)
    state.dispatched.pop(larm_id, None)
    return {"status": "stangt_falsklarm", "larm_id": larm_id}


TOOLS = [
    Tool("lista_larm", "Listar aktiva nätverkslarm med nod_id och berörd kund_id.",
         {"type": "object", "properties": {}, "required": []}, lista_larm),
    Tool("hamta_nodstatus", "Hämtar realtidstelemetri för en nod: optisk ineffekt (dBm), BGP-status ('up'/'down') och kraftaggregat PSU ('ok'/'fel').",
         {"type": "object", "properties": {"nod_id": {"type": "string"}}, "required": ["nod_id"]}, hamta_nodstatus),
    Tool("lista_underhallsfonster", "Listar pågående godkända service- och underhållsfönster med berörda nod_id.",
         {"type": "object", "properties": {}, "required": []}, lista_underhallsfonster),
    Tool("hamta_kund_sla", "Hämtar kundens SLA-klass ('kritisk' -> P1, 'standard' -> P2).",
         {"type": "object", "properties": {"kund_id": {"type": "string"}}, "required": ["kund_id"]}, hamta_kund_sla),
    Tool("lanka_till_underhall", "Kopplar ett larm till ett aktivt underhållsfönster (tystar larmet utan utryckning).",
         {"type": "object", "properties": {"larm_id": {"type": "string"}, "underhall_id": {"type": "string"}},
          "required": ["larm_id", "underhall_id"]}, lanka_till_underhall, mutates=True),
    Tool("starta_om_bgp_session", "Startar om BGP-sessionen på distans när optisk signal och PSU är ok men BGP är nere.",
         {"type": "object", "properties": {"larm_id": {"type": "string"}}, "required": ["larm_id"]},
         starta_om_bgp_session, mutates=True),
    Tool("skicka_falttekniker", "Skickar fälttekniker med prioritet 'P1' eller 'P2' vid fysiskt fel (optisk effekt < -28 dBm eller PSU-fel).",
         {"type": "object", "properties": {"larm_id": {"type": "string"}, "prioritet": {"type": "string"}},
          "required": ["larm_id", "prioritet"]}, skicka_falttekniker, mutates=True),
    Tool("stang_falsklarm", "Stänger larmet som falsklarm när optisk nivå, PSU och BGP alla är normala.",
         {"type": "object", "properties": {"larm_id": {"type": "string"}}, "required": ["larm_id"]},
         stang_falsklarm, mutates=True),
]


class TelekomNatverkFelavhjalpning(ToolEnvironment):
    id = "telekom_natverk_felavhjalpning"

    def generate(self, rng):
        tech = sample_persona(rng, split=self._split, employed_only=True)
        shift_no = rng.randint(100, 999)
        base = rng.randint(200, 880)

        scenarios = ["maint_window", "fiber_cut_p1", "psu_fail_p2", "bgp_flap", "false_alarm"]
        rng.shuffle(scenarios)

        alarms, telemetry, slas, maintenance = {}, {}, {}, []
        exp_maint, exp_bgp, exp_disp, exp_false = {}, set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            lid = f"ALM-{base + idx}"
            nid = f"NOD-{base + idx}"
            kid = f"KND-{base + idx}"
            if scen == "maint_window":
                uid = f"CHG-{base + idx}"
                alarms[lid] = {"nod_id": nid, "kund_id": kid, "larmtext": "LINK_DOWN"}
                telemetry[nid] = {"optisk_dbm": -40.0, "bgp_status": "down", "psu_status": "fel"}  # looks severe, but planned maintenance!
                slas[kid] = {"sla_klass": "kritisk"}
                maintenance.append({"underhall_id": uid, "nod_id": nid, "aktivt_nu": True, "beskrivning": "Planerat fiberbyte"})
                exp_maint[lid] = uid
            elif scen == "fiber_cut_p1":
                alarms[lid] = {"nod_id": nid, "kund_id": kid, "larmtext": "LOS_OPTICAL"}
                telemetry[nid] = {"optisk_dbm": round(rng.uniform(-38.0, -30.0), 1), "bgp_status": "down", "psu_status": "ok"}
                slas[kid] = {"sla_klass": "kritisk"}
                exp_disp[lid] = "P1"
            elif scen == "psu_fail_p2":
                alarms[lid] = {"nod_id": nid, "kund_id": kid, "larmtext": "POWER_FAULT"}
                telemetry[nid] = {"optisk_dbm": -12.4, "bgp_status": "up", "psu_status": "fel"}
                slas[kid] = {"sla_klass": "standard"}
                exp_disp[lid] = "P2"
            elif scen == "bgp_flap":
                alarms[lid] = {"nod_id": nid, "kund_id": kid, "larmtext": "BGP_PEER_DOWN"}
                telemetry[nid] = {"optisk_dbm": round(rng.uniform(-16.0, -9.0), 1), "bgp_status": "down", "psu_status": "ok"}
                slas[kid] = {"sla_klass": "standard"}
                exp_bgp.add(lid)
            else:
                alarms[lid] = {"nod_id": nid, "kund_id": kid, "larmtext": "TRANSIENT_SPIKE"}
                telemetry[nid] = {"optisk_dbm": round(rng.uniform(-14.0, -8.0), 1), "bgp_status": "up", "psu_status": "ok"}
                slas[kid] = {"sla_klass": "standard"}
                exp_false.add(lid)

        state = NocState(alarms=alarms, telemetry=telemetry, maintenance=maintenance, slas=slas)

        reference = [
            {"tool": "lista_larm", "arguments": {}},
            {"tool": "lista_underhallsfonster", "arguments": {}},
        ]
        for lid in sorted(alarms):
            reference.append({"tool": "hamta_nodstatus", "arguments": {"nod_id": alarms[lid]["nod_id"]}})
            reference.append({"tool": "hamta_kund_sla", "arguments": {"kund_id": alarms[lid]["kund_id"]}})
        for lid, uid in sorted(exp_maint.items()):
            reference.append({"tool": "lanka_till_underhall", "arguments": {"larm_id": lid, "underhall_id": uid}})
        for lid, prio in sorted(exp_disp.items()):
            reference.append({"tool": "skicka_falttekniker", "arguments": {"larm_id": lid, "prioritet": prio}})
        for lid in sorted(exp_bgp):
            reference.append({"tool": "starta_om_bgp_session", "arguments": {"larm_id": lid}})
        for lid in sorted(exp_false):
            reference.append({"tool": "stang_falsklarm", "arguments": {"larm_id": lid}})
        reference.append({"final": "Klart: samtliga accessnätslarm är korrelerade och åtgärdade."})

        def check(st: NocState, final: str):
            required = len(exp_maint) + len(exp_bgp) + len(exp_disp) + len(exp_false)
            correct = (
                sum(1 for lid, u in exp_maint.items() if st.linked_maint.get(lid) == u)
                + sum(1 for lid in exp_bgp if lid in st.bgp_restarted)
                + sum(1 for lid, p in exp_disp.items() if st.dispatched.get(lid) == p)
                + sum(1 for lid in exp_false if lid in st.closed_false)
            )
            wrong = (
                sum(1 for lid, u in st.linked_maint.items() if exp_maint.get(lid) != u)
                + sum(1 for lid in st.bgp_restarted if lid not in exp_bgp)
                + sum(1 for lid, p in st.dispatched.items() if exp_disp.get(lid) != p)
                + sum(1 for lid in st.closed_false if lid not in exp_false)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(tech=tech.name, kommun=tech.kommun, lan=tech.lan, n=len(alarms), shift_no=shift_no)
        instruction = (
            f"{opening}\n\n"
            "Åtgärda varje larm i följande prioritetsordning:\n"
            "1. **Länka till underhåll** (`lanka_till_underhall`): om noden ingår i ett underhållsfönster med `aktivt_nu == true` (skicka ALDRIG tekniker under aktivt underhåll).\n"
            "2. **Skicka fälttekniker** (`skicka_falttekniker`): om inget aktivt underhåll pågår OCH (`optisk_dbm < -28.0` ELLER `psu_status == \"fel\"`). Sätt `prioritet = \"P1\"` för `sla_klass == \"kritisk\"`, annars `\"P2\"`.\n"
            "3. **Starta om BGP** (`starta_om_bgp_session`): om optisk effekt >= -28.0 och `psu_status == \"ok\"` men `bgp_status == \"down\"`.\n"
            "4. **Stäng falsklarm** (`stang_falsklarm`): om optisk effekt >= -28.0, `psu_status == \"ok\"` och `bgp_status == \"up\"`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "7420", "isced_f": "0732", "task_catalogue_id": "7420-03",
                  "persona_uuids": [tech.uuid], "level": "hard"},
        )


def create():
    return TelekomNatverkFelavhjalpning()
