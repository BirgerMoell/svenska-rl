"""Uppföljning av behandlingsplan på svenskt HVB-hem (SSYK 3411, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `3411-02` (Behandlingsassistenter och
socialpedagoger m.fl., 200 SCB personas: "Dokumenterar dagliga händelser, observationer
och insatser i klientens journal") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

HVB_RULES = """Regler för fasuppflyttning i behandlingsprogram (HVB / socialpedagogik):
1. Räkna `antal_godkanda_veckor`: antal veckor i loggen där `prov == "negativt"` OCH `samtal_genomfort == "ja"`.
2. Räkna `antal_avvikelser`: antal veckor där `prov == "positivt"` ELLER `prov == "uteblev"`.
3. Beslut om fasbyte (`beslut`):
   - Om `antal_avvikelser == 0` OCH `antal_godkanda_veckor >= 4`: `"nasta_fas"`
   - Annars om `antal_avvikelser >= 2`: `"omprovning_plan"`
   - Annars: `"kvar_i_fas"`
Returnera ett JSON-objekt med nycklarna `"antal_godkanda_veckor"` (heltal), `"antal_avvikelser"` (heltal) och `"beslut"`.
"""


class BehandlingsassistentDrogtestLogg(TypedEnvironment):
    id = "behandlingsassistent_drogtest_logg"
    abstention = True

    def generate(self, rng):
        staff = sample_persona(rng, split=self._split, ssyk_prefix=("341", "534", "266"))
        client = sample_persona(rng, split=self._split, min_age=18, max_age=55, exclude_uuids={staff.uuid})

        n_weeks = 5
        ok_w, dev_w = 0, 0
        rows = []
        missing = rng.random() < 0.12
        omitted = rng.randrange(n_weeks) if missing else None

        for i in range(1, n_weeks + 1):
            prov = rng.choices(["negativt", "positivt", "uteblev"], weights=[7, 2, 1])[0]
            talk = rng.choices(["ja", "nej"], weights=[8, 2])[0]
            if prov == "negativt" and talk == "ja":
                ok_w += 1
            if prov in ("positivt", "uteblev"):
                dev_w += 1
            p_str = "provresultat saknas" if (i - 1) == omitted else f"`{prov}`"
            rows.append(f"| Vecka {i} | {p_str} | `{talk}` |")

        dec = "nasta_fas" if (dev_w == 0 and ok_w >= 4) else ("omprovning_plan" if dev_w >= 2 else "kvar_i_fas")
        prompt = (
            f"Du arbetar som behandlingsassistent ({staff.name}) i {staff.kommun} ({staff.lan}) och gör en "
            f"5-veckorsuppföljning i genomförandeplanen för klienten {client.first_name}.\n\n"
            "| Vecka | Provsvar | Behandlingssamtal genomfört |\n|---|---|---|\n"
            + "\n".join(rows)
            + "\n\n"
            + HVB_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"antal_godkanda_veckor": ok_w, "antal_avvikelser": dev_w, "beslut": dec}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3411", "isced_f": "0415", "task_catalogue_id": "3411-02",
             "persona_uuids": [staff.uuid, client.uuid], "unanswerable": missing},
        )


def create():
    return BehandlingsassistentDrogtestLogg()
