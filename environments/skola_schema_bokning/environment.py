"""Konfliktfri salbokning för svensk skola (SSYK 2341/4110, ISCED-F 0111).

Grounded in `svenska-rl` education scheduling workflows and `naiss-se/swedish-personas-v3`.
Multi-turn ToolEnvironment: the school administrator assigns classrooms (`boka_sal`) to
lessons respecting room type (`klassrum`, `labbsal`, `musiksal`), student capacity, and
no double-booking in the same time slot, while flagging unbookable lessons (`flagga_konflikt`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class ScheduleState:
    lessons: dict      # lesson_id -> {"amne", "larare", "tid", "elever", "krav_typ"}
    rooms: dict        # room_id -> {"typ", "platser", "upptagna_tider": list}
    bookings: dict = field(default_factory=dict)     # lesson_id -> room_id
    conflicts: set = field(default_factory=set)      # {lesson_id}


def lista_lektioner(state: ScheduleState):
    return [
        {"lektion_id": lid, **l, "bokad_sal": state.bookings.get(lid), "flaggad_konflikt": lid in state.conflicts}
        for lid, l in state.lessons.items()
    ]


def lista_salar(state: ScheduleState):
    return [{"sal_id": rid, **r} for rid, r in state.rooms.items()]


def boka_sal(state: ScheduleState, lektion_id: str, sal_id: str):
    if lektion_id not in state.lessons:
        raise ToolError(f"lektion {lektion_id} finns inte")
    if sal_id not in state.rooms:
        raise ToolError(f"sal {sal_id} finns inte")
    if lektion_id in state.bookings:
        raise ToolError(f"lektion {lektion_id} har redan en bokad sal")
    lesson = state.lessons[lektion_id]
    room = state.rooms[sal_id]
    if lesson["tid"] in room["upptagna_tider"]:
        raise ToolError(f"sal {sal_id} är redan upptagen {lesson['tid']}")
    room["upptagna_tider"].append(lesson["tid"])
    state.bookings[lektion_id] = sal_id
    return {"status": "bokad", "lektion_id": lektion_id, "sal_id": sal_id}


def flagga_konflikt(state: ScheduleState, lektion_id: str):
    if lektion_id not in state.lessons:
        raise ToolError(f"lektion {lektion_id} finns inte")
    state.conflicts.add(lektion_id)
    return {"status": "konflikt_flaggad", "lektion_id": lektion_id}


TOOLS = [
    Tool("lista_lektioner", "Listar lektioner som behöver sal med tid, elevantal och krav på salstyp.",
         {"type": "object", "properties": {}, "required": []}, lista_lektioner),
    Tool("lista_salar", "Listar skolans salar med salstyp, max antal platser och redan upptagna tider.",
         {"type": "object", "properties": {}, "required": []}, lista_salar),
    Tool("boka_sal", "Bokar en ledig sal för en lektion.",
         {"type": "object", "properties": {"lektion_id": {"type": "string"}, "sal_id": {"type": "string"}},
          "required": ["lektion_id", "sal_id"]}, boka_sal, mutates=True),
    Tool("flagga_konflikt", "Flaggar en lektion som inte kan tilldelas någon godkänd ledig sal.",
         {"type": "object", "properties": {"lektion_id": {"type": "string"}}, "required": ["lektion_id"]},
         flagga_konflikt, mutates=True),
]


class SkolaSchemaBokning(ToolEnvironment):
    id = "skola_schema_bokning"

    def generate(self, rng):
        admin = sample_persona(rng, split=self._split, employed_only=True)
        t1 = sample_persona(rng, split=self._split, employed_only=True, exclude_uuids={admin.uuid})
        t2 = sample_persona(rng, split=self._split, employed_only=True, exclude_uuids={admin.uuid, t1.uuid})

        slots = ["Mån 09:00", "Mån 10:30", "Tis 08:30", "Tis 13:00", "Ons 09:30", "Tor 11:00"]
        rng.shuffle(slots)

        wing = rng.choice(["A", "B", "C", "D"])
        r_small = f"{wing}-{rng.randint(101, 149)}"
        r_large = f"{wing}-{rng.randint(201, 249)}"
        r_lab = f"LAB-{rng.randint(1, 9)}"
        r_mus = f"MUS-{rng.randint(1, 9)}"
        rooms = {
            r_small: {"typ": "klassrum", "platser": 22, "upptagna_tider": [slots[0]]},
            r_large: {"typ": "klassrum", "platser": 32, "upptagna_tider": []},
            r_lab: {"typ": "labbsal", "platser": 20, "upptagna_tider": [slots[2]]},
            r_mus: {"typ": "musiksal", "platser": 26, "upptagna_tider": []},
        }

        raw_lessons = [
            ({"amne": "Matematik", "larare": t1.name, "tid": slots[0], "elever": rng.randint(20, 28), "krav_typ": "klassrum"}, r_large, False),
            ({"amne": "Kemi (labb)", "larare": t2.name, "tid": slots[1], "elever": rng.randint(15, 19), "krav_typ": "labbsal"}, r_lab, False),
            ({"amne": "Musik", "larare": t1.name, "tid": slots[1], "elever": rng.randint(18, 25), "krav_typ": "musiksal"}, r_mus, False),
            ({"amne": "Biologi (labb)", "larare": t2.name, "tid": slots[2], "elever": rng.randint(14, 18), "krav_typ": "labbsal"}, None, True),
        ]
        if rng.random() < 0.5:
            raw_lessons.append(
                ({"amne": "Svenska", "larare": t2.name, "tid": slots[3], "elever": rng.randint(24, 30), "krav_typ": "klassrum"}, r_large, False)
            )
        rng.shuffle(raw_lessons)

        lessons, expected_bookings, expected_conflicts = {}, {}, set()
        for idx, (linfo, rid, is_conf) in enumerate(raw_lessons, 1):
            lid = f"LEK-{idx:02d}"
            lessons[lid] = linfo
            if is_conf:
                expected_conflicts.add(lid)
            else:
                expected_bookings[lid] = rid

        state = ScheduleState(lessons=lessons, rooms=rooms)
        reference = [{"tool": "lista_lektioner", "arguments": {}}, {"tool": "lista_salar", "arguments": {}}]
        for lid, rid in sorted(expected_bookings.items()):
            reference.append({"tool": "boka_sal", "arguments": {"lektion_id": lid, "sal_id": rid}})
        for lid in sorted(expected_conflicts):
            reference.append({"tool": "flagga_konflikt", "arguments": {"lektion_id": lid}})
        reference.append({"final": "Klart: lektioner är tilldelade godkända salar och konflikter flaggade."})

        def check(st: ScheduleState, final: str):
            required = len(expected_bookings) + len(expected_conflicts)
            correct = 0
            wrong = 0
            for lid, rid in st.bookings.items():
                if lid in expected_conflicts:
                    wrong += 1
                    continue
                lesson = lessons[lid]
                room = rooms[rid]
                ok = room["typ"] == lesson["krav_typ"] and room["platser"] >= lesson["elever"]
                if ok:
                    correct += 1
                else:
                    wrong += 1
            correct += sum(1 for lid in expected_conflicts if lid in st.conflicts)
            wrong += sum(1 for lid in st.conflicts if lid not in expected_conflicts)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som skoladministratör ({admin.name}) i {admin.kommun} ({admin.lan}). "
            "Tilldela salar till lektionerna enligt följande regler:\n"
            "1. Salens `typ` måste matcha lektionens `krav_typ`, salens `platser` måste vara minst `elever`, "
            "och salen får inte redan vara upptagen den tiden.\n"
            "2. Boka godkänd sal med `boka_sal`.\n"
            "3. Om ingen godkänd ledig sal finns för en lektion: boka INTE en felaktig sal, utan anropa `flagga_konflikt`.\n"
            "4. Avsluta med ett kort meddelande utan verktygsanrop när allt är klart."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=14,
            meta={
                "ssyk_code": "2341",
                "isced_f": "0111",
                "persona_uuids": [admin.uuid, t1.uuid, t2.uuid],
                "lessons": len(lessons),
            },
        )


def create():
    return SkolaSchemaBokning()
