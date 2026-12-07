"""Kriminalvården: permission, fotboja och riskbedömning enligt Fängelselagen (SSYK 2635, ISCED-F 0923).

Authentic Swedish Prison and Probation Service workflow (Kriminalvården):
- Lists inmate requests for `normalpermission` / `utslussning` (`lista_permissionsarenden`)
- Checks qualification time & sentence progress (`hamta_verkstallighet`)
- Checks disciplinary warnings & drug tests (`hamta_misskotsamhet`)
- Checks risk assessment & victim notification rules (`hamta_risk_malsagande`)
- Actions: `bevilja_permission`, `bevilja_med_villkor`, `avsla_permission`, `underratta_malsagande_forst`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Klientärenden Anstalten {kommun} ({lan}), klienthandläggare {clerk}, omgång #{batch_no}: pröva {n} ansökningar om permission enligt 10 kap. Fängelselagen (FäL).",
    "Permissionsprövning #{batch_no} (Kriminalvården, {clerk}): kontrollera kvalifikationstid, misskötsamhetslogg och målsägandeunderrättelse innan beslut.",
    "Handläggningslista Kriminalvården ({clerk}, {kommun}): pröva beviljande, skärpta villkor, målsägandeunderrättelse eller avslag för inkomna permissionsansökningar.",
]


@dataclass
class KvState:
    cases: dict
    sentence: dict
    conduct: dict
    risk: dict
    granted: set = field(default_factory=set)
    conditional: set = field(default_factory=set)
    notify_victim: set = field(default_factory=set)
    denied: set = field(default_factory=set)


def lista_permissionsarenden(state: KvState):
    return [
        {
            "arende_id": aid,
            **c,
            "beviljad": aid in state.granted,
            "beviljad_med_villkor": aid in state.conditional,
            "malsagande_underrattad": aid in state.notify_victim,
            "avslag": aid in state.denied,
        }
        for aid, c in state.cases.items()
    ]


def hamta_verkstallighet(state: KvState, klient_id: str):
    if klient_id not in state.sentence:
        raise ToolError(f"okänt klient_id: {klient_id}")
    return {"klient_id": klient_id, **state.sentence[klient_id]}


def hamta_misskotsamhet(state: KvState, klient_id: str):
    if klient_id not in state.conduct:
        raise ToolError(f"okänt klient_id: {klient_id}")
    return {"klient_id": klient_id, **state.conduct[klient_id]}


def hamta_risk_malsagande(state: KvState, klient_id: str):
    if klient_id not in state.risk:
        raise ToolError(f"okänt klient_id: {klient_id}")
    return {"klient_id": klient_id, **state.risk[klient_id]}


def bevilja_permission(state: KvState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.granted.add(arende_id)
    state.conditional.discard(arende_id)
    state.notify_victim.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljad", "arende_id": arende_id}


def bevilja_med_villkor(state: KvState, arende_id: str, villkor: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.conditional.add(arende_id)
    state.granted.discard(arende_id)
    state.notify_victim.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "beviljad_med_villkor", "arende_id": arende_id, "villkor": villkor}


def underratta_malsagande_forst(state: KvState, arende_id: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.notify_victim.add(arende_id)
    state.granted.discard(arende_id)
    state.conditional.discard(arende_id)
    state.denied.discard(arende_id)
    return {"status": "malsagande_underrattad", "arende_id": arende_id}


def avsla_permission(state: KvState, arende_id: str, orsak: str):
    if arende_id not in state.cases:
        raise ToolError(f"okänd arende_id: {arende_id}")
    state.denied.add(arende_id)
    state.granted.discard(arende_id)
    state.conditional.discard(arende_id)
    state.notify_victim.discard(arende_id)
    return {"status": "avslag", "arende_id": arende_id, "orsak": orsak}


TOOLS = [
    Tool("lista_permissionsarenden", "Listar inkomna permissionsansökningar med arende_id och klient_id.",
         {"type": "object", "properties": {}, "required": []}, lista_permissionsarenden),
    Tool("hamta_verkstallighet", "Hämtar avtjänad del av strafftid och om kvalifikationstid (minst 1/4) är uppfylld.",
         {"type": "object", "properties": {"klient_id": {"type": "string"}}, "required": ["klient_id"]}, hamta_verkstallighet),
    Tool("hamta_misskotsamhet", "Hämtar antal varningar och positiva urinprov senaste 90 dagarna.",
         {"type": "object", "properties": {"klient_id": {"type": "string"}}, "required": ["klient_id"]}, hamta_misskotsamhet),
    Tool("hamta_risk_malsagande", "Hämtar risknivå (låg/medel/hög) och om målsägande begärt underrättelse enligt 35 § FäF (ej ännu skickad).",
         {"type": "object", "properties": {"klient_id": {"type": "string"}}, "required": ["klient_id"]}, hamta_risk_malsagande),
    Tool("bevilja_permission", "Beviljar ordinarie permission utan särskilda villkor.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, bevilja_permission, mutates=True),
    Tool("bevilja_med_villkor", "Beviljar permission med särskilda villkor (t.ex. elektronisk övervakning/beledsagning) vid medelrisk.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "villkor": {"type": "string"}},
          "required": ["arende_id", "villkor"]}, bevilja_med_villkor, mutates=True),
    Tool("underratta_malsagande_forst", "Pausar beslutet och skickar lagstadgad underrättelse till målsägande före permission.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}}, "required": ["arende_id"]}, underratta_malsagande_forst, mutates=True),
    Tool("avsla_permission", "Avslår ansökan vid ej uppnådd kvalifikationstid, hög risk eller färsk misskötsamhet.",
         {"type": "object", "properties": {"arende_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["arende_id", "orsak"]}, avsla_permission, mutates=True),
]


class KriminalvardenVillkorligFrigivningPermission(ToolEnvironment):
    id = "kriminalvarden_villkorlig_frigivning_permission"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["deny_conduct_or_risk", "notify_victim", "conditional_med_risk", "clean_grant"]
        rng.shuffle(scenarios)

        cases, sentence, conduct, risk = {}, {}, {}, {}
        exp_grant, exp_cond, exp_victim, exp_deny = set(), set(), set(), set()
        uuids = [clerk.uuid]

        for idx, scen in enumerate(scenarios, 1):
            aid = f"KV-{base + idx}"
            kid = f"KL-{base + idx}"
            client = sample_persona(rng, split=self._split)
            uuids.append(client.uuid)
            cases[aid] = {"klient_id": kid, "klient": client.name, "typ": "normalpermission"}

            if scen == "deny_conduct_or_risk":
                reason = rng.choice(["high_risk", "recent_drug", "unqualified"])
                if reason == "high_risk":
                    sentence[kid] = {"kvalifikationstid_uppfylld": True, "avtjanad_andel": 0.45}
                    conduct[kid] = {"varningar_90d": 0, "positivt_drogtest_90d": False}
                    risk[kid] = {"riskniva": "hög", "malsagande_kraver_underrattelse": False, "underrattelse_skickad": False}
                elif reason == "recent_drug":
                    sentence[kid] = {"kvalifikationstid_uppfylld": True, "avtjanad_andel": 0.52}
                    conduct[kid] = {"varningar_90d": 1, "positivt_drogtest_90d": True}
                    risk[kid] = {"riskniva": "låg", "malsagande_kraver_underrattelse": False, "underrattelse_skickad": False}
                else:
                    sentence[kid] = {"kvalifikationstid_uppfylld": False, "avtjanad_andel": 0.18}
                    conduct[kid] = {"varningar_90d": 0, "positivt_drogtest_90d": False}
                    risk[kid] = {"riskniva": "låg", "malsagande_kraver_underrattelse": False, "underrattelse_skickad": False}
                exp_deny.add(aid)
            elif scen == "notify_victim":
                sentence[kid] = {"kvalifikationstid_uppfylld": True, "avtjanad_andel": round(rng.uniform(0.35, 0.70), 2)}
                conduct[kid] = {"varningar_90d": 0, "positivt_drogtest_90d": False}
                risk[kid] = {"riskniva": "låg", "malsagande_kraver_underrattelse": True, "underrattelse_skickad": False}
                exp_victim.add(aid)
            elif scen == "conditional_med_risk":
                sentence[kid] = {"kvalifikationstid_uppfylld": True, "avtjanad_andel": round(rng.uniform(0.35, 0.65), 2)}
                conduct[kid] = {"varningar_90d": 0, "positivt_drogtest_90d": False}
                risk[kid] = {"riskniva": "medel", "malsagande_kraver_underrattelse": True, "underrattelse_skickad": True}
                exp_cond.add(aid)
            else:
                sentence[kid] = {"kvalifikationstid_uppfylld": True, "avtjanad_andel": round(rng.uniform(0.40, 0.75), 2)}
                conduct[kid] = {"varningar_90d": 0, "positivt_drogtest_90d": False}
                risk[kid] = {"riskniva": "låg", "malsagande_kraver_underrattelse": False, "underrattelse_skickad": False}
                exp_grant.add(aid)

        state = KvState(cases=cases, sentence=sentence, conduct=conduct, risk=risk)

        reference = [{"tool": "lista_permissionsarenden", "arguments": {}}]
        for aid in sorted(cases):
            kid = cases[aid]["klient_id"]
            reference.append({"tool": "hamta_verkstallighet", "arguments": {"klient_id": kid}})
            reference.append({"tool": "hamta_misskotsamhet", "arguments": {"klient_id": kid}})
            reference.append({"tool": "hamta_risk_malsagande", "arguments": {"klient_id": kid}})
        for aid in sorted(exp_deny):
            reference.append({"tool": "avsla_permission", "arguments": {"arende_id": aid, "orsak": "ej uppfyllda krav enligt FäL"}})
        for aid in sorted(exp_victim):
            reference.append({"tool": "underratta_malsagande_forst", "arguments": {"arende_id": aid}})
        for aid in sorted(exp_cond):
            reference.append({"tool": "bevilja_med_villkor", "arguments": {"arende_id": aid, "villkor": "elektronisk övervakning och anmälningsplikt"}})
        for aid in sorted(exp_grant):
            reference.append({"tool": "bevilja_permission", "arguments": {"arende_id": aid}})
        reference.append({"final": "Klart: samtliga permissionsärenden har prövats enligt FäL."})

        def check(st: KvState, final: str):
            required = len(exp_deny) + len(exp_victim) + len(exp_cond) + len(exp_grant)
            correct = (
                sum(1 for a in exp_deny if a in st.denied)
                + sum(1 for a in exp_victim if a in st.notify_victim)
                + sum(1 for a in exp_cond if a in st.conditional)
                + sum(1 for a in exp_grant if a in st.granted)
            )
            wrong = (
                sum(1 for a in st.denied if a not in exp_deny)
                + sum(1 for a in st.notify_victim if a not in exp_victim)
                + sum(1 for a in st.conditional if a not in exp_cond)
                + sum(1 for a in st.granted if a not in exp_grant)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(cases), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Pröva varje ansökan i strikt prioritetsordning:\n"
            "1. **Avslag** (`avsla_permission`): om `kvalifikationstid_uppfylld == false`, `positivt_drogtest_90d == true`, `varningar_90d >= 2` eller `riskniva == \"hög\"`.\n"
            "2. **Målsägandeunderrättelse** (`underratta_malsagande_forst`): om `malsagande_kraver_underrattelse == true` och `underrattelse_skickad == false`.\n"
            "3. **Bevilja med villkor** (`bevilja_med_villkor`): om `riskniva == \"medel\"`.\n"
            "4. **Bevilja utan villkor** (`bevilja_permission`): om `riskniva == \"låg\"` och alla krav ovan är uppfyllda.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=26,
            meta={"ssyk_code": "2635", "isced_f": "0923", "agency": "Kriminalvården",
                  "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return KriminalvardenVillkorligFrigivningPermission()
