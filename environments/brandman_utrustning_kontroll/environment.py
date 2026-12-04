"""Skiftkontroll av räddningsutrustning på brandstation (SSYK 5411, ISCED-F 1032).

Grounded in `task_catalogue` blueprint `5411-07` (Brandmän: "Kontrollera och
dokumentera rökdykarutrustning, värmekameror och släckfordonets materiel vid
skiftbyte") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona


@dataclass
class FireGearState:
    gear: dict
    approved: set = field(default_factory=set)
    out_of_service: set = field(default_factory=set)


def lista_utrustning(state: FireGearState):
    return [
        {
            "utrustning_id": gid,
            **g,
            "godkand": gid in state.approved,
            "tagen_ur_drift": gid in state.out_of_service,
        }
        for gid, g in state.gear.items()
    ]


def godkann_utrustning(state: FireGearState, utrustning_id: str):
    if utrustning_id not in state.gear:
        raise ToolError(f"utrustning_id {utrustning_id} finns inte")
    state.approved.add(utrustning_id)
    state.out_of_service.discard(utrustning_id)
    return {"status": "godkand", "utrustning_id": utrustning_id}


def tag_ur_drift(state: FireGearState, utrustning_id: str):
    if utrustning_id not in state.gear:
        raise ToolError(f"utrustning_id {utrustning_id} finns inte")
    state.out_of_service.add(utrustning_id)
    state.approved.discard(utrustning_id)
    return {"status": "tagen_ur_drift", "utrustning_id": utrustning_id}


TOOLS = [
    Tool("lista_utrustning", "Listar brandbilens kontrollpunkter med typ, tryck/batteri och besiktningsstatus.",
         {"type": "object", "properties": {}, "required": []}, lista_utrustning),
    Tool("godkann_utrustning", "Godkänner utrustning som klar för utryckning.",
         {"type": "object", "properties": {"utrustning_id": {"type": "string"}}, "required": ["utrustning_id"]},
         godkann_utrustning, mutates=True),
    Tool("tag_ur_drift", "Tar defekt eller ej godkänd utrustning ur drift och beställer reserv.",
         {"type": "object", "properties": {"utrustning_id": {"type": "string"}}, "required": ["utrustning_id"]},
         tag_ur_drift, mutates=True),
]


class BrandmanUtrustningKontroll(ToolEnvironment):
    id = "brandman_utrustning_kontroll"

    def generate(self, rng):
        ff = sample_persona(rng, split=self._split, employed_only=True)
        scenarios = ["scba_ok", "scba_low", "cam_ok", "cam_bad", "hyd_bad"]
        rng.shuffle(scenarios)
        base = rng.randint(100, 890)
        gear, exp_ok, exp_out = {}, set(), set()

        for idx, scen in enumerate(scenarios, 1):
            gid = f"RTJ-{base + idx}"
            if scen == "scba_ok":
                gear[gid] = {"typ": "rokdykarflaska", "tryck_bar": rng.randint(275, 300), "batteri_pct": None, "besiktning_giltig": True, "funktionsprov_ok": True}
                exp_ok.add(gid)
            elif scen == "scba_low":
                gear[gid] = {"typ": "rokdykarflaska", "tryck_bar": rng.randint(210, 265), "batteri_pct": None, "besiktning_giltig": True, "funktionsprov_ok": True}
                exp_out.add(gid)
            elif scen == "cam_ok":
                gear[gid] = {"typ": "varmekamera", "tryck_bar": None, "batteri_pct": rng.randint(85, 100), "besiktning_giltig": True, "funktionsprov_ok": True}
                exp_ok.add(gid)
            elif scen == "cam_bad":
                gear[gid] = {"typ": "varmekamera", "tryck_bar": None, "batteri_pct": rng.randint(30, 75), "besiktning_giltig": True, "funktionsprov_ok": True}
                exp_out.add(gid)
            else:
                gear[gid] = {"typ": "hydraulverktyg", "tryck_bar": None, "batteri_pct": None, "besiktning_giltig": rng.choice([True, False]), "funktionsprov_ok": False}
                exp_out.add(gid)

        state = FireGearState(gear=gear)
        reference = [{"tool": "lista_utrustning", "arguments": {}}]
        for gid in sorted(exp_ok):
            reference.append({"tool": "godkann_utrustning", "arguments": {"utrustning_id": gid}})
        for gid in sorted(exp_out):
            reference.append({"tool": "tag_ur_drift", "arguments": {"utrustning_id": gid}})
        reference.append({"final": "Klart: skiftkontrollen av räddningsutrustningen är genomförd och loggad."})

        def check(st: FireGearState, final: str):
            required = len(exp_ok) + len(exp_out)
            correct = sum(1 for gid in exp_ok if gid in st.approved) + sum(1 for gid in exp_out if gid in st.out_of_service)
            wrong = sum(1 for gid in st.approved if gid not in exp_ok) + sum(1 for gid in st.out_of_service if gid not in exp_out)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som brandman ({ff.name}) vid räddningstjänsten i {ff.kommun} ({ff.lan}) och gör daglig skiftkontroll av släckbilens utrustning.\n"
            "Anropa `godkann_utrustning` om ALLA krav för typen är uppfyllda, annars anropa `tag_ur_drift`:\n"
            "- Alla typer kräver `besiktning_giltig == true` OCH `funktionsprov_ok == true`.\n"
            "- `rokdykarflaska`: kräver dessutom `tryck_bar >= 270`.\n"
            "- `varmekamera`: kräver dessutom `batteri_pct >= 80`.\n"
            "- `hydraulverktyg`: kräver grundkraven ovan.\n"
            "Avsluta med ett kort besked utan verktygsanrop när samtliga poster kontrollerats."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=14,
            meta={"ssyk_code": "5411", "isced_f": "1032", "task_catalogue_id": "5411-07",
                  "persona_uuids": [ff.uuid]},
        )


def create():
    return BrandmanUtrustningKontroll()
