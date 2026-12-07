"""Åklagarmyndigheten: åtalsprövning, strafföreläggande (48 kap. RB) och nedläggning av förundersökning (SSYK 2611, ISCED-F 0421).

Authentic Swedish Prosecution Authority (Åklagarmyndigheten) case-decision workflow under RB:
- Lists police preliminary investigations (`lista_forundersokningar`)
- Fetches evidence & confession status (`hamta_bevislage`: tillrackliga_skal, erkant_brott, brottstyp_boter_villkorlig)
- Fetches prescription & prior criminal record (`hamta_preskription_och_register`: preskriberat: bool)
- Actions: `lagg_ned_forundersokning`, `utfarda_straffforelaggande`, `vack_atal_tingsratt`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Åklagarkammaren i {kommun} ({lan}), kammaråklagare {clerk}, bunt #{batch_no}: fatta beslut i åtalsfrågan för {n} redovisade förundersökningar enligt RB.",
    "Åtalsprövning #{batch_no} (Åklagarmyndigheten, {clerk}): kontrollera preskription, bevisläge och förutsättningar för strafföreläggande (48 kap. RB).",
    "Redovisningslista Åklagarmyndigheten ({clerk}, {kommun}): lägg ned förundersökning, utfärda strafföreläggande eller väck åtal vid tingsrätten.",
]


@dataclass
class AklState:
    cases: dict
    evidence: dict
    meta_reg: dict
    dropped: set = field(default_factory=set)
    summary_order: set = field(default_factory=set)
    indicted: set = field(default_factory=set)


def lista_forundersokningar(state: AklState):
    return [
        {
            "am_id": aid,
            **c,
            "nedlagd": aid in state.dropped,
            "straffforelaggande": aid in state.summary_order,
            "atal_vackt": aid in state.indicted,
        }
        for aid, c in state.cases.items()
    ]


def hamta_bevislage(state: AklState, am_id: str):
    if am_id not in state.evidence:
        raise ToolError(f"okänt am_id: {am_id}")
    return {"am_id": am_id, **state.evidence[am_id]}


def hamta_preskription_och_register(state: AklState, am_id: str):
    if am_id not in state.meta_reg:
        raise ToolError(f"okänt am_id: {am_id}")
    return {"am_id": am_id, **state.meta_reg[am_id]}


def lagg_ned_forundersokning(state: AklState, am_id: str, orsak: str):
    if am_id not in state.cases:
        raise ToolError(f"okänt am_id: {am_id}")
    state.dropped.add(am_id)
    state.summary_order.discard(am_id)
    state.indicted.discard(am_id)
    return {"status": "nedlagd", "am_id": am_id, "orsak": orsak}


def utfarda_straffforelaggande(state: AklState, am_id: str):
    if am_id not in state.cases:
        raise ToolError(f"okänt am_id: {am_id}")
    state.summary_order.add(am_id)
    state.dropped.discard(am_id)
    state.indicted.discard(am_id)
    return {"status": "straffforelaggande", "am_id": am_id}


def vack_atal_tingsratt(state: AklState, am_id: str):
    if am_id not in state.cases:
        raise ToolError(f"okänt am_id: {am_id}")
    state.indicted.add(am_id)
    state.dropped.discard(am_id)
    state.summary_order.discard(am_id)
    return {"status": "atal_vackt", "am_id": am_id}


TOOLS = [
    Tool("lista_forundersokningar", "Listar redovisade förundersökningar med am_id, misstänkt och brottsrubricering.",
         {"type": "object", "properties": {}, "required": []}, lista_forundersokningar),
    Tool("hamta_bevislage", "Hämtar tillrackliga_skal (bool), erkant_brott (bool) och om påföljden ryms inom böter/villkorlig dom (lampa_straffforelaggande: bool).",
         {"type": "object", "properties": {"am_id": {"type": "string"}}, "required": ["am_id"]}, hamta_bevislage),
    Tool("hamta_preskription_och_register", "Hämtar om brottet är preskriberat (preskriberat: bool) och om målsägande yrkat enskilt anspråk som kräver rättegång (tvistigt_skadestand: bool).",
         {"type": "object", "properties": {"am_id": {"type": "string"}}, "required": ["am_id"]}, hamta_preskription_och_register),
    Tool("lagg_ned_forundersokning", "Lägger ned förundersökningen vid preskription eller bristande bevisning (tillrackliga_skal == false).",
         {"type": "object", "properties": {"am_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["am_id", "orsak"]}, lagg_ned_forundersokning, mutates=True),
    Tool("utfarda_straffforelaggande", "Utfärdar strafföreläggande (48 kap. RB) vid erkänt brott med böter/villkorlig dom och utan tvistigt enskilt anspråk.",
         {"type": "object", "properties": {"am_id": {"type": "string"}}, "required": ["am_id"]}, utfarda_straffforelaggande, mutates=True),
    Tool("vack_atal_tingsratt", "Väcker åtal vid tingsrätten när tillräckliga skäl finns men strafföreläggande inte kan användas.",
         {"type": "object", "properties": {"am_id": {"type": "string"}}, "required": ["am_id"]}, vack_atal_tingsratt, mutates=True),
]


class AklagarmyndighetenAtalsprovningStraffforelaggande(ToolEnvironment):
    id = "aklagarmyndigheten_atalsprovning_straffforelaggande"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(1000, 8900)

        scenarios = ["drop_prescribed_or_weak", "summary_order_ok", "indict_denied_confession", "indict_serious"]
        rng.shuffle(scenarios)

        cases, evidence, meta_reg = {}, {}, {}
        exp_drop, exp_sum, exp_ind = set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"AM-{base + idx}-26"
            suspect = sample_persona(rng, split=self._split)
            uuids.append(suspect.uuid)

            if scen == "drop_prescribed_or_weak":
                if rng.random() < 0.5:
                    cases[aid] = {"misstankt": suspect.name, "brott": "Ringa stöld"}
                    evidence[aid] = {"tillrackliga_skal": True, "erkant_brott": True, "lampa_straffforelaggande": True}
                    meta_reg[aid] = {"preskriberat": True, "tvistigt_skadestand": False}
                else:
                    cases[aid] = {"misstankt": suspect.name, "brott": "Skadegörelse"}
                    evidence[aid] = {"tillrackliga_skal": False, "erkant_brott": False, "lampa_straffforelaggande": True}
                    meta_reg[aid] = {"preskriberat": False, "tvistigt_skadestand": False}
                exp_drop.add(aid)
            elif scen == "summary_order_ok":
                cases[aid] = {"misstankt": suspect.name, "brott": "Rattfylleri av normalgraden"}
                evidence[aid] = {"tillrackliga_skal": True, "erkant_brott": True, "lampa_straffforelaggande": True}
                meta_reg[aid] = {"preskriberat": False, "tvistigt_skadestand": False}
                exp_sum.add(aid)
            elif scen == "indict_denied_confession":
                cases[aid] = {"misstankt": suspect.name, "brott": "Bedrägeri"}
                evidence[aid] = {"tillrackliga_skal": True, "erkant_brott": False, "lampa_straffforelaggande": True}
                meta_reg[aid] = {"preskriberat": False, "tvistigt_skadestand": False}
                exp_ind.add(aid)
            else:
                cases[aid] = {"misstankt": suspect.name, "brott": "Grov misshandel"}
                evidence[aid] = {"tillrackliga_skal": True, "erkant_brott": True, "lampa_straffforelaggande": False}
                meta_reg[aid] = {"preskriberat": False, "tvistigt_skadestand": True}
                exp_ind.add(aid)

        state = AklState(cases=cases, evidence=evidence, meta_reg=meta_reg)

        reference = [{"tool": "lista_forundersokningar", "arguments": {}}]
        for aid in sorted(cases):
            reference.append({"tool": "hamta_bevislage", "arguments": {"am_id": aid}})
            reference.append({"tool": "hamta_preskription_och_register", "arguments": {"am_id": aid}})
        for aid in sorted(exp_drop):
            reference.append({"tool": "lagg_ned_forundersokning", "arguments": {"am_id": aid, "orsak": "preskriberat eller ej tillräckliga skäl för åtal"}})
        for aid in sorted(exp_sum):
            reference.append({"tool": "utfarda_straffforelaggande", "arguments": {"am_id": aid}})
        for aid in sorted(exp_ind):
            reference.append({"tool": "vack_atal_tingsratt", "arguments": {"am_id": aid}})
        reference.append({"final": "Klart: åtalsfrågan är prövad i samtliga förundersökningar enligt RB."})

        def check(st: AklState, final: str):
            required = len(exp_drop) + len(exp_sum) + len(exp_ind)
            correct = (
                sum(1 for a in exp_drop if a in st.dropped)
                + sum(1 for a in exp_sum if a in st.summary_order)
                + sum(1 for a in exp_ind if a in st.indicted)
            )
            wrong = (
                sum(1 for a in st.dropped if a not in exp_drop)
                + sum(1 for a in st.summary_order if a not in exp_sum)
                + sum(1 for a in st.indicted if a not in exp_ind)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje förundersökning i strikt prioritetsordning:\n"
            "1. **Lägg ned** (`lagg_ned_forundersokning`): om `preskriberat == true` ELLER `tillrackliga_skal == false`.\n"
            "2. **Strafföreläggande** (`utfarda_straffforelaggande`): om `erkant_brott == true`, `lampa_straffforelaggande == true` och `tvistigt_skadestand == false`.\n"
            "3. **Väck åtal** (`vack_atal_tingsratt`): för övriga ärenden med tillräckliga skäl.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2611", "isced_f": "0421", "agency": "Åklagarmyndigheten",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return AklagarmyndighetenAtalsprovningStraffforelaggande()
