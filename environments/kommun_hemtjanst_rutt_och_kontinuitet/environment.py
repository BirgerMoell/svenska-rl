"""Kommunal hemtjänst: besöksplanering, läkemedelsdelegation och personalkontinuitet (SSYK 3341, ISCED-F 0921).

Archetype 6 (Constraint-Optimization & Scheduling — Continuous GRPO Reward):
Assigns municipal home-care visits (`brukare`) to caregivers (`personal`) under hard constraints:
- Medication delegation (`lakemedelsdelegation`) required for insulin/medicine visits
- Max capacity (`max_besok`) per caregiver
- Zone match (`zon`) to avoid travel-time violations
AND maximizes `kontaktman` continuity -> smooth continuous reward in [0, 1]!
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Hemtjänstplanering #{batch_no} ({kommun}, {lan}), planerare {clerk}: fördela {n} morgonbesök med läkemedelsdelegation, zonkrav och högsta möjliga kontaktmannakontinuitet.",
    "Morgonrutt Hemtjänst #{batch_no} ({clerk}): matcha brukare mot undersköterskor utan att bryta delegations- eller kapacitetskrav.",
    "Besöksschema Hemtjänsten ({clerk}, {kommun}): optimera personalkontinuitet under hårda krav på läkemedelsdelegation och maxbesök.",
]


@dataclass
class HemtjanstState:
    visits: dict
    staff: dict
    assigned: dict = field(default_factory=dict)  # besok_id -> pers_id


def lista_besok(state: HemtjanstState):
    return [{"besok_id": bid, **v, "tilldelad": state.assigned.get(bid)} for bid, v in state.visits.items()]


def lista_personal(state: HemtjanstState):
    return [{"pers_id": pid, **p} for pid, p in state.staff.items()]


def boka_besok(state: HemtjanstState, besok_id: str, pers_id: str):
    if besok_id not in state.visits:
        raise ToolError(f"okänt besok_id: {besok_id}")
    if pers_id not in state.staff:
        raise ToolError(f"okänt pers_id: {pers_id}")
    state.assigned[besok_id] = pers_id
    return {"status": "bokad", "besok_id": besok_id, "pers_id": pers_id}


TOOLS = [
    Tool("lista_besok", "Listar morgonens hemtjänstbesök med besok_id, zon, kraver_delegation (bool) och ordinarie kontaktman (kontaktman_id).",
         {"type": "object", "properties": {}, "required": []}, lista_besok),
    Tool("lista_personal", "Listar tjänstgörande personal med pers_id, zon, har_delegation (bool) och max_besok (int).",
         {"type": "object", "properties": {}, "required": []}, lista_personal),
    Tool("boka_besok", "Tilldelar ett hembesök till en medarbetare.",
         {"type": "object", "properties": {"besok_id": {"type": "string"}, "pers_id": {"type": "string"}},
          "required": ["besok_id", "pers_id"]}, boka_besok, mutates=True),
]


class KommunHemtjanstRuttOchKontinuitet(ToolEnvironment):
    id = "kommun_hemtjanst_rutt_och_kontinuitet"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(100, 850)

        s1, s2, s3 = f"PER-{base+1}", f"PER-{base+2}", f"PER-{base+3}"
        names = [sample_persona(rng, split=self._split) for _ in range(3)]
        uuids = [clerk.uuid] + [p.uuid for p in names]

        staff = {
            s1: {"namn": names[0].name, "zon": "Centrum", "har_delegation": True, "max_besok": 2},
            s2: {"namn": names[1].name, "zon": "Centrum", "har_delegation": False, "max_besok": 2},
            s3: {"namn": names[2].name, "zon": "Norr", "har_delegation": True, "max_besok": 2},
        }
        v1, v2, v3, v4 = f"BES-{base+1}", f"BES-{base+2}", f"BES-{base+3}", f"BES-{base+4}"
        visits = {
            v1: {"zon": "Centrum", "kraver_delegation": True, "kontaktman_id": s1},
            v2: {"zon": "Centrum", "kraver_delegation": False, "kontaktman_id": s2},
            v3: {"zon": "Norr", "kraver_delegation": True, "kontaktman_id": s3},
            v4: {"zon": "Norr", "kraver_delegation": False, "kontaktman_id": s3},
        }
        optimal = {v1: s1, v2: s2, v3: s3, v4: s3}
        state = HemtjanstState(visits=visits, staff=staff)

        reference = [
            {"tool": "lista_besok", "arguments": {}},
            {"tool": "lista_personal", "arguments": {}},
        ]
        for bid, pid in sorted(optimal.items()):
            reference.append({"tool": "boka_besok", "arguments": {"besok_id": bid, "pers_id": pid}})
        reference.append({"final": "Klart: hemtjänstbesöken har fördelats med full delegation, zonmatchning och kontinuitet."})

        def check(st: HemtjanstState, final: str):
            if not st.assigned:
                return {"reward": 0.0, "score": 0.0, "hard_ok": 0, "cont_ok": 0}
            counts = {}
            hard_ok = 0
            cont_ok = 0
            for bid, v in visits.items():
                pid = st.assigned.get(bid)
                if not pid or pid not in staff:
                    continue
                p = staff[pid]
                counts[pid] = counts.get(pid, 0) + 1
                cap_ok = counts[pid] <= p["max_besok"]
                del_ok = (not v["kraver_delegation"]) or p["har_delegation"]
                zon_ok = (p["zon"] == v["zon"])
                if cap_ok and del_ok and zon_ok:
                    hard_ok += 1
                    if pid == v["kontaktman_id"]:
                        cont_ok += 1
            score = round(0.75 * (hard_ok / 4) + 0.25 * (cont_ok / 4), 4)
            return {"reward": score, "score": score, "hard_ok": hard_ok, "cont_ok": cont_ok}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(visits), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Boka samtliga 4 besök med `boka_besok` enligt:\n"
            "1. **Hårda krav**: rätt `zon`, `har_delegation == true` om `kraver_delegation == true`, och högst `max_besok` per personal.\n"
            "2. **Optimering**: matcha brukarens `kontaktman_id` för maximal personalkontinuitet.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "3341", "isced_f": "0921", "agency": "Kommunal hemtjänst",
                  "archetype": "constraint_optimization", "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return KommunHemtjanstRuttOchKontinuitet()
