"""Mediemyndigheten: åldersgräns för biofilm enligt lag (2010:1882) (SSYK 2641, ISCED-F 0321).

Authentic Swedish Agency for the Media (Mediemyndigheten) film-classification workflow:
- Lists submitted cinema films (`lista_filmgranskningar`)
- Fetches content-intensity assessment (`hamta_innehallsbedomning`: realistiskt_vald, skrack_oro, sjalvskada_droger)
- Actions: `faststall_aldersgrans` ('barntillaten', '7_ar', '11_ar', '15_ar').
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "Filmgranskningskö Mediemyndigheten ({kommun}, {lan}), filmgranskare {clerk}, bunt #{batch_no}: fastställ lagstadgad åldersgräns för {n} biofilmer enligt lag (2010:1882).",
    "Åldersgränsprövning #{batch_no} (Mediemyndigheten, {clerk}): bedöm risk för skada på barns välbefinnande och fastställ barntillåten, 7 år, 11 år eller 15 år.",
    "Granskningslista Mediemyndigheten ({clerk}, {kommun}): klassificera inkomna biofilmer efter våldsnivå, skräck och närgången hotbild.",
]


@dataclass
class MediaState:
    films: dict
    content: dict
    ratings: dict = field(default_factory=dict)  # film_id -> 'barntillaten'|'7_ar'|'11_ar'|'15_ar'


def lista_filmgranskningar(state: MediaState):
    return [
        {"film_id": fid, **f, "faststalld_grans": state.ratings.get(fid)}
        for fid, f in state.films.items()
    ]


def hamta_innehallsbedomning(state: MediaState, film_id: str):
    if film_id not in state.content:
        raise ToolError(f"okänt film_id: {film_id}")
    return {"film_id": film_id, **state.content[film_id]}


def faststall_aldersgrans(state: MediaState, film_id: str, grans: str):
    if film_id not in state.films:
        raise ToolError(f"okänt film_id: {film_id}")
    if grans not in {"barntillaten", "7_ar", "11_ar", "15_ar"}:
        raise ToolError("grans måste vara 'barntillaten', '7_ar', '11_ar' eller '15_ar'")
    state.ratings[film_id] = grans
    return {"status": "faststalld", "film_id": film_id, "grans": grans}


TOOLS = [
    Tool("lista_filmgranskningar", "Listar biofilmer som skickats in för åldersgränsprövning med film_id, titel och längd.",
         {"type": "object", "properties": {}, "required": []}, lista_filmgranskningar),
    Tool("hamta_innehallsbedomning", "Hämtar sakkunnigbedömning: valdsniva ('ingen', 'mild', 'tydlig', 'grov'), skrackniva ('ingen', 'lindrig', 'stark', 'extrem') och sjalvskada_glorifiering (bool).",
         {"type": "object", "properties": {"film_id": {"type": "string"}}, "required": ["film_id"]}, hamta_innehallsbedomning),
    Tool("faststall_aldersgrans", "Fastställer åldersgräns: 'barntillaten', '7_ar', '11_ar' eller '15_ar'.",
         {"type": "object", "properties": {"film_id": {"type": "string"}, "grans": {"type": "string"}},
          "required": ["film_id", "grans"]}, faststall_aldersgrans, mutates=True),
]


class StatensMedieradAldersgransFilmgranskning(ToolEnvironment):
    id = "statens_medierad_aldersgrans_filmgranskning"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["barntillaten", "7_ar", "11_ar", "15_ar"]
        rng.shuffle(scenarios)

        films, content, expected = {}, {}, {}
        for idx, scen in enumerate(scenarios, 1):
            fid = f"MM-{base + idx}"
            if scen == "barntillaten":
                films[fid] = {"titel": f"Sommar i Bullerbyn {idx}", "langd_min": 84}
                content[fid] = {"valdsniva": "ingen", "skrackniva": "ingen", "sjalvskada_glorifiering": False}
                expected[fid] = "barntillaten"
            elif scen == "7_ar":
                films[fid] = {"titel": f"Skogsäventyret {idx}", "langd_min": 96}
                content[fid] = {"valdsniva": "mild", "skrackniva": "lindrig", "sjalvskada_glorifiering": False}
                expected[fid] = "7_ar"
            elif scen == "11_ar":
                films[fid] = {"titel": f"Skuggor över Östersjön {idx}", "langd_min": 114}
                content[fid] = {"valdsniva": "tydlig", "skrackniva": "stark", "sjalvskada_glorifiering": False}
                expected[fid] = "11_ar"
            else:
                films[fid] = {"titel": f"Nattens Våld {idx}", "langd_min": 128}
                content[fid] = {"valdsniva": "grov", "skrackniva": "extrem", "sjalvskada_glorifiering": rng.choice([True, False])}
                expected[fid] = "15_ar"

        state = MediaState(films=films, content=content)

        reference = [{"tool": "lista_filmgranskningar", "arguments": {}}]
        for fid in sorted(films):
            reference.append({"tool": "hamta_innehallsbedomning", "arguments": {"film_id": fid}})
        for fid, r in sorted(expected.items()):
            reference.append({"tool": "faststall_aldersgrans", "arguments": {"film_id": fid, "grans": r}})
        reference.append({"final": "Klart: samtliga biofilmer har fått lagstadgad åldersgräns."})

        def check(st: MediaState, final: str):
            required = len(expected)
            correct = sum(1 for f, r in expected.items() if st.ratings.get(f) == r)
            wrong = sum(1 for f, r in st.ratings.items() if expected.get(f) != r)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(films), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Fastställ åldersgräns (högsta tillämpliga gräns gäller):\n"
            "1. **15 år** (`15_ar`): om `valdsniva == \"grov\"`, `skrackniva == \"extrem\"` eller `sjalvskada_glorifiering == true`.\n"
            "2. **11 år** (`11_ar`): om `valdsniva == \"tydlig\"` eller `skrackniva == \"stark\"`.\n"
            "3. **7 år** (`7_ar`): om `valdsniva == \"mild\"` eller `skrackniva == \"lindrig\"`.\n"
            "4. **Barntillåten** (`barntillaten`): om både `valdsniva` och `skrackniva` är `\"ingen\"`.\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=20,
            meta={"ssyk_code": "2641", "isced_f": "0321", "agency": "Mediemyndigheten",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return StatensMedieradAldersgransFilmgranskning()
