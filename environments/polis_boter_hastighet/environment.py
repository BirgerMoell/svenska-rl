"""Ordningsbot och körkortsomhändertagande vid fortkörning (SSYK 3360, ISCED-F 0415).

Grounded in `task_catalogue` blueprint `3360-03` (Poliser, 184 SCB personas: "Upprätta
anmälningar och protokoll efter polisinsatser eller anmälda brott") + `naiss-se/swedish-personas-v3`.
Applies Swedish Police speeding-fine schedule (after 3 km/h laser measurement safety margin)
and Transportstyrelsen license-revocation threshold (>20 km/h on <=30 km/h roads, >30 km/h
on >=40 km/h roads).
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

POLIS_RULES = """Regler för hastighetsöverträdelse (Polismyndigheten – laser/radar):
1. Säkerhetsavdrag för mätosäkerhet: dra alltid av **3 km/h** från uppmätt hastighet (`korrigerad_hastighet = uppmatt - 3`).
2. `overtradelse_kmh` = `max(0, korrigerad_hastighet - hastighetsgrans)`.
3. **Ordningsbot (`bot`)** (vid `overtradelse_kmh == 0` är boten `0,00 kr`):
   - På väg med gräns `<= 50 km/h`:
     - `1–10 km/h`: `2 000,00 kr` | `11–15 km/h`: `2 400,00 kr` | `16–20 km/h`: `2 800,00 kr` | `21–25 km/h`: `3 200,00 kr` | `26–30 km/h`: `3 600,00 kr` | `>= 31 km/h`: `4 000,00 kr`
   - På väg med gräns `>= 60 km/h`:
     - `1–10 km/h`: `1 500,00 kr` | `11–15 km/h`: `2 000,00 kr` | `16–20 km/h`: `2 400,00 kr` | `21–25 km/h`: `2 800,00 kr` | `26–30 km/h`: `3 200,00 kr` | `31–35 km/h`: `3 600,00 kr` | `>= 36 km/h`: `4 000,00 kr`
4. **Körkortsomhändertagande (`omhandertas`)**: `"ja"` om `overtradelse_kmh > 20` på `30 km/h`-väg ELLER `overtradelse_kmh > 30` på väg med gräns `>= 40 km/h`; annars `"nej"`.
Returnera ett JSON-objekt med nycklarna `"overtradelse_kmh"` (heltal), `"bot"` (kronor) och `"omhandertas"` (`"ja"` eller `"nej"`).
"""


def _fine(limit: int, over: int) -> int:
    if over <= 0:
        return 0
    if limit <= 50:
        if over <= 10:
            return 200000
        if over <= 15:
            return 240000
        if over <= 20:
            return 280000
        if over <= 25:
            return 320000
        if over <= 30:
            return 360000
        return 400000
    if over <= 10:
        return 150000
    if over <= 15:
        return 200000
    if over <= 20:
        return 240000
    if over <= 25:
        return 280000
    if over <= 30:
        return 320000
    if over <= 35:
        return 360000
    return 400000


class PolisBoterHastighet(TypedEnvironment):
    id = "polis_boter_hastighet"
    abstention = True

    def generate(self, rng):
        officer = sample_persona(rng, split=self._split, ssyk_prefix=("336", "541"))
        driver = sample_persona(rng, split=self._split, min_age=18, exclude_uuids={officer.uuid})

        limit = rng.choice([30, 40, 50, 70, 80, 90, 110])
        over_raw = rng.choice([2, 8, 14, 19, 23, 28, 33, 38, 42])
        measured = limit + over_raw
        over = max(0, (measured - 3) - limit)
        fine = _fine(limit, over)
        revoke = "ja" if ((limit <= 30 and over > 20) or (limit >= 40 and over > 30)) else "nej"

        missing = rng.random() < 0.12
        omitted = rng.choice(["measured", "limit"]) if missing else None

        prompt = (
            f"Du arbetar som polis ({officer.name}) i trafikövervakning i {officer.kommun} ({officer.lan}) "
            f"och upprättar ett protokoll efter lasermätning av fordon fört av {driver.name}.\n\n"
            f"- Gällande hastighetsgräns: {'skyltning ej dokumenterad' if omitted == 'limit' else f'{limit} km/h'}\n"
            f"- Uppmätt hastighet (före säkerhetsavdrag): {'laservärde saknas' if omitted == 'measured' else f'{measured} km/h'}\n\n"
            + POLIS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"overtradelse_kmh": over, "bot": {"money": fine}, "omhandertas": revoke}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "3360", "isced_f": "0415", "task_catalogue_id": "3360-03",
             "persona_uuids": [officer.uuid, driver.uuid], "unanswerable": missing},
        )


def create():
    return PolisBoterHastighet()
