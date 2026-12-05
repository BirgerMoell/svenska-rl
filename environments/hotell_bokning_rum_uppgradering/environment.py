"""Hotellreception: rumstilldelning, allergier, VIP-uppgradering och sen ankomst (SSYK 4224, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `4224-02` (Hotellreceptionister m.fl.:
"Administrera och bekräfta bokningar av rum och stugor via e-post och
bokningssystem") + `naiss-se/swedish-personas-v3`.

Deep 7-tool hospitality workflow requiring cross-referencing 3 sources:
- Today's arrivals (`lista_ankomster`)
- Room housekeeping, maintenance, pet-friendly & tier status (`lista_rum`)
- Guest inbox emails (`hamta_gastmejl` — hidden pet allergy, dog bringing, and late arrival!)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Incheckningslista kl. 14:00 på Stadshotellet i {kommun} ({lan}), receptionist {staff} (pass #{shift_no}): fördela rum och hantera gästmejl inför kvällens {n} ankomster.",
    "Hotellreceptionen i {kommun} ({staff}): läs gästinkorgen och städstatusen innan du tilldelar rum, uppgraderar eller bokar om till partnerhotell.",
    "Skiftöverlämning #{shift_no} ({staff}, {kommun}): vi har fullbelagt på vissa rumskategorier idag — matcha allergier, husdjur och VIP-status noggrant.",
]


@dataclass
class HotelState:
    arrivals: dict
    rooms: dict
    emails: list
    assigned: dict = field(default_factory=dict)          # bokning_id -> rum_nr
    upgraded: dict = field(default_factory=dict)          # bokning_id -> rum_nr
    relocated: set = field(default_factory=set)           # {bokning_id}
    late_code_sent: set = field(default_factory=set)      # {bokning_id}


def lista_ankomster(state: HotelState):
    return [
        {
            "bokning_id": bid,
            **a,
            "tilldelat_rum": state.assigned.get(bid) or state.upgraded.get(bid),
            "ombokat_partner": bid in state.relocated,
            "sen_ankomst_kod": bid in state.late_code_sent,
        }
        for bid, a in state.arrivals.items()
    ]


def lista_rum(state: HotelState):
    taken = set(state.assigned.values()) | set(state.upgraded.values())
    return [
        {"rum_nr": rnr, **r, "ledigt": rnr not in taken}
        for rnr, r in state.rooms.items()
    ]


def hamta_gastmejl(state: HotelState):
    return list(state.emails)


def tilldela_rum(state: HotelState, bokning_id: str, rum_nr: str):
    if bokning_id not in state.arrivals:
        raise ToolError(f"okänd bokning_id: {bokning_id}")
    if rum_nr not in state.rooms:
        raise ToolError(f"okänt rum_nr: {rum_nr}")
    r = state.rooms[rum_nr]
    if not r["stadat"] or r["underhall"]:
        raise ToolError(f"rum {rum_nr} är inte klart för incheckning")
    taken = {v for k, v in state.assigned.items() if k != bokning_id} | {v for k, v in state.upgraded.items() if k != bokning_id}
    if rum_nr in taken:
        raise ToolError(f"rum {rum_nr} är redan tilldelat")
    if r["kategori"] != state.arrivals[bokning_id]["bokad_kategori"]:
        raise ToolError(f"rum {rum_nr} har kategori {r['kategori']}, använd uppgradera_och_tilldela för uppgradering")
    state.assigned[bokning_id] = rum_nr
    state.upgraded.pop(bokning_id, None)
    state.relocated.discard(bokning_id)
    return {"status": "tilldelat", "bokning_id": bokning_id, "rum_nr": rum_nr}


def uppgradera_och_tilldela(state: HotelState, bokning_id: str, rum_nr: str):
    if bokning_id not in state.arrivals:
        raise ToolError(f"okänd bokning_id: {bokning_id}")
    if rum_nr not in state.rooms:
        raise ToolError(f"okänt rum_nr: {rum_nr}")
    r = state.rooms[rum_nr]
    if not r["stadat"] or r["underhall"]:
        raise ToolError(f"rum {rum_nr} är inte klart för incheckning")
    taken = {v for k, v in state.assigned.items() if k != bokning_id} | {v for k, v in state.upgraded.items() if k != bokning_id}
    if rum_nr in taken:
        raise ToolError(f"rum {rum_nr} är redan tilldelat")
    if r["kategori"] != "svit":
        raise ToolError("uppgradering sker till kategori 'svit'")
    state.upgraded[bokning_id] = rum_nr
    state.assigned.pop(bokning_id, None)
    state.relocated.discard(bokning_id)
    return {"status": "uppgraderat", "bokning_id": bokning_id, "rum_nr": rum_nr}


def boka_om_partnerhotell(state: HotelState, bokning_id: str):
    if bokning_id not in state.arrivals:
        raise ToolError(f"okänd bokning_id: {bokning_id}")
    state.relocated.add(bokning_id)
    state.assigned.pop(bokning_id, None)
    state.upgraded.pop(bokning_id, None)
    return {"status": "ombokat_partnerhotell", "bokning_id": bokning_id}


def skicka_sen_ankomst_kod(state: HotelState, bokning_id: str):
    if bokning_id not in state.arrivals:
        raise ToolError(f"okänd bokning_id: {bokning_id}")
    state.late_code_sent.add(bokning_id)
    return {"status": "kod_skickad", "bokning_id": bokning_id}


TOOLS = [
    Tool("lista_ankomster", "Listar dagens ankommande hotellgäster med bokad kategori ('standard'/'svit') och VIP-status.",
         {"type": "object", "properties": {}, "required": []}, lista_ankomster),
    Tool("lista_rum", "Listar hotellets rum med kategori, städstatus, underhållsstatus och om rummet är husdjursrum.",
         {"type": "object", "properties": {}, "required": []}, lista_rum),
    Tool("hamta_gastmejl", "Läser olästa mejl från dagens gäster (allergier, medföljande hund, sen ankomst efter kl. 22:00).",
         {"type": "object", "properties": {}, "required": []}, hamta_gastmejl),
    Tool("tilldela_rum", "Tilldelar ett städat, ledigt rum i samma kategori som gästen bokat.",
         {"type": "object", "properties": {"bokning_id": {"type": "string"}, "rum_nr": {"type": "string"}},
          "required": ["bokning_id", "rum_nr"]}, tilldela_rum, mutates=True),
    Tool("uppgradera_och_tilldela", "Uppgraderar en VIP-gäst kostnadsfritt till ledig 'svit' när bokad standardkategori saknar lämpligt rum.",
         {"type": "object", "properties": {"bokning_id": {"type": "string"}, "rum_nr": {"type": "string"}},
          "required": ["bokning_id", "rum_nr"]}, uppgradera_och_tilldela, mutates=True),
    Tool("boka_om_partnerhotell", "Bokar om gäst till partnerhotell när inget lämpligt ledigt rum finns (och gästen ej är VIP med ledig svit).",
         {"type": "object", "properties": {"bokning_id": {"type": "string"}}, "required": ["bokning_id"]},
         boka_om_partnerhotell, mutates=True),
    Tool("skicka_sen_ankomst_kod", "Skickar portkod för sen incheckning till gäst som anländer efter kl. 22:00.",
         {"type": "object", "properties": {"bokning_id": {"type": "string"}}, "required": ["bokning_id"]},
         skicka_sen_ankomst_kod, mutates=True),
]


class HotellBokningRumUppgradering(ToolEnvironment):
    id = "hotell_bokning_rum_uppgradering"

    def generate(self, rng):
        staff = sample_persona(rng, split=self._split, employed_only=True)
        shift_no = rng.randint(100, 999)
        base = rng.randint(200, 780)
        floor = rng.choice([2, 3, 4])

        r_allergy = f"{floor}01"
        r_pet = f"{floor}02"
        r_dirty = f"{floor}03"
        r_suite = f"{floor}10"

        rooms = {
            r_allergy: {"kategori": "standard", "stadat": True, "underhall": False, "husdjursrum": False},
            r_pet: {"kategori": "standard", "stadat": True, "underhall": False, "husdjursrum": True},
            r_dirty: {"kategori": "standard", "stadat": False, "underhall": True, "husdjursrum": False},
            r_suite: {"kategori": "svit", "stadat": True, "underhall": False, "husdjursrum": False},
        }

        scenarios = ["allergy_late", "dog_guest", "vip_upgrade", "relocate_std"]
        rng.shuffle(scenarios)

        arrivals, emails = {}, []
        exp_assign, exp_upg, exp_reloc, exp_late = {}, {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            bid = f"HTL-{base + idx}"
            guest = sample_persona(rng, split=self._split)
            if scen == "allergy_late":
                arrivals[bid] = {"gast": guest.name, "bokad_kategori": "standard", "vip": False}
                emails.append({
                    "bokning_id": bid, "fran": guest.name,
                    "text": f"Hej! Jag är kraftigt pälsdjursallergiker (måste ha allergifritt rum utan husdjur) och mitt tåg landar 23:15 ikväll (bokning {bid}).",
                })
                exp_assign[bid] = r_allergy
                exp_late.add(bid)
            elif scen == "dog_guest":
                arrivals[bid] = {"gast": guest.name, "bokad_kategori": "standard", "vip": False}
                emails.append({
                    "bokning_id": bid, "fran": guest.name,
                    "text": f"Hej, vi har med oss vår lilla hund på resan och behöver ett husdjursrum för bokning {bid}. Anländer ca 16:00.",
                })
                exp_assign[bid] = r_pet
            elif scen == "vip_upgrade":
                arrivals[bid] = {"gast": guest.name, "bokad_kategori": "standard", "vip": True}
                exp_upg[bid] = r_suite
            else:
                arrivals[bid] = {"gast": guest.name, "bokad_kategori": "standard", "vip": False}
                exp_reloc.add(bid)

        state = HotelState(arrivals=arrivals, rooms=rooms, emails=emails)

        reference = [
            {"tool": "lista_ankomster", "arguments": {}},
            {"tool": "lista_rum", "arguments": {}},
            {"tool": "hamta_gastmejl", "arguments": {}},
        ]
        for bid, rnr in sorted(exp_assign.items()):
            reference.append({"tool": "tilldela_rum", "arguments": {"bokning_id": bid, "rum_nr": rnr}})
        for bid, rnr in sorted(exp_upg.items()):
            reference.append({"tool": "uppgradera_och_tilldela", "arguments": {"bokning_id": bid, "rum_nr": rnr}})
        for bid in sorted(exp_reloc):
            reference.append({"tool": "boka_om_partnerhotell", "arguments": {"bokning_id": bid}})
        for bid in sorted(exp_late):
            reference.append({"tool": "skicka_sen_ankomst_kod", "arguments": {"bokning_id": bid}})
        reference.append({"final": "Klart: alla ankomster har fått rätt rum, uppgradering, ombokning och portkod."})

        def check(st: HotelState, final: str):
            required = len(exp_assign) + len(exp_upg) + len(exp_reloc) + len(exp_late)
            correct = (
                sum(1 for bid, rnr in exp_assign.items() if st.assigned.get(bid) == rnr)
                + sum(1 for bid, rnr in exp_upg.items() if st.upgraded.get(bid) == rnr)
                + sum(1 for bid in exp_reloc if bid in st.relocated)
                + sum(1 for bid in exp_late if bid in st.late_code_sent)
            )
            wrong = (
                sum(1 for bid, rnr in st.assigned.items() if exp_assign.get(bid) != rnr)
                + sum(1 for bid, rnr in st.upgraded.items() if exp_upg.get(bid) != rnr)
                + sum(1 for bid in st.relocated if bid not in exp_reloc)
                + sum(1 for bid in st.late_code_sent if bid not in exp_late)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(staff=staff.name, kommun=staff.kommun, lan=staff.lan, n=len(arrivals), shift_no=shift_no)
        instruction = (
            f"{opening}\n\n"
            "Fördela rummen så att alla gästkrav uppfylls:\n"
            "1. Läs `lista_ankomster`, `lista_rum` och `hamta_gastmejl` först.\n"
            "2. Endast rum med `stadat == true` och `underhall == false` får tilldelas. Gäst med hund MÅSTE få `husdjursrum == true`; pälsdjursallergiker MÅSTE få `husdjursrum == false`.\n"
            "3. Tilldela standardrum med `tilldela_rum` till gäster med specifika krav (allergi/hund) först. Om inga passande standardrum finns kvar: uppgradera VIP-gäst (`vip == true`) till ledig svit med `uppgradera_och_tilldela`; boka om icke-VIP-gäst till partnerhotell med `boka_om_partnerhotell`.\n"
            "4. Skicka `skicka_sen_ankomst_kod` till varje gäst som enligt mejl anländer efter kl. 22:00.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=18,
            meta={"ssyk_code": "4224", "isced_f": "0415", "task_catalogue_id": "4224-02",
                  "persona_uuids": [staff.uuid], "level": "hard"},
        )


def create():
    return HotellBokningRumUppgradering()
