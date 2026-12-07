"""Kustbevakningen: oljeutsläpp (vattenföroreningsavgift LÅF) och sjöfylleri (Sjölagen) (SSYK 3355, ISCED-F 1032).

Authentic Swedish Coast Guard (Kustbevakningen) maritime enforcement workflow:
- Lists maritime enforcement incidents (`lista_kbv_handelser`)
- Fetches satellite/AIS oil-spill evidence (`hamta_miljospaning`: verified_spill_liters, vessel_gt)
- Fetches sobriety & navigation check (`hamta_sjotrafikkontroll`: promille >= 0.2, length >= 10m or speed >= 15 kn)
- Actions: `besluta_vattenfororeningsavgift`, `grip_sjofylleri_aklagare`, `avsluta_utan_atgard`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Ledningscentralen Kustbevakningen ({kommun}, {lan}), förundersökningsledare {clerk}, logg #{batch_no}: handlägg {n} sjöövervakningshändelser enligt LÅF och sjölagen.",
    "KBV-tillsynsbunt #{batch_no} (Kustbevakningen, {clerk}): pröva oljeutsläpp (vattenföroreningsavgift) och sjöfyllerikontroller (>= 0,2 promille).",
    "Händelselista Kustbevakningen ({clerk}, {kommun}): besluta om vattenföroreningsavgift, överlämna sjöfylleri till åklagare eller avsluta utan åtgärd.",
]


@dataclass
class KbvState:
    events: dict
    env_data: dict
    sobriety: dict
    oil_fee: dict = field(default_factory=dict)    # ev_id -> kr
    dui_arrest: set = field(default_factory=set)
    closed_ok: set = field(default_factory=set)


def lista_kbv_handelser(state: KbvState):
    return [
        {
            "ev_id": eid,
            **e,
            "vattenfororeningsavgift_kr": state.oil_fee.get(eid),
            "sjofylleri_overlamnad": eid in state.dui_arrest,
            "avslutad_ok": eid in state.closed_ok,
        }
        for eid, e in state.events.items()
    ]


def hamta_miljospaning(state: KbvState, ev_id: str):
    if ev_id not in state.env_data:
        raise ToolError(f"okänt ev_id: {ev_id}")
    return {"ev_id": ev_id, **state.env_data[ev_id]}


def hamta_sjotrafikkontroll(state: KbvState, ev_id: str):
    if ev_id not in state.sobriety:
        raise ToolError(f"okänt ev_id: {ev_id}")
    return {"ev_id": ev_id, **state.sobriety[ev_id]}


def besluta_vattenfororeningsavgift(state: KbvState, ev_id: str, avgift_kr: int):
    if ev_id not in state.events:
        raise ToolError(f"okänt ev_id: {ev_id}")
    if avgift_kr <= 0:
        raise ToolError("avgift_kr måste vara positivt")
    state.oil_fee[ev_id] = int(avgift_kr)
    state.dui_arrest.discard(ev_id)
    state.closed_ok.discard(ev_id)
    return {"status": "vattenfororeningsavgift", "ev_id": ev_id, "avgift_kr": int(avgift_kr)}


def grip_sjofylleri_aklagare(state: KbvState, ev_id: str, orsak: str):
    if ev_id not in state.events:
        raise ToolError(f"okänt ev_id: {ev_id}")
    state.dui_arrest.add(ev_id)
    state.oil_fee.pop(ev_id, None)
    state.closed_ok.discard(ev_id)
    return {"status": "sjofylleri_overlamnad", "ev_id": ev_id, "orsak": orsak}


def avsluta_utan_atgard(state: KbvState, ev_id: str):
    if ev_id not in state.events:
        raise ToolError(f"okänt ev_id: {ev_id}")
    state.closed_ok.add(ev_id)
    state.oil_fee.pop(ev_id, None)
    state.dui_arrest.discard(ev_id)
    return {"status": "avslutad_ok", "ev_id": ev_id}


TOOLS = [
    Tool("lista_kbv_handelser", "Listar händelser med ev_id, fartyg och ärendetyp ('oljeutslapp' eller 'sjotrafik').",
         {"type": "object", "properties": {}, "required": []}, lista_kbv_handelser),
    Tool("hamta_miljospaning", "Hämtar verifierat oljeutsläpp (verifierat_oljeutslapp: bool) och utsläppsvolym i liter (volym_liter).",
         {"type": "object", "properties": {"ev_id": {"type": "string"}}, "required": ["ev_id"]}, hamta_miljospaning),
    Tool("hamta_sjotrafikkontroll", "Hämtar alkoholpromille (promille: float), båtlängd (langd_m) och maxfart (knop).",
         {"type": "object", "properties": {"ev_id": {"type": "string"}}, "required": ["ev_id"]}, hamta_sjotrafikkontroll),
    Tool("besluta_vattenfororeningsavgift", "Beslutar vattenföroreningsavgift (kr) vid verifierat oljeutsläpp (`100000` för <= 100 L, `300000` för 101–1000 L, `600000` för > 1000 L).",
         {"type": "object", "properties": {"ev_id": {"type": "string"}, "avgift_kr": {"type": "integer"}},
          "required": ["ev_id", "avgift_kr"]}, besluta_vattenfororeningsavgift, mutates=True),
    Tool("grip_sjofylleri_aklagare", "Rapporterar sjöfylleri till åklagare när promille >= 0.20 på fartyg med längd >= 10 m eller fart >= 15 knop.",
         {"type": "object", "properties": {"ev_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["ev_id", "orsak"]}, grip_sjofylleri_aklagare, mutates=True),
    Tool("avsluta_utan_atgard", "Avslutar händelsen utan åtgärd när inget utsläpp eller straffbart sjöfylleri föreligger.",
         {"type": "object", "properties": {"ev_id": {"type": "string"}}, "required": ["ev_id"]}, avsluta_utan_atgard, mutates=True),
]


class KustbevakningenOljeutslappSjofylleriKontroll(ToolEnvironment):
    id = "kustbevakningen_oljeutslapp_sjofylleri_kontroll"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["oil_spill_fee", "dui_over_02", "clean_false_alarm", "small_slow_boat_ok"]
        rng.shuffle(scenarios)

        events, env_data, sobriety = {}, {}, {}
        exp_oil, exp_dui, exp_ok = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            eid = f"KBV-{base + idx}"
            if scen == "oil_spill_fee":
                vol = rng.choice([60, 450, 1800])
                fee = 100000 if vol <= 100 else (300000 if vol <= 1000 else 600000)
                events[eid] = {"fartyg": f"M/T Baltic {idx}", "typ": "oljeutslapp"}
                env_data[eid] = {"verifierat_oljeutslapp": True, "volym_liter": vol}
                sobriety[eid] = {"promille": 0.0, "langd_m": 120, "knop": 14}
                exp_oil[eid] = fee
            elif scen == "dui_over_02":
                events[eid] = {"fartyg": f"Motorbåt {idx}", "typ": "sjotrafik"}
                env_data[eid] = {"verifierat_oljeutslapp": False, "volym_liter": 0}
                sobriety[eid] = {"promille": round(rng.uniform(0.35, 1.35), 2), "langd_m": 8, "knop": 24}
                exp_dui.add(eid)
            elif scen == "clean_false_alarm":
                events[eid] = {"fartyg": f"M/S Cargo {idx}", "typ": "oljeutslapp"}
                env_data[eid] = {"verifierat_oljeutslapp": False, "volym_liter": 0}
                sobriety[eid] = {"promille": 0.0, "langd_m": 95, "knop": 13}
                exp_ok.add(eid)
            else:
                # 0.25 promille on small slow rowing/sailing dinghy (<10m and <15 kn) -> not automatic 0.2 rule!
                events[eid] = {"fartyg": f"Liten snipa {idx}", "typ": "sjotrafik"}
                env_data[eid] = {"verifierat_oljeutslapp": False, "volym_liter": 0}
                sobriety[eid] = {"promille": 0.25, "langd_m": 6, "knop": 7}
                exp_ok.add(eid)

        state = KbvState(events=events, env_data=env_data, sobriety=sobriety)

        reference = [{"tool": "lista_kbv_handelser", "arguments": {}}]
        for eid in sorted(events):
            reference.append({"tool": "hamta_miljospaning", "arguments": {"ev_id": eid}})
            reference.append({"tool": "hamta_sjotrafikkontroll", "arguments": {"ev_id": eid}})
        for eid, fee in sorted(exp_oil.items()):
            reference.append({"tool": "besluta_vattenfororeningsavgift", "arguments": {"ev_id": eid, "avgift_kr": fee}})
        for eid in sorted(exp_dui):
            reference.append({"tool": "grip_sjofylleri_aklagare", "arguments": {"ev_id": eid, "orsak": "sjöfylleri >= 0,2 promille (20 kap. 4 § sjölagen)"}})
        for eid in sorted(exp_ok):
            reference.append({"tool": "avsluta_utan_atgard", "arguments": {"ev_id": eid}})
        reference.append({"final": "Klart: samtliga händelser vid Kustbevakningen är handlagda."})

        def check(st: KbvState, final: str):
            required = len(exp_oil) + len(exp_dui) + len(exp_ok)
            correct = (
                sum(1 for e, f in exp_oil.items() if st.oil_fee.get(e) == f)
                + sum(1 for e in exp_dui if e in st.dui_arrest)
                + sum(1 for e in exp_ok if e in st.closed_ok)
            )
            wrong = (
                sum(1 for e, f in st.oil_fee.items() if exp_oil.get(e) != f)
                + sum(1 for e in st.dui_arrest if e not in exp_dui)
                + sum(1 for e in st.closed_ok if e not in exp_ok)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(events), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje händelse i prioritetsordning:\n"
            "1. **Vattenföroreningsavgift** (`besluta_vattenfororeningsavgift`): om `verifierat_oljeutslapp == true` — `<= 100 L` -> `100000 kr`, `101–1000 L` -> `300000 kr`, `> 1000 L` -> `600000 kr`.\n"
            "2. **Sjöfylleri** (`grip_sjofylleri_aklagare`): om `promille >= 0.20` OCH (`langd_m >= 10` ELLER `knop >= 15`).\n"
            "3. **Avsluta utan åtgärd** (`avsluta_utan_atgard`): för övriga händelser.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "3355", "isced_f": "1032", "agency": "Kustbevakningen",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return KustbevakningenOljeutslappSjofylleriKontroll()
