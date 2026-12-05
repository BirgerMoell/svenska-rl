"""Brandskyddstillsyn (LSO): föreläggande, vite och nyttjandeförbud (SSYK 3355, ISCED-F 0421).

Grounded in `task_catalogue` blueprint `3355-10` (Brandingenjörer och
byggnadsinspektörer m.fl.: "Genomföra tillsyn enligt LSO, granska
inspektionsprotokoll och fatta beslut om föreläggande, vite eller
nyttjandeförbud") + `naiss-se/swedish-personas-v3`.

Deep 8-tool regulatory enforcement workflow requiring cross-referencing 4 tables:
- Inspection objects (`lista_tillsynsobjekt`)
- Building permit max occupancy (`hamta_bygglov_data`)
- Field inspection protocol (`hamta_inspektionsprotokoll`)
- Prior injunction history (`hamta_tidigare_beslut` — repeat offenders trigger `vite`!)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "LSO-tillsynsärenden #{batch_no} ({kommun}, {lan}), brandingenjör {eng}: fatta myndighetsbeslut efter veckans {n} fältinspektioner.",
    "Ärendelista räddningstjänstens tillsynsavdelning i {kommun} ({eng}): korsgranska inspektionsprotokoll, tillåtet personantal och tidigare förelägganden.",
    "Tillsynsbeslut #{batch_no} ({eng}, {kommun}): avgör vilka lokaler som ska godkännas, föreläggas (med eller utan vite) eller beläggas med omedelbart nyttjandeförbud.",
]


@dataclass
class FireInspectionState:
    objects: dict
    permits: dict
    protocols: dict
    history: dict
    approved: set = field(default_factory=set)
    injunction: dict = field(default_factory=dict)        # objekt_id -> atgardstid_dagar
    fine_injunction: dict = field(default_factory=dict)   # objekt_id -> vite_kr
    prohibited: set = field(default_factory=set)          # {objekt_id}


def lista_tillsynsobjekt(state: FireInspectionState):
    return [
        {
            "objekt_id": oid,
            **o,
            "godkant": oid in state.approved,
            "forelaggande_dagar": state.injunction.get(oid),
            "vitesforelaggande_kr": state.fine_injunction.get(oid),
            "nyttjandeforbud": oid in state.prohibited,
        }
        for oid, o in state.objects.items()
    ]


def hamta_bygglov_data(state: FireInspectionState, objekt_id: str):
    if objekt_id not in state.permits:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    return {"objekt_id": objekt_id, **state.permits[objekt_id]}


def hamta_inspektionsprotokoll(state: FireInspectionState, objekt_id: str):
    if objekt_id not in state.protocols:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    return {"objekt_id": objekt_id, **state.protocols[objekt_id]}


def hamta_tidigare_beslut(state: FireInspectionState, objekt_id: str):
    if objekt_id not in state.history:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    return {"objekt_id": objekt_id, **state.history[objekt_id]}


def godkann_tillsyn(state: FireInspectionState, objekt_id: str):
    if objekt_id not in state.objects:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.approved.add(objekt_id)
    state.injunction.pop(objekt_id, None)
    state.fine_injunction.pop(objekt_id, None)
    state.prohibited.discard(objekt_id)
    return {"status": "godkant", "objekt_id": objekt_id}


def utfarda_forelaggande(state: FireInspectionState, objekt_id: str, atgardstid_dagar: int):
    if objekt_id not in state.objects:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.injunction[objekt_id] = int(atgardstid_dagar)
    state.approved.discard(objekt_id)
    state.fine_injunction.pop(objekt_id, None)
    state.prohibited.discard(objekt_id)
    return {"status": "forelaggande", "objekt_id": objekt_id, "atgardstid_dagar": int(atgardstid_dagar)}


def utfarda_vitesforelaggande(state: FireInspectionState, objekt_id: str, vite_kr: int):
    if objekt_id not in state.objects:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.fine_injunction[objekt_id] = int(vite_kr)
    state.approved.discard(objekt_id)
    state.injunction.pop(objekt_id, None)
    state.prohibited.discard(objekt_id)
    return {"status": "vitesforelaggande", "objekt_id": objekt_id, "vite_kr": int(vite_kr)}


def besluta_nyttjandeforbud(state: FireInspectionState, objekt_id: str, orsak: str):
    if objekt_id not in state.objects:
        raise ToolError(f"okänt objekt_id: {objekt_id}")
    state.prohibited.add(objekt_id)
    state.approved.discard(objekt_id)
    state.injunction.pop(objekt_id, None)
    state.fine_injunction.pop(objekt_id, None)
    return {"status": "nyttjandeforbud", "objekt_id": objekt_id, "orsak": orsak}


TOOLS = [
    Tool("lista_tillsynsobjekt", "Listar inspekterade samlingslokaler och verksamheter med lokalnamn och verksamhetstyp.",
         {"type": "object", "properties": {}, "required": []}, lista_tillsynsobjekt),
    Tool("hamta_bygglov_data", "Hämtar godkänt max antal personer enligt bygglov/brandskyddsbeskrivning.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]}, hamta_bygglov_data),
    Tool("hamta_inspektionsprotokoll", "Hämtar fältprotokoll: blockerade utrymningsvägar, antal personer vid tillsyn, godkända brandsläckare och SBA-dokumentation.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]}, hamta_inspektionsprotokoll),
    Tool("hamta_tidigare_beslut", "Kontrollerar om verksamheten har ett oåtgärdat tidigare föreläggande.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]}, hamta_tidigare_beslut),
    Tool("godkann_tillsyn", "Avslutar tillsynen utan anmärkning när samtliga brandskyddskrav är uppfyllda.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}}, "required": ["objekt_id"]},
         godkann_tillsyn, mutates=True),
    Tool("utfarda_forelaggande", "Utfärdar förstagångsföreläggande med 30 dagars åtgärdstid vid brister utan omedelbar livsfara.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}, "atgardstid_dagar": {"type": "integer"}},
          "required": ["objekt_id", "atgardstid_dagar"]}, utfarda_forelaggande, mutates=True),
    Tool("utfarda_vitesforelaggande", "Utfärdar vitesföreläggande (50 000 kr) när brister kvarstår trots tidigare föreläggande.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}, "vite_kr": {"type": "integer"}},
          "required": ["objekt_id", "vite_kr"]}, utfarda_vitesforelaggande, mutates=True),
    Tool("besluta_nyttjandeforbud", "Beslutar om omedelbart nyttjandeförbud vid blockerad utrymningsväg eller personantal > 120 % av bygglovets maxgräns.",
         {"type": "object", "properties": {"objekt_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["objekt_id", "orsak"]}, besluta_nyttjandeforbud, mutates=True),
]


class BrandingenjorTillsynForelaggande(ToolEnvironment):
    id = "brandingenjor_tillsyn_forelaggande"

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        venues = [
            ("Folkets Hus", "samlingslokal"),
            ("Nattklubben Kajen", "restaurang/nattklubb"),
            ("Sporthallen Nord", "idrottshall"),
            ("Hotell Kronan", "hotell"),
            ("Kulturscen Centrum", "teater"),
        ]
        rng.shuffle(venues)
        scenarios = ["ok", "first_injunction", "repeat_fine", "prohibit_exit", "prohibit_overcrowd"]
        rng.shuffle(scenarios)

        objects, permits, protocols, history = {}, {}, {}, {}
        exp_ok, exp_inj, exp_fine, exp_proh = set(), {}, {}, set()

        for idx, (scen, (vname, vtype)) in enumerate(zip(scenarios, venues), 1):
            oid = f"LSO-{base + idx}"
            max_p = rng.choice([100, 150, 200, 250])
            objects[oid] = {"lokal": vname, "verksamhet": vtype}
            permits[oid] = {"max_personantal": max_p}

            if scen == "ok":
                protocols[oid] = {"blockerad_utrymningsvag": False, "antal_personer_vid_tillsyn": int(max_p * 0.7), "brandslackare_ok": True, "sba_dokumenterat": True}
                history[oid] = {"tidigare_oatgardat_forelaggande": False}
                exp_ok.add(oid)
            elif scen == "first_injunction":
                protocols[oid] = {"blockerad_utrymningsvag": False, "antal_personer_vid_tillsyn": int(max_p * 0.8), "brandslackare_ok": False, "sba_dokumenterat": True}
                history[oid] = {"tidigare_oatgardat_forelaggande": False}
                exp_inj[oid] = 30
            elif scen == "repeat_fine":
                protocols[oid] = {"blockerad_utrymningsvag": False, "antal_personer_vid_tillsyn": int(max_p * 0.9), "brandslackare_ok": True, "sba_dokumenterat": False}
                history[oid] = {"tidigare_oatgardat_forelaggande": True}
                exp_fine[oid] = 50000
            elif scen == "prohibit_exit":
                protocols[oid] = {"blockerad_utrymningsvag": True, "antal_personer_vid_tillsyn": int(max_p * 0.6), "brandslackare_ok": True, "sba_dokumenterat": True}
                history[oid] = {"tidigare_oatgardat_forelaggande": False}
                exp_proh.add(oid)
            else:
                protocols[oid] = {"blockerad_utrymningsvag": False, "antal_personer_vid_tillsyn": int(max_p * 1.35), "brandslackare_ok": True, "sba_dokumenterat": True}
                history[oid] = {"tidigare_oatgardat_forelaggande": False}
                exp_proh.add(oid)

        state = FireInspectionState(objects=objects, permits=permits, protocols=protocols, history=history)

        reference = [{"tool": "lista_tillsynsobjekt", "arguments": {}}]
        for oid in sorted(objects):
            reference.append({"tool": "hamta_bygglov_data", "arguments": {"objekt_id": oid}})
            reference.append({"tool": "hamta_inspektionsprotokoll", "arguments": {"objekt_id": oid}})
            reference.append({"tool": "hamta_tidigare_beslut", "arguments": {"objekt_id": oid}})
        for oid in sorted(exp_ok):
            reference.append({"tool": "godkann_tillsyn", "arguments": {"objekt_id": oid}})
        for oid, days in sorted(exp_inj.items()):
            reference.append({"tool": "utfarda_forelaggande", "arguments": {"objekt_id": oid, "atgardstid_dagar": days}})
        for oid, fine in sorted(exp_fine.items()):
            reference.append({"tool": "utfarda_vitesforelaggande", "arguments": {"objekt_id": oid, "vite_kr": fine}})
        for oid in sorted(exp_proh):
            reference.append({"tool": "besluta_nyttjandeforbud", "arguments": {"objekt_id": oid, "orsak": "blockerad utrymningsväg eller kraftig överbeläggning"}})
        reference.append({"final": "Klart: samtliga LSO-tillsynsbeslut är fattade och registrerade."})

        def check(st: FireInspectionState, final: str):
            required = len(exp_ok) + len(exp_inj) + len(exp_fine) + len(exp_proh)
            correct = (
                sum(1 for oid in exp_ok if oid in st.approved)
                + sum(1 for oid, d in exp_inj.items() if st.injunction.get(oid) == d)
                + sum(1 for oid, f in exp_fine.items() if st.fine_injunction.get(oid) == f)
                + sum(1 for oid in exp_proh if oid in st.prohibited)
            )
            wrong = (
                sum(1 for oid in st.approved if oid not in exp_ok)
                + sum(1 for oid, d in st.injunction.items() if exp_inj.get(oid) != d)
                + sum(1 for oid, f in st.fine_injunction.items() if exp_fine.get(oid) != f)
                + sum(1 for oid in st.prohibited if oid not in exp_proh)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(eng=eng.name, kommun=eng.kommun, lan=eng.lan, n=len(objects), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Fatta beslut för varje tillsynsobjekt i följande prioritetsordning:\n"
            "1. **Omedelbart nyttjandeförbud** (`besluta_nyttjandeforbud`): om `blockerad_utrymningsvag == true` ELLER `antal_personer_vid_tillsyn > 1.2 × max_personantal`.\n"
            "2. **Vitesföreläggande** (`utfarda_vitesforelaggande` med `vite_kr = 50000`): om inget nyttjandeförbud, men brister finns (`brandslackare_ok == false` ELLER `sba_dokumenterat == false` ELLER `antal_personer_vid_tillsyn > max_personantal`) OCH `tidigare_oatgardat_forelaggande == true`.\n"
            "3. **Föreläggande utan vite** (`utfarda_forelaggande` med `atgardstid_dagar = 30`): om brister finns enligt ovan men `tidigare_oatgardat_forelaggande == false`.\n"
            "4. **Godkänn tillsyn** (`godkann_tillsyn`): om inga brister föreligger.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=28,
            meta={"ssyk_code": "3355", "isced_f": "0421", "task_catalogue_id": "3355-10",
                  "persona_uuids": [eng.uuid], "level": "hard"},
        )


def create():
    return BrandingenjorTillsynForelaggande()
