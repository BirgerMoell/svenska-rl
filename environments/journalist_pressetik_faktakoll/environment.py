"""Pressetisk publiceringsbedömning (SSYK 2642, ISCED-F 0321).

Grounded in `task_catalogue` blueprint `2642-02` (Journalister m.fl., 116 SCB
personas: "Granska och verifiera källor samt tillämpa pressetiska regler inför
publicering") + `naiss-se/swedish-personas-v3`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret.personas import sample_persona

TOPICS = [
    "misstänkt upphandlingsfusk i kommunal förvaltning",
    "brister i arbetsmiljön vid ett regionalt vårdbolag",
    "otillåtna bisysslor inom en statlig myndighet",
    "ekonomiska oegentligheter i en lokal idrottsförening",
    "miljöutsläpp från en industrianläggning",
    "felaktiga utbetalningar i en kommunal stiftelse",
]

PRESS_RULES = """Redaktionella regler (Publicitetsreglerna):
1. `namnpublicering_tillaten` (bool):
   - `true` om ingen enskild person namnges i artikeln (`person_namngiven` = Nej).
   - Om en enskild person namnges (`person_namngiven` = Ja) krävs BÅDE att allmänintresset bedöms som `högt` OCH att dom/beslut vunnit laga kraft (`Ja`). Annars `false`.
2. `beslut` (sträng):
   - `"komplettera"` om antalet oberoende källor är färre än 2 ELLER om den kritiserade parten inte beretts möjlighet till genmäle (`Nej`).
   - Annars `"publicera"` om `namnpublicering_tillaten` är `true`.
   - Annars `"avidentifiera_och_publicera"` om `namnpublicering_tillaten` är `false`.
Returnera ett JSON-objekt med nycklarna `"beslut"` och `"namnpublicering_tillaten"`.
"""


class JournalistPressetikFaktakoll(TypedEnvironment):
    id = "journalist_pressetik_faktakoll"
    abstention = True

    def generate(self, rng):
        reporter = sample_persona(rng, split=self._split, ssyk_prefix=("264", "243"))
        topic = rng.choice(TOPICS)
        sources = rng.randint(1, 4)
        reply_offered = rng.choice([True, False])
        named = rng.choice([True, False])
        final_verdict = rng.choice([True, False])
        public_interest = rng.choice(["högt", "lågt"])

        name_ok = (not named) or (public_interest == "högt" and final_verdict)
        if sources < 2 or not reply_offered:
            decision = "komplettera"
        elif name_ok:
            decision = "publicera"
        else:
            decision = "avidentifiera_och_publicera"

        missing = rng.random() < 0.12
        omitted = rng.choice(["sources", "reply"]) if missing else None

        prompt = (
            f"Du arbetar som journalist och nyhetschef ({reporter.name}) i {reporter.kommun} ({reporter.lan}) "
            f"och gör en pressetisk granskning inför publicering av en artikel om {topic}.\n\n"
            f"- Antal verifierade oberoende källor: {'ej dokumenterat i faktakollen' if omitted == 'sources' else f'{sources} st'}\n"
            f"- Har kritiserad part beretts möjlighet till genmäle: {'uppgift saknas' if omitted == 'reply' else ('Ja' if reply_offered else 'Nej')}\n"
            f"- Enskild person namngiven i utkastet (`person_namngiven`): {'Ja' if named else 'Nej'}\n"
            f"- Bedömt allmänintresse: {public_interest}\n"
            f"- Har dom eller myndighetsbeslut vunnit laga kraft: {'Ja' if final_verdict else 'Nej'}\n\n"
            + PRESS_RULES
        )
        spec = (
            {"type": "abstain"}
            if missing
            else {"type": "mapping", "value": {"beslut": decision, "namnpublicering_tillaten": name_ok}}
        )
        return TypedTask(
            prompt, spec, "mapping",
            {"ssyk_code": "2642", "isced_f": "0321", "task_catalogue_id": "2642-02",
             "persona_uuids": [reporter.uuid], "unanswerable": missing},
        )


def create():
    return JournalistPressetikFaktakoll()
