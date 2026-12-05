"""Medicinteknisk säkerhetskontroll, kalibrering och återkallelser (SSYK 3211, ISCED-F 0914).

Grounded in `task_catalogue` blueprint `3211-05` (Tekniker, bilddiagnostik och
medicinteknisk utrustning: "Utföra elsäkerhetskontroll, kalibrering och hantera
säkerhetsmeddelanden från tillverkare/Läkemedelsverket") +
`naiss-se/swedish-personas-v3`.

Deep 8-tool biomedical-engineering workflow requiring cross-referencing 4 tables:
- Hospital medical devices (`lista_utrustning`)
- Electrical safety & calibration logs (`hamta_matprotokoll`)
- Manufacturer/Läkemedelsverket safety recalls (`hamta_sakerhetslarm`)
- Loaner replacement pool (`lista_utbytesenheter`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "MTA-besiktningslista #{batch_no} på sjukhuset i {kommun} ({lan}), medicinteknisk ingenjör {eng}: kontrollera elsäkerhet, kalibrering, återkallelser och utbytesenheter för {n} apparater.",
    "Medicinteknik rond #{batch_no} ({eng}, {kommun}): korsgranska mätprotokoll och säkerhetsmeddelanden från Läkemedelsverket innan utrustningen släpps till klinik.",
    "Säkerhetsbesiktning MTA ({eng}, {kommun}): spärra och byt ut apparater med hög läckström eller aktiv återkallelse och rapportera allvarliga säkerhetsfel.",
]


@dataclass
class MedTechState:
    devices: dict
    protocols: dict
    recalls: list
    loaners: dict
    approved: set = field(default_factory=set)
    calibrated: set = field(default_factory=set)
    swapped: dict = field(default_factory=dict)          # enhet_id -> ersattare_id
    reported_mpa: set = field(default_factory=set)       # {enhet_id}


def lista_utrustning(state: MedTechState):
    return [
        {
            "enhet_id": eid,
            **d,
            "godkand": eid in state.approved,
            "kalibrerad": eid in state.calibrated,
            "utbytt_mot": state.swapped.get(eid),
            "rapporterad_lv": eid in state.reported_mpa,
        }
        for eid, d in state.devices.items()
    ]


def hamta_matprotokoll(state: MedTechState, enhet_id: str):
    if enhet_id not in state.protocols:
        raise ToolError(f"okänd enhet_id: {enhet_id}")
    return {"enhet_id": enhet_id, **state.protocols[enhet_id]}


def hamta_sakerhetslarm(state: MedTechState):
    return list(state.recalls)


def lista_utbytesenheter(state: MedTechState):
    used = set(state.swapped.values())
    return [{"ersattare_id": lid, **l, "ledig": lid not in used} for lid, l in state.loaners.items()]


def godkann_klinisk_drift(state: MedTechState, enhet_id: str):
    if enhet_id not in state.devices:
        raise ToolError(f"okänd enhet_id: {enhet_id}")
    state.approved.add(enhet_id)
    state.calibrated.discard(enhet_id)
    state.swapped.pop(enhet_id, None)
    return {"status": "godkand", "enhet_id": enhet_id}


def kalibrera_och_godkann(state: MedTechState, enhet_id: str):
    if enhet_id not in state.devices:
        raise ToolError(f"okänd enhet_id: {enhet_id}")
    state.calibrated.add(enhet_id)
    state.approved.discard(enhet_id)
    state.swapped.pop(enhet_id, None)
    return {"status": "kalibrerad_och_godkand", "enhet_id": enhet_id}


def sparra_och_byt_ut(state: MedTechState, enhet_id: str, ersattare_id: str):
    if enhet_id not in state.devices:
        raise ToolError(f"okänd enhet_id: {enhet_id}")
    if ersattare_id not in state.loaners:
        raise ToolError(f"okänd ersattare_id: {ersattare_id}")
    if state.loaners[ersattare_id]["typ"] != state.devices[enhet_id]["typ"]:
        raise ToolError("utbytesenheten måste ha samma apparattyp")
    used = {v for k, v in state.swapped.items() if k != enhet_id}
    if ersattare_id in used:
        raise ToolError(f"ersattare_id {ersattare_id} är redan utlämnad")
    state.swapped[enhet_id] = ersattare_id
    state.approved.discard(enhet_id)
    state.calibrated.discard(enhet_id)
    return {"status": "sparrad_och_utbytt", "enhet_id": enhet_id, "ersattare_id": ersattare_id}


def skicka_avvikelse_lakemedelsverket(state: MedTechState, enhet_id: str):
    if enhet_id not in state.devices:
        raise ToolError(f"okänd enhet_id: {enhet_id}")
    state.reported_mpa.add(enhet_id)
    return {"status": "rapporterad_lakemedelsverket", "enhet_id": enhet_id}


TOOLS = [
    Tool("lista_utrustning", "Listar medicinteknisk utrustning för besiktning med apparattyp och modellserie.",
         {"type": "object", "properties": {}, "required": []}, lista_utrustning),
    Tool("hamta_matprotokoll", "Hämtar mätprotokoll: patientläckström (µA, max 100 µA) och månader sedan senaste kalibrering (max 12 mån).",
         {"type": "object", "properties": {"enhet_id": {"type": "string"}}, "required": ["enhet_id"]}, hamta_matprotokoll),
    Tool("hamta_sakerhetslarm", "Hämtar aktiva säkerhetsmeddelanden/återkallelser från tillverkare och Läkemedelsverket (per modellserie).",
         {"type": "object", "properties": {}, "required": []}, hamta_sakerhetslarm),
    Tool("lista_utbytesenheter", "Listar godkända utbytesenheter i MTA:s reservpool per apparattyp.",
         {"type": "object", "properties": {}, "required": []}, lista_utbytesenheter),
    Tool("godkann_klinisk_drift", "Godkänner apparat utan åtgärd när elsäkerhet, kalibrering och återkallelsekontroll är utan anmärkning.",
         {"type": "object", "properties": {"enhet_id": {"type": "string"}}, "required": ["enhet_id"]},
         godkann_klinisk_drift, mutates=True),
    Tool("kalibrera_och_godkann", "Utför kalibrering och godkänner apparat när kalibrering > 12 mån men elsäkerhet ok och ingen återkallelse.",
         {"type": "object", "properties": {"enhet_id": {"type": "string"}}, "required": ["enhet_id"]},
         kalibrera_och_godkann, mutates=True),
    Tool("sparra_och_byt_ut", "Spärrar defekt eller återkallad apparat och lämnar ut matchande utbytesenhet.",
         {"type": "object", "properties": {"enhet_id": {"type": "string"}, "ersattare_id": {"type": "string"}},
          "required": ["enhet_id", "ersattare_id"]}, sparra_och_byt_ut, mutates=True),
    Tool("skicka_avvikelse_lakemedelsverket", "Rapporterar till Läkemedelsverket vid elsäkerhetsfel (läckström > 100 µA) eller aktiv säkerhetsåterkallelse.",
         {"type": "object", "properties": {"enhet_id": {"type": "string"}}, "required": ["enhet_id"]},
         skicka_avvikelse_lakemedelsverket, mutates=True),
]


class MedicinteknikServiceBesiktning(ToolEnvironment):
    id = "medicinteknik_service_besiktning"

    def generate(self, rng):
        eng = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 880)

        l_pump = f"RES-{base}1"
        l_defib = f"RES-{base}2"
        loaners = {
            l_pump: {"typ": "infusionspump", "modell": "InfusPro-9"},
            l_defib: {"typ": "defibrillator", "modell": "CardioSafe-5"},
        }
        recalls = [
            {"modell": "InfusOld-3", "allvarlighetsgrad": "omedelbar_sparr", "orsak": "Risk för överdosering vid mjukvarufel"},
        ]

        scenarios = ["ok_monitor", "calibrate_pump", "recall_pump", "leakage_defib"]
        rng.shuffle(scenarios)

        devices, protocols = {}, {}
        exp_ok, exp_cal, exp_swap, exp_mpa = set(), set(), {}, set()

        for idx, scen in enumerate(scenarios, 1):
            eid = f"MTA-{base + idx}"
            if scen == "ok_monitor":
                devices[eid] = {"typ": "patientmonitor", "modell": "VitalMon-7"}
                protocols[eid] = {"lackstrom_ua": rng.randint(15, 55), "manader_sedan_kalibrering": rng.randint(2, 10)}
                exp_ok.add(eid)
            elif scen == "calibrate_pump":
                devices[eid] = {"typ": "infusionspump", "modell": "InfusPro-9"}
                protocols[eid] = {"lackstrom_ua": rng.randint(20, 60), "manader_sedan_kalibrering": rng.randint(13, 18)}
                exp_cal.add(eid)
            elif scen == "recall_pump":
                devices[eid] = {"typ": "infusionspump", "modell": "InfusOld-3"}
                protocols[eid] = {"lackstrom_ua": 28, "manader_sedan_kalibrering": 4}  # looks ok locally, but recalled!
                exp_swap[eid] = l_pump
                exp_mpa.add(eid)
            else:
                devices[eid] = {"typ": "defibrillator", "modell": "CardioSafe-4"}
                protocols[eid] = {"lackstrom_ua": rng.randint(118, 195), "manader_sedan_kalibrering": 5}
                exp_swap[eid] = l_defib
                exp_mpa.add(eid)

        state = MedTechState(devices=devices, protocols=protocols, recalls=recalls, loaners=loaners)

        reference = [
            {"tool": "lista_utrustning", "arguments": {}},
            {"tool": "hamta_sakerhetslarm", "arguments": {}},
            {"tool": "lista_utbytesenheter", "arguments": {}},
        ]
        for eid in sorted(devices):
            reference.append({"tool": "hamta_matprotokoll", "arguments": {"enhet_id": eid}})
        for eid in sorted(exp_ok):
            reference.append({"tool": "godkann_klinisk_drift", "arguments": {"enhet_id": eid}})
        for eid in sorted(exp_cal):
            reference.append({"tool": "kalibrera_och_godkann", "arguments": {"enhet_id": eid}})
        for eid, lid in sorted(exp_swap.items()):
            reference.append({"tool": "sparra_och_byt_ut", "arguments": {"enhet_id": eid, "ersattare_id": lid}})
        for eid in sorted(exp_mpa):
            reference.append({"tool": "skicka_avvikelse_lakemedelsverket", "arguments": {"enhet_id": eid}})
        reference.append({"final": "Klart: all medicinteknisk utrustning har besiktigats, bytts ut och rapporterats."})

        def check(st: MedTechState, final: str):
            required = len(exp_ok) + len(exp_cal) + len(exp_swap) + len(exp_mpa)
            correct = (
                sum(1 for eid in exp_ok if eid in st.approved)
                + sum(1 for eid in exp_cal if eid in st.calibrated)
                + sum(1 for eid, l in exp_swap.items() if st.swapped.get(eid) == l)
                + sum(1 for eid in exp_mpa if eid in st.reported_mpa)
            )
            wrong = (
                sum(1 for eid in st.approved if eid not in exp_ok)
                + sum(1 for eid in st.calibrated if eid not in exp_cal)
                + sum(1 for eid, l in st.swapped.items() if exp_swap.get(eid) != l)
                + sum(1 for eid in st.reported_mpa if eid not in exp_mpa)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(eng=eng.name, kommun=eng.kommun, lan=eng.lan, n=len(devices), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Kontrollera varje apparat mot mätprotokoll och säkerhetslarm:\n"
            "1. **Spärra, byt ut och rapportera**: om `lackstrom_ua > 100` ELLER apparatens `modell` förekommer i `hamta_sakerhetslarm` -> anropa `sparra_och_byt_ut` med en ledig utbytesenhet av samma `typ` OCH anropa `skicka_avvikelse_lakemedelsverket`.\n"
            "2. **Kalibrera och godkänn** (`kalibrera_och_godkann`): om ingen spärr enligt steg 1 men `manader_sedan_kalibrering > 12`.\n"
            "3. **Godkänn direkt** (`godkann_klinisk_drift`): för övriga apparater.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "3211", "isced_f": "0914", "task_catalogue_id": "3211-05",
                  "persona_uuids": [eng.uuid], "level": "hard"},
        )


def create():
    return MedicinteknikServiceBesiktning()
