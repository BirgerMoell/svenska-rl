"""Trafikverket: spårtilldelning, banarbete och akut hastighetsnedsättning (SSYK 2142, ISCED-F 0714).

Authentic Swedish government agency workflow (Trafikverket):
Cross-references train-path & track-work requests (`lista_sparanmalningar`) against:
- Track section status (`hamta_strackstatus`: single/double track, existing commuter slots, diversion corridor)
- Track-maintenance criticality (`hamta_underhallsstatus`: critical rail/switch defect vs routine)
- Operations-center alerts (`hamta_trafikledningsmejl`: hidden acute rail-break closure!)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Tågplan och banarbete Trafikverket ({kommun}, {lan}), trafikplanerare {planner}, ärendebunt #{batch_no}: samordna {n} spåransökningar mot sträckstatus och trafikledningsmeddelanden.",
    "Kapacitetstilldelning Trafikverket #{batch_no} ({planner}, {kommun}): prioritera akuta säkerhetsarbeten, omled godståg vid enkelspårsavstängning och godkänn konfliktfria tåglägen.",
    "Driftplanering järnväg Trafikverket ({planner}, {kommun}): läs trafikledningens meddelanden och sträckkapacitet innan spårtider fastställs.",
]


@dataclass
class TrvState:
    requests: dict
    sections: dict
    maint: dict
    alerts: list
    granted: set = field(default_factory=set)
    rerouted: dict = field(default_factory=dict)         # arende_id -> omledningsstracka
    rejected: set = field(default_factory=set)
    acute_work: set = field(default_factory=set)


def lista_sparanmalningar(state: TrvState):
    return [
        {
            "arende_id": aid,
            **r,
            "beviljad": aid in state.granted,
            "omledd_till": state.rerouted.get(aid),
            "avvisad": aid in state.rejected,
            "akut_banarbete": aid in state.acute_work,
        }
        for aid, r in state.requests.items()
    ]


def hamta_strackstatus(state: TrvState, stracka_id: str):
    if stracka_id not in state.sections:
        raise ToolError(f"okänd stracka_id: {stracka_id}")
    return {"stracka_id": stracka_id, **state.sections[stracka_id]}


def hamta_underhallsstatus(state: TrvState, arende_id: str):
    if arende_id not in state.maint:
        raise ToolError(f"okänd arende_id: {arende_id}")
    return {"arende_id": arende_id, **state.maint[arende_id]}


def hamta_trafikledningsmejl(state: TrvState):
    return list(state.alerts)


def bevilja_spartid(state: TrvState, arende_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted.add(arende_id)
    state.rerouted.pop(arende_id, None)
    state.rejected.discard(arende_id)
    state.acute_work.discard(arende_id)
    return {"status": "beviljad", "arende_id": arende_id}


def omleda_tagtrafik(state: TrvState, arende_id: str, omledningsstracka: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.rerouted[arende_id] = omledningsstracka
    state.granted.discard(arende_id)
    state.rejected.discard(arende_id)
    state.acute_work.discard(arende_id)
    return {"status": "omledd", "arende_id": arende_id, "omledningsstracka": omledningsstracka}


def avvisa_konflikt(state: TrvState, arende_id: str, orsak: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.rejected.add(arende_id)
    state.granted.discard(arende_id)
    state.rerouted.pop(arende_id, None)
    state.acute_work.discard(arende_id)
    return {"status": "avvisad", "arende_id": arende_id, "orsak": orsak}


def prioritera_akut_banarbete(state: TrvState, arende_id: str):
    if arende_id not in state.requests:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.acute_work.add(arende_id)
    state.granted.discard(arende_id)
    state.rerouted.pop(arende_id, None)
    state.rejected.discard(arende_id)
    return {"status": "akut_banarbete_prioriterat", "arende_id": arende_id}


TOOLS = [
    Tool("lista_sparanmalningar", "Listar inkomna ansökningar om tågläge eller banarbete med stracka_id och typ ('persontag'/'godstag'/'banarbete').",
         {"type": "object", "properties": {}, "required": []}, lista_sparanmalningar),
    Tool("hamta_strackstatus", "Hämtar sträckans kapacitet (ledig_kapacitet true/false) och ev. tillgänglig `omledningsstracka`.",
         {"type": "object", "properties": {"stracka_id": {"type": "string"}}, "required": ["stracka_id"]}, hamta_strackstatus),
    Tool("hamta_underhallsstatus", "Hämtar om ett banarbete avser ett säkerhetskritiskt spårfel (`sakerhetskritiskt == true`).",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, hamta_underhallsstatus),
    Tool("hamta_trafikledningsmejl", "Läser akuta meddelanden från Trafikverkets trafikledning (kan ange tillfälligt totalstopp på en sträcka).",
         {"type": "object", "properties": {}, "required": []}, hamta_trafikledningsmejl),
    Tool("bevilja_spartid", "Beviljar tågläge eller rutinmässigt banarbete när sträckan är öppen och har ledig kapacitet.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         bevilja_spartid, mutates=True),
    Tool("omleda_tagtrafik", "Omleder godståg/persontåg till angiven `omledningsstracka` när ordinarie sträcka saknar kapacitet eller är stängd men omledning finns.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "omledningsstracka": {"type": "string"}},
          "required": ["arende_id", "omledningsstracka"]}, omleda_tagtrafik, mutates=True),
    Tool("avvisa_konflikt", "Avvisar ansökan när sträckan är full/stängd, ingen omledning finns och det inte är säkerhetskritiskt banarbete.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avvisa_konflikt, mutates=True),
    Tool("prioritera_akut_banarbete", "Ger företräde åt säkerhetskritiskt banarbete (rälsbrott/växelfel) även om sträckan är fullbelagd.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]},
         prioritera_akut_banarbete, mutates=True),
]


class TrafikverketBanarbeteSpartilldelning(ToolEnvironment):
    id = "trafikverket_banarbete_spartilldelning"

    def generate(self, rng):
        planner = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        s_open = f"STR-{base}1"
        s_closed_alt = f"STR-{base}2"
        s_full_noalt = f"STR-{base}3"
        alt_corridor = f"OML-{base}9"

        sections = {
            s_open: {"namn": "Västra stambanan del A", "ledig_kapacitet": True, "omledningsstracka": None},
            s_closed_alt: {"namn": "Södra stambanan del B", "ledig_kapacitet": True, "omledningsstracka": alt_corridor},  # closed by alert!
            s_full_noalt: {"namn": "Malmbanan enkelspår", "ledig_kapacitet": False, "omledningsstracka": None},
        }
        alerts = [
            {
                "fran": "Trafikledningen Driftcentral",
                "text": f"AKUT TOTALSTOPP på {s_closed_alt} p.g.a. nedriven kontaktledning kl. 08–16. All tågtrafik på {s_closed_alt} måste omledas om omledningssträcka finns.",
            }
        ]

        scenarios = ["grant_open", "reroute_closed", "acute_maint", "reject_full"]
        rng.shuffle(scenarios)

        requests, maint = {}, {}
        exp_grant, exp_reroute, exp_rej, exp_acute = set(), {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            aid = f"TRV-{base + idx}"
            if scen == "grant_open":
                requests[aid] = {"stracka_id": s_open, "typ": "persontag", "operatortag": f"SJ-{rng.randint(100, 999)}"}
                maint[aid] = {"sakerhetskritiskt": False}
                exp_grant.add(aid)
            elif scen == "reroute_closed":
                requests[aid] = {"stracka_id": s_closed_alt, "typ": "godstag", "operatortag": f"GC-{rng.randint(1000, 9999)}"}
                maint[aid] = {"sakerhetskritiskt": False}
                exp_reroute[aid] = alt_corridor
            elif scen == "acute_maint":
                requests[aid] = {"stracka_id": s_full_noalt, "typ": "banarbete", "operatortag": "Infranord Akut"}
                maint[aid] = {"sakerhetskritiskt": True}
                exp_acute.add(aid)
            else:
                requests[aid] = {"stracka_id": s_full_noalt, "typ": "godstag", "operatortag": f"HR-{rng.randint(1000, 9999)}"}
                maint[aid] = {"sakerhetskritiskt": False}
                exp_rej.add(aid)

        state = TrvState(requests=requests, sections=sections, maint=maint, alerts=alerts)

        reference = [
            {"tool": "lista_sparanmalningar", "arguments": {}},
            {"tool": "hamta_trafikledningsmejl", "arguments": {}},
        ]
        for sid in sorted(sections):
            reference.append({"tool": "hamta_strackstatus", "arguments": {"stracka_id": sid}})
        for aid in sorted(requests):
            reference.append({"tool": "hamta_underhallsstatus", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_grant):
            reference.append({"tool": "bevilja_spartid", "arguments": {"arende_id": aid}})
        for aid, alt in sorted(exp_reroute.items()):
            reference.append({"tool": "omleda_tagtrafik", "arguments": {"arende_id": aid, "omledningsstracka": alt}})
        for aid in sorted(exp_acute):
            reference.append({"tool": "prioritera_akut_banarbete", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_rej):
            reference.append({"tool": "avvisa_konflikt", "arguments": {"arende_id": aid, "orsak": "kapacitetsbrist utan omledningssträcka"}})
        reference.append({"final": "Klart: spårtilldelning, omledning och akuta banarbeten är samordnade."})

        def check(st: TrvState, final: str):
            required = len(exp_grant) + len(exp_reroute) + len(exp_rej) + len(exp_acute)
            correct = (
                sum(1 for aid in exp_grant if aid in st.granted)
                + sum(1 for aid, a in exp_reroute.items() if st.rerouted.get(aid) == a)
                + sum(1 for aid in exp_rej if aid in st.rejected)
                + sum(1 for aid in exp_acute if aid in st.acute_work)
            )
            wrong = (
                sum(1 for aid in st.granted if aid not in exp_grant)
                + sum(1 for aid, a in st.rerouted.items() if exp_reroute.get(aid) != a)
                + sum(1 for aid in st.rejected if aid not in exp_rej)
                + sum(1 for aid in st.acute_work if aid not in exp_acute)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=planner.kommun, lan=planner.lan, planner=planner.name, n=len(requests), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje spåransökan i följande prioritetsordning:\n"
            "1. **Akut banarbete** (`prioritera_akut_banarbete`): om `typ == \"banarbete\"` OCH `sakerhetskritiskt == true`.\n"
            "2. **Kontrollera hinder**: en sträcka är blockerad om `ledig_kapacitet == false` ELLER om ett akut totalstopp för sträckan finns i `hamta_trafikledningsmejl`.\n"
            "3. Om sträckan är blockerad: anropa `omleda_tagtrafik` med `omledningsstracka` om sådan finns för tågtrafik, annars `avvisa_konflikt`.\n"
            "4. Om sträckan är öppen och har ledig kapacitet: anropa `bevilja_spartid`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2142", "isced_f": "0714", "agency": "Trafikverket",
                  "persona_uuids": [planner.uuid], "level": "hard"},
        )


def create():
    return TrafikverketBanarbeteSpartilldelning()
