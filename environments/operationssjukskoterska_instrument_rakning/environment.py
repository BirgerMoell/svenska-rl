"""Kontrollräkning av torkdukar och instrument på operation (SSYK 2231, ISCED-F 0913).

Grounded in `task_catalogue` blueprint `2231-05` (Operationssjuksköterskor:
"Genomföra och dokumentera kontrollräkning av torkdukar, kompresser och
instrument före, under och efter kirurgiskt ingrepp") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

COUNT_RULES = """Säkerhetsregler för kontrollräkning före sårförslutning:
1. För varje kategori beräknas förväntat slutantal som `startantal + tillagda_under_op`.
2. `differens_totalt` = summan av absolutbeloppen `|forvantat - slutraknat|` över alla tre kategorier (torkdukar, kompresser, nålar).
3. `beslut` (sträng):
   - `"godkann_forsslutning"` om `differens_totalt == 0`.
   - `"stoppa_och_rontga"` om `differens_totalt > 0`.
Returnera ett JSON-objekt med nycklarna `"differens_totalt"` (heltal) och `"beslut"` (sträng).
"""


class OperationssjukskoterskaInstrumentRakning(TypedEnvironment):
    id = "operationssjukskoterska_instrument_rakning"
    abstention = True

    def generate(self, rng):
        nurse = sample_persona(rng, split=self._split, ssyk_prefix=("223", "222"))
        op_id = f"OP-{rng.randint(1000, 9999)}"
        t_start, t_add = rng.randint(10, 25), rng.randint(0, 15)
        k_start, k_add = rng.randint(15, 30), rng.randint(0, 20)
        n_start, n_add = rng.randint(4, 12), rng.randint(0, 8)

        t_exp, k_exp, n_exp = t_start + t_add, k_start + k_add, n_start + n_add
        has_disc = rng.random() < 0.45
        t_end, k_end, n_end = t_exp, k_exp, n_exp
        if has_disc:
            which = rng.choice(["t", "k", "n"])
            delta = rng.choice([-2, -1, 1])
            if which == "t":
                t_end = max(0, t_exp + delta)
            elif which == "k":
                k_end = max(0, k_exp + delta)
            else:
                n_end = max(0, n_exp + delta)

        diff = abs(t_exp - t_end) + abs(k_exp - k_end) + abs(n_exp - n_end)
        decision = "godkann_forsslutning" if diff == 0 else "stoppa_och_rontga"

        missing = rng.random() < 0.12
        omitted = rng.choice(["k_add", "n_end"]) if missing else None

        prompt = (
            f"Du arbetar som operationssjuksköterska ({nurse.name}) i {nurse.kommun} ({nurse.lan}) "
            f"och gör sluträkning inför bukförslutning på operation {op_id}.\n\n"
            f"- Torkdukar: start = {t_start}, tillagda = {t_add}, sluträknade = {t_end}\n"
            f"- Kompresser: start = {k_start}, tillagda = {'ej noterat' if omitted == 'k_add' else k_add}, sluträknade = {k_end}\n"
            f"- Suturnålar: start = {n_start}, tillagda = {n_add}, sluträknade = {'ej räknat' if omitted == 'n_end' else n_end}\n\n"
            + COUNT_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"differens_totalt": diff, "beslut": decision}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2231", "isced_f": "0913", "task_catalogue_id": "2231-05",
             "persona_uuids": [nurse.uuid], "unanswerable": missing},
        )


def create():
    return OperationssjukskoterskaInstrumentRakning()
