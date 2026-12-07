"""Vårdavdelning: schemaläggning enligt Arbetstidslagen (11 h dygnsvila) och kompetensoptimering (SSYK 3341, ISCED-F 0913).

Archetype 6 (Constraint-Optimization & Scheduling — Continuous GRPO Reward):
Assigns 4 hospital shifts (`dag`/`kvall`/`natt` + `kraver_iva`) to nurses while satisfying
hard statutory **Arbetstidslagen (ATL)** constraints:
- 11-hour daily rest (`dygnsvila`): nurse who worked `kvall` yesterday CANNOT work `dag` today!
- Required specialist certification (`iva_kompetens`) for ICU shifts
- Max 1 shift per nurse today
AND optimizing nurse shift preferences (`onskar_pass`) -> smooth continuous reward!
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Bemanningsschema #{batch_no} ({kommun}, {lan}), schemaläggare {clerk}: bemanna {n} sjukhuspass med 11 h dygnsvila (Arbetstidslagen), IVA-kompetens och önskemål.",
    "Avdelningsschema #{batch_no} ({clerk}): fördela dagens vårdpass utan brott mot 11-timmarsregeln (kvällspass igår -> ej dagpass idag!) och optimera personalens passönskemål.",
    "Vårdbemanning #{batch_no} ({clerk}, {kommun}): tillsätt samtliga pass med behörig och utvilad sjuksköterska.",
]


@dataclass
class SchemaState:
    shifts: dict
    nurses: dict
    assigned: dict = field(default_factory=dict)  # pass_id -> ssk_id


def lista_pass(state: SchemaState):
    return [{"pass_id": pid, **s, "tilldelad_ssk": state.assigned.get(pid)} for pid, s in state.shifts.items()]


def lista_sjukskoterskor(state: SchemaState):
    return [{"ssk_id": nid, **n} for nid, n in state.nurses.items()]


def tilldela_pass(state: SchemaState, pass_id: str, ssk_id: str):
    if pass_id not in state.shifts:
        raise ToolError(f"okänt pass_id: {pass_id}")
    if ssk_id not in state.nurses:
        raise ToolError(f"okänt ssk_id: {ssk_id}")
    state.assigned[pass_id] = ssk_id
    return {"status": "tilldelad", "pass_id": pass_id, "ssk_id": ssk_id}


TOOLS = [
    Tool("lista_pass", "Listar dagens vårdpass med pass_id, typ ('dag', 'kvall', 'natt') och kraver_iva (bool).",
         {"type": "object", "properties": {}, "required": []}, lista_pass),
    Tool("lista_sjukskoterskor", "Listar tillgängliga sjuksköterskor med ssk_id, gardagens_pass ('dag', 'kvall', 'ledig'), iva_kompetens (bool) och onskar_pass.",
         {"type": "object", "properties": {}, "required": []}, lista_sjukskoterskor),
    Tool("tilldela_pass", "Tilldelar ett vårdpass till en specifik sjuksköterska (max 1 pass per sjuksköterska).",
         {"type": "object", "properties": {"pass_id": {"type": "string"}, "ssk_id": {"type": "string"}},
          "required": ["pass_id", "ssk_id"]}, tilldela_pass, mutates=True),
]


class SjukhusSchemaArbetstidslagenOptimering(ToolEnvironment):
    id = "sjukhus_schema_arbetstidslagen_optimering"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(100, 850)

        p1, p2, p3, p4 = f"PASS-{base+1}", f"PASS-{base+2}", f"PASS-{base+3}", f"PASS-{base+4}"
        shifts = {
            p1: {"typ": "dag", "kraver_iva": True},
            p2: {"typ": "dag", "kraver_iva": False},
            p3: {"typ": "kvall", "kraver_iva": True},
            p4: {"typ": "natt", "kraver_iva": False},
        }
        names = [sample_persona(rng, split=self._split) for _ in range(4)]
        uuids = [clerk.uuid] + [p.uuid for p in names]
        ids = [f"SSK-{base+i}" for i in range(1, 5)]
        rng.shuffle(ids)
        n1, n2, n3, n4 = ids

        # Unique optimal valid assignment:
        # n1: ledig yesterday, IVA, prefers dag -> p1
        # n2: ledig yesterday, no IVA, prefers dag -> p2
        # n3: worked kvall yesterday (CANNOT work dag!), IVA, prefers kvall -> p3
        # n4: worked kvall yesterday (CANNOT work dag!), no IVA, prefers natt -> p4
        nurses = {
            n1: {"namn": names[0].name, "gardagens_pass": "ledig", "iva_kompetens": True, "onskar_pass": "dag"},
            n2: {"namn": names[1].name, "gardagens_pass": "dag", "iva_kompetens": False, "onskar_pass": "dag"},
            n3: {"namn": names[2].name, "gardagens_pass": "kvall", "iva_kompetens": True, "onskar_pass": "kvall"},
            n4: {"namn": names[3].name, "gardagens_pass": "kvall", "iva_kompetens": False, "onskar_pass": "natt"},
        }
        optimal = {p1: n1, p2: n2, p3: n3, p4: n4}
        state = SchemaState(shifts=shifts, nurses=nurses)

        reference = [
            {"tool": "lista_pass", "arguments": {}},
            {"tool": "lista_sjukskoterskor", "arguments": {}},
        ]
        for pid, nid in sorted(optimal.items()):
            reference.append({"tool": "tilldela_pass", "arguments": {"pass_id": pid, "ssk_id": nid}})
        reference.append({"final": "Klart: vårdschemat är bemannat med 11 h dygnsvila, IVA-kompetens och uppfyllda önskemål."})

        def check(st: SchemaState, final: str):
            if not st.assigned:
                return {"reward": 0.0, "score": 0.0, "valid": 0, "prefs": 0}
            used = set()
            hard_ok = 0
            pref_ok = 0
            for pid, sh in shifts.items():
                nid = st.assigned.get(pid)
                if not nid or nid not in nurses:
                    continue
                nr = nurses[nid]
                # Hard constraints: no duplicate nurse, 11h rest (kvall -> not dag), IVA skill
                dup = nid in used
                used.add(nid)
                rest_violation = (nr["gardagens_pass"] == "kvall" and sh["typ"] == "dag")
                skill_violation = (sh["kraver_iva"] and not nr["iva_kompetens"])
                if not dup and not rest_violation and not skill_violation:
                    hard_ok += 1
                    if nr["onskar_pass"] == sh["typ"]:
                        pref_ok += 1
            # Smooth continuous reward: 0.75 for hard constraints + 0.25 for preference match
            score = round(0.75 * (hard_ok / 4) + 0.25 * (pref_ok / 4), 4)
            return {"reward": score, "score": score, "hard_ok": hard_ok, "pref_ok": pref_ok}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(shifts), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Tilldela varje pass en unik sjuksköterska (`tilldela_pass`) med följande krav:\n"
            "1. **11 h dygnsvila (ATL)**: den som jobbade `kvall` igår får INTE tilldelas `dag` idag.\n"
            "2. **Kompetens**: pass med `kraver_iva == true` måste tilldelas sjuksköterska med `iva_kompetens == true`.\n"
            "3. **Önskemål (optimering)**: matcha varje sjuksköterskas `onskar_pass` för full poäng.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "3341", "isced_f": "0913", "agency": "Vårdavdelning",
                  "archetype": "constraint_optimization", "persona_uuids": uuids, "level": "hard"},
        )


def create():
    return SjukhusSchemaArbetstidslagenOptimering()
