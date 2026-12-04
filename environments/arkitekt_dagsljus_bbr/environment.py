"""Dagsljuskrav och rumshöjd enligt Boverkets byggregler BBR (SSYK 2161, ISCED-F 0731).

Grounded in `task_catalogue` blueprint `2161-02` (Arkitekter m.fl., 77 SCB personas:
"Producerar detaljerade ritningar och modeller för bygglovsansökan enligt Boverkets
byggregler") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

BBR_RULES = """Regler för bostadsrum (Boverkets byggregler BBR – förenklad dagsljusmetod):
Ett bostadsrum är **godkänt** (`"godkant"`) OM OCH ENDAST OM:
1. Fönsterglasarea `>= 10 %` av rummets golvarea (`glasarea_m2 >= golvarea_m2 × 0,10`), OCH
2. Rumshöjd `>= 2,40 m` (`rumshojd_cm >= 240`).
Om minst ett krav brister: `"underkant"`.
Returnera ett JSON-objekt som mappar varje rums namn till `"godkant"` eller `"underkant"`.
"""

ROOM_NAMES = ["Vardagsrum", "Sovrum 1", "Sovrum 2", "Kök/matplats"]


class ArkitektDagsljusBbr(TypedEnvironment):
    id = "arkitekt_dagsljus_bbr"
    abstention = True

    def generate(self, rng):
        arch = sample_persona(rng, split=self._split, ssyk_prefix=("216", "311"))
        missing = rng.random() < 0.12
        omitted = rng.randrange(len(ROOM_NAMES)) if missing else None

        rows, expected = [], {}
        for i, name in enumerate(ROOM_NAMES):
            floor_m2 = rng.choice([10, 12, 15, 18, 20, 25, 30])
            # glass in tenths of m2 (e.g. 15 -> 1.5 m2); requirement glass_x10 >= floor_m2
            ok_glass = rng.random() < 0.65
            glass_x10 = floor_m2 + rng.choice([0, 2, 5, 8]) if ok_glass else max(4, floor_m2 - rng.choice([1, 2, 4]))
            height_cm = rng.choice([230, 235, 240, 245, 250, 270])
            ok = (glass_x10 >= floor_m2) and (height_cm >= 240)
            expected[name] = "godkant" if ok else "underkant"
            g_str = "fönstermått saknas" if i == omitted else f"{glass_x10 / 10:.1f} m²"
            rows.append(f"| {name} | {floor_m2} m² | {g_str} | {height_cm / 100:.2f} m |")

        prompt = (
            f"Du arbetar som arkitekt ({arch.name}) i {arch.kommun} ({arch.lan}) och kontrollerar "
            "lägenhetsritningen mot Boverkets byggregler (BBR).\n\n"
            "| Rum | Golvarea | Fönsterglasarea | Rumshöjd |\n|---|---:|---:|---:|\n"
            + "\n".join(rows)
            + "\n\n"
            + BBR_RULES
        )
        spec = {"type": "abstain"} if missing else {"type": "mapping", "value": expected}
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2161", "isced_f": "0731", "task_catalogue_id": "2161-02",
             "persona_uuids": [arch.uuid], "unanswerable": missing},
        )


def create():
    return ArkitektDagsljusBbr()
