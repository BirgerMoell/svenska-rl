"""Klarspråksgranskning och faktakontroll av svensk myndighetstext (SSYK 2432, ISCED-F 0232).

Editorial-contract environment inspired by `RenaissanceLabsEU/practice` (`swedish-rewriting`,
`swedish-proofreading`) and grounded in `naiss-se/swedish-personas-v3`.
Given a draft Swedish municipal notice containing bureaucratic/archaic expressions (`kanslisvenska`)
and a factual brief, the agent must:
1. Identify the exact bureaucratic expressions to replace using the official stylebook.
2. Detect any factual discrepancy (wrong deadline, wrong amount, or wrong municipality) vs. the brief.
Returns a deterministic JSON mapping verified without an LLM judge; ~12% omit the factual brief
-> `INFORMATION SAKNAS`.
"""
from __future__ import annotations

from svrl.contract import TypedEnvironment, TypedTask
from svrl.kontoret import fmt
from svrl.kontoret.personas import sample_persona

# Official Swedish Språkrådet / Svarta listan inspired stylebook pairs (bureaucratic -> klarspråk)
STYLEBOOK = [
    ("ehuru", "trots att"),
    ("varigenom", "vilket gör att"),
    ("erhålla", "få"),
    ("inkomma med", "skicka in"),
    ("beakta", "ta hänsyn till"),
    ("anmoda", "be"),
    ("föranleda", "leda till"),
    ("vidtaga åtgärder", "agera"),
    ("i enlighet med", "enligt"),
    ("med anledning av", "på grund av"),
    ("åligga", "vara skyldig att"),
    ("tillställa", "skicka till"),
]


class KlarsprakRedigering(TypedEnvironment):
    id = "klarsprak_redigering"
    abstention = True

    def generate(self, rng):
        author = sample_persona(rng, split=self._split, ssyk_prefix=("243", "242", "334"))
        citizen = sample_persona(rng, split=self._split, exclude_uuids={author.uuid})

        chosen = rng.sample(STYLEBOOK, k=rng.randint(3, 5))
        # Build a realistic Swedish municipal notice using the chosen bureaucratic phrases
        correct_amount = rng.randint(4, 35) * 25000  # 1 000 - 8 750 kr
        correct_days = rng.choice([10, 14, 21, 30])
        correct_kommun = citizen.kommun

        # Introduce 0 or 1 factual error in the draft vs. the authoritative brief
        error_kind = rng.choice(["none", "amount", "days", "kommun"])
        draft_amount = correct_amount + rng.choice([25000, 50000]) if error_kind == "amount" else correct_amount
        draft_days = correct_days + rng.choice([5, 7]) if error_kind == "days" else correct_days
        other_kommun = sample_persona(rng, split=self._split, exclude_uuids={author.uuid, citizen.uuid}).kommun
        while other_kommun == correct_kommun:
            other_kommun = "Uppsala" if correct_kommun != "Uppsala" else "Malmö"
        draft_kommun = other_kommun if error_kind == "kommun" else correct_kommun

        sentences = [
            f"Meddelande från {draft_kommun} kommun till {citizen.name}.",
            f"Beslutet avser en avgift om {fmt.money(draft_amount)} med svarstid {draft_days} dagar.",
        ]
        # Embed each bureaucratic phrase naturally in a sentence
        templates = [
            "Sökanden ska {old} kompletterande handlingar inom angiven tid.",
            "Myndigheten kommer att {old} nya uppgifter innan ärendet avslutas.",
            "Beslutet fattas {old} kommunens gällande riktlinjer.",
            "Utredningen kan {old} en ändrad bedömning av ärendet.",
            "Vi vill {old} dig att kontrollera uppgifterna noggrant.",
            "Du kan {old} ytterligare information via kommunens e-tjänst.",
        ]
        rng.shuffle(templates)
        for (old, _new), tmpl in zip(chosen, templates):
            sentences.append(tmpl.format(old=old))

        missing_brief = rng.random() < 0.12
        style_rows = "\n".join(f"- `{old}` → `{new}`" for old, new in sorted(STYLEBOOK))
        brief_section = (
            "Faktaunderlag saknas i ärendet (kan inte verifieras)."
            if missing_brief
            else (
                f"- Kommun: {correct_kommun}\n"
                f"- Korrekt avgift: {fmt.money(correct_amount)}\n"
                f"- Korrekt svarstid: {correct_days} dagar"
            )
        )

        prompt = (
            f"Du arbetar som kommunikatör ({author.name}) och språkgranskar ett utkast enligt Språklagens "
            "krav på klarspråk samt kontrollerar att fakta i utkastet stämmer med faktaunderlaget.\n\n"
            "**Faktaunderlag (styrande):**\n"
            f"{brief_section}\n\n"
            "**Utkast till meddelande:**\n"
            + " ".join(sentences)
            + "\n\n**Klarspråkslista (ersätt varje träff i utkastet exakt enligt listan):**\n"
            f"{style_rows}\n\n"
            "Uppgift: Returnera ett JSON-objekt med:\n"
            "- En nyckel för varje kanslisvenskt uttryck från listan som förekommer i utkastet, mappat till dess "
            "klarspråksersättning.\n"
            '- Nyckeln `"faktafel"`: `"inget"` om kommun, avgift och svarstid i utkastet stämmer exakt med '
            'faktaunderlaget; annars `"kommun"`, `"avgift"` eller `"svarstid"`.'
        )

        if missing_brief:
            spec = {"type": "abstain"}
        else:
            fakta_val = {"none": "inget", "amount": "avgift", "days": "svarstid", "kommun": "kommun"}[error_kind]
            mapping = {old: new for old, new in chosen}
            mapping["faktafel"] = fakta_val
            spec = {"type": "mapping", "value": mapping}

        return TypedTask(
            prompt,
            spec,
            "mapping",
            {
                "ssyk_code": "2432",
                "isced_f": "0232",
                "persona_uuids": [author.uuid, citizen.uuid],
                "replacements": len(chosen),
                "error_kind": error_kind,
                "unanswerable": missing_brief,
            },
        )


def create():
    return KlarsprakRedigering()
