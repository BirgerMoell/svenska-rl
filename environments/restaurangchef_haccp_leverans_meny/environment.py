"""HACCP-mottagningskontroll, reklamation och kvällsmeny (SSYK 1722, ISCED-F 0416).

Grounded in `task_catalogue` blueprint `1722-01` (Restaurang- och kökschefer,
nivå 2: "Säkerställa livsmedelssäkerhet (HACCP), hantera varumottagning och
anpassa kvällsmenyn vid leveransavvikelser") + `naiss-se/swedish-personas-v3`.

Deep 8-tool restaurant-operations workflow requiring cross-referencing 4 tables:
- Incoming deliveries (`lista_leveranser`)
- HACCP temperature & expiry check (`hamta_tempkontroll`)
- Tonight's dinner menu & ingredient mapping (`lista_kvallsmeny`)
- Backup local supplier stock (`hamta_reservlager`)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Varumottagning kl. 13:00 hos kökschef {chef} i {kommun} ({lan}), pass #{shift_no}: gör HACCP-kontroll på {n} råvaruleveranser och uppdatera kvällsmenyn.",
    "Kökets HACCP-logg #{shift_no} ({chef}, {kommun}): temperatur- och datumkontrollera inkommande varor, beställ ersättningsvaror eller stryk rätter som saknar täckning.",
    "Inför kvällsserveringen i {kommun} ({chef}): kontrollera kyl- och fryskedja (max +4 °C resp. -18 °C) och säkra att kvällsmenyn bara listar rätter med godkända råvaror.",
]


@dataclass
class KitchenState:
    deliveries: dict
    temps: dict
    menu: dict
    backup: dict
    accepted: set = field(default_factory=set)
    rejected: set = field(default_factory=set)
    reordered: set = field(default_factory=set)          # {artikel}
    removed_dishes: set = field(default_factory=set)     # {ratt_id}


def lista_leveranser(state: KitchenState):
    return [
        {
            "leverans_id": lid,
            **d,
            "godkand": lid in state.accepted,
            "reklamerad": lid in state.rejected,
        }
        for lid, d in state.deliveries.items()
    ]


def hamta_tempkontroll(state: KitchenState, leverans_id: str):
    if leverans_id not in state.temps:
        raise ToolError(f"okänd leverans_id: {leverans_id}")
    return {"leverans_id": leverans_id, **state.temps[leverans_id]}


def lista_kvallsmeny(state: KitchenState):
    return [
        {"ratt_id": rid, **m, "struken": rid in state.removed_dishes}
        for rid, m in state.menu.items()
    ]


def hamta_reservlager(state: KitchenState, artikel: str):
    if artikel not in state.backup:
        raise ToolError(f"okänd artikel: {artikel}")
    return {"artikel": artikel, **state.backup[artikel]}


def godkann_inleverans(state: KitchenState, leverans_id: str):
    if leverans_id not in state.deliveries:
        raise ToolError(f"okänd leverans_id: {leverans_id}")
    state.accepted.add(leverans_id)
    state.rejected.discard(leverans_id)
    return {"status": "godkand", "leverans_id": leverans_id}


def reklamera_och_kassera(state: KitchenState, leverans_id: str, orsak: str):
    if leverans_id not in state.deliveries:
        raise ToolError(f"okänd leverans_id: {leverans_id}")
    state.rejected.add(leverans_id)
    state.accepted.discard(leverans_id)
    return {"status": "reklamerad", "leverans_id": leverans_id, "orsak": orsak}


def bestall_ersattning(state: KitchenState, artikel: str):
    if artikel not in state.backup:
        raise ToolError(f"okänd artikel: {artikel}")
    if not state.backup[artikel]["finns_for_expressleverans"]:
        raise ToolError(f"artikel {artikel} finns inte för expressleverans")
    state.reordered.add(artikel)
    return {"status": "ersattning_bestalld", "artikel": artikel}


def stryk_ratt_fran_meny(state: KitchenState, ratt_id: str):
    if ratt_id not in state.menu:
        raise ToolError(f"okänd ratt_id: {ratt_id}")
    state.removed_dishes.add(ratt_id)
    return {"status": "struken", "ratt_id": ratt_id}


TOOLS = [
    Tool("lista_leveranser", "Listar dagens råvaruleveranser med artikel och förvaringstyp ('kyl'/'frys').",
         {"type": "object", "properties": {}, "required": []}, lista_leveranser),
    Tool("hamta_tempkontroll", "Hämtar uppmätt temperatur (°C) och om bäst-före-datum är utgånget.",
         {"type": "object", "properties": {"leverans_id": {"type": "string"}}, "required": ["leverans_id"]}, hamta_tempkontroll),
    Tool("lista_kvallsmeny", "Listar kvällens rätter med vilken huvudråvara (`artikel`) varje rätt kräver.",
         {"type": "object", "properties": {}, "required": []}, lista_kvallsmeny),
    Tool("hamta_reservlager", "Kontrollerar om lokal reservgrossist kan expressleverera en ersättningsartikel före kl. 16:00.",
         {"type": "object", "properties": {"artikel": {"type": "string"}}, "required": ["artikel"]}, hamta_reservlager),
    Tool("godkann_inleverans", "Godkänner en leverans som uppfyller HACCP-temperaturkrav och datumkrav.",
         {"type": "object", "properties": {"leverans_id": {"type": "string"}}, "required": ["leverans_id"]},
         godkann_inleverans, mutates=True),
    Tool("reklamera_och_kassera", "Reklamerar och kasserar leverans vid temperaturbrott (kyl > 4.0 °C, frys > -18.0 °C) eller utgånget datum.",
         {"type": "object", "properties": {"leverans_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["leverans_id", "orsak"]}, reklamera_och_kassera, mutates=True),
    Tool("bestall_ersattning", "Beställer expressleverans av en kasserad artikel om den behövs på kvällsmenyn och finns i reservlager.",
         {"type": "object", "properties": {"artikel": {"type": "string"}}, "required": ["artikel"]},
         bestall_ersattning, mutates=True),
    Tool("stryk_ratt_fran_meny", "Stryker en rätt från kvällsmenyn om dess huvudråvara kasserats och INTE finns i reservlager.",
         {"type": "object", "properties": {"ratt_id": {"type": "string"}}, "required": ["ratt_id"]},
         stryk_ratt_fran_meny, mutates=True),
]


class RestaurangchefHaccpLeveransMeny(ToolEnvironment):
    id = "restaurangchef_haccp_leverans_meny"

    def generate(self, rng):
        chef = sample_persona(rng, split=self._split, employed_only=True)
        shift_no = rng.randint(100, 999)
        base = rng.randint(200, 880)

        deliveries = {
            f"LEV-{base + 1}": {"artikel": "farsk_torsk", "typ": "kyl"},
            f"LEV-{base + 2}": {"artikel": "hjortfile", "typ": "kyl"},
            f"LEV-{base + 3}": {"artikel": "hallonsorbet", "typ": "frys"},
            f"LEV-{base + 4}": {"artikel": "kalvfond", "typ": "kyl"},
        }
        temps = {
            f"LEV-{base + 1}": {"temp_c": round(rng.uniform(1.2, 3.4), 1), "utganget_datum": False},       # OK
            f"LEV-{base + 2}": {"temp_c": round(rng.uniform(6.2, 9.5), 1), "utganget_datum": False},       # Bad temp, backup available!
            f"LEV-{base + 3}": {"temp_c": round(rng.uniform(-12.0, -8.5), 1), "utganget_datum": False},    # Bad frozen temp, NO backup -> remove dish!
            f"LEV-{base + 4}": {"temp_c": 2.5, "utganget_datum": True},                                    # Expired, NOT on menu -> reject only!
        }
        menu = {
            f"RAT-{base + 1}": {"namn": "Smörstekt torskrygg", "artikel": "farsk_torsk"},
            f"RAT-{base + 2}": {"namn": "Hjortfilé med rödvinssås", "artikel": "hjortfile"},
            f"RAT-{base + 3}": {"namn": "Hallonsorbet med maräng", "artikel": "hallonsorbet"},
        }
        backup = {
            "farsk_torsk": {"finns_for_expressleverans": True},
            "hjortfile": {"finns_for_expressleverans": True},
            "hallonsorbet": {"finns_for_expressleverans": False},
            "kalvfond": {"finns_for_expressleverans": True},  # not on menu -> don't reorder!
        }

        exp_acc = {f"LEV-{base + 1}"}
        exp_rej = {f"LEV-{base + 2}", f"LEV-{base + 3}", f"LEV-{base + 4}"}
        exp_reord = {"hjortfile"}
        exp_rem = {f"RAT-{base + 3}"}

        state = KitchenState(deliveries=deliveries, temps=temps, menu=menu, backup=backup)

        reference = [
            {"tool": "lista_leveranser", "arguments": {}},
            {"tool": "lista_kvallsmeny", "arguments": {}},
        ]
        for lid in sorted(deliveries):
            reference.append({"tool": "hamta_tempkontroll", "arguments": {"leverans_id": lid}})
        for art in sorted(["hjortfile", "hallonsorbet"]):
            reference.append({"tool": "hamta_reservlager", "arguments": {"artikel": art}})
        for lid in sorted(exp_acc):
            reference.append({"tool": "godkann_inleverans", "arguments": {"leverans_id": lid}})
        for lid in sorted(exp_rej):
            reference.append({"tool": "reklamera_och_kassera", "arguments": {"leverans_id": lid, "orsak": "HACCP-avvikelse"}})
        for art in sorted(exp_reord):
            reference.append({"tool": "bestall_ersattning", "arguments": {"artikel": art}})
        for rid in sorted(exp_rem):
            reference.append({"tool": "stryk_ratt_fran_meny", "arguments": {"ratt_id": rid}})
        reference.append({"final": "Klart: HACCP-mottagningen är genomförd, ersättning beställd och kvällsmenyn uppdaterad."})

        def check(st: KitchenState, final: str):
            required = len(exp_acc) + len(exp_rej) + len(exp_reord) + len(exp_rem)
            correct = (
                sum(1 for lid in exp_acc if lid in st.accepted)
                + sum(1 for lid in exp_rej if lid in st.rejected)
                + sum(1 for a in exp_reord if a in st.reordered)
                + sum(1 for r in exp_rem if r in st.removed_dishes)
            )
            wrong = (
                sum(1 for lid in st.accepted if lid not in exp_acc)
                + sum(1 for lid in st.rejected if lid not in exp_rej)
                + sum(1 for a in st.reordered if a not in exp_reord)
                + sum(1 for r in st.removed_dishes if r not in exp_rem)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(chef=chef.name, kommun=chef.kommun, lan=chef.lan, n=len(deliveries), shift_no=shift_no)
        instruction = (
            f"{opening}\n\n"
            "Följ restaurangens HACCP- och menyrutin:\n"
            "1. Kontrollera temperatur och datum för varje leverans: `kyl` får vara max `+4.0 °C`, `frys` max `-18.0 °C`, och `utganget_datum` måste vara `false`.\n"
            "2. Anropa `godkann_inleverans` för godkända leveranser och `reklamera_och_kassera` för underkända.\n"
            "3. För varje kasserad artikel som ingår i `lista_kvallsmeny`: kontrollera `hamta_reservlager`. Om `finns_for_expressleverans == true`, anropa `bestall_ersattning`; annars anropa `stryk_ratt_fran_meny` för den berörda rätten. Beställ INTE expressleverans för artiklar som inte finns på kvällsmenyn.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=22,
            meta={"ssyk_code": "1722", "isced_f": "0416", "task_catalogue_id": "1722-01",
                  "persona_uuids": [chef.uuid], "level": "hard"},
        )


def create():
    return RestaurangchefHaccpLeveransMeny()
