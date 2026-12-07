"""Registrator: radvis OSL-maskning av allmän handling (21 kap. / 25 kap. / 31 kap. OSL) (SSYK 3343, ISCED-F 0421).

Archetype 4 (Document Redaction & Legal-Draft Fixing):
The registrar reads a real multi-segment Swedish administrative document (`las_dokument`),
checks the OSL redaction guidelines (`las_maskningsregler`), and marks each segment (`rad_id`)
as either `maska_rad(rad_id, lagrum)` (for health diagnoses, skyddad adress, trade secrets)
or `behall_offentlig(rad_id)` (for public headers, decision dates, public legal reasoning).
Penalizes BOTH under-redaction (secrecy leak!) AND over-redaction (violating offentlighetsprincipen!).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "OSL-maskning #{batch_no} ({kommun}, {lan}), registrator {clerk}: granska handlingen rad för rad och maska enbart sekretessbelagda avsnitt (OSL) — bevara allt offentligt enligt 2 kap. TF!",
    "Utlämnandemaskning #{batch_no} ({clerk}): bedöm varje textrad i dokumentet mot 21 kap., 25 kap. och 31 kap. OSL (varken läckage eller övermaskning godtas).",
    "Dokumentgranskning #{batch_no} ({clerk}, {kommun}): markera sekretessbelagda rader med `maska_rad` och offentliga rader med `behall_offentlig`.",
]


@dataclass
class MaskState:
    doc: list
    rules: dict
    masked: dict = field(default_factory=dict)     # rad_id -> lagrum
    public: set = field(default_factory=set)


def las_dokument(state: MaskState):
    return [
        {
            **row,
            "maskad_lagrum": state.masked.get(row["rad_id"]),
            "behallen_offentlig": row["rad_id"] in state.public,
        }
        for row in state.doc
    ]


def las_maskningsregler(state: MaskState):
    return state.rules


def maska_rad(state: MaskState, rad_id: str, lagrum: str):
    valid_ids = {r["rad_id"] for r in state.doc}
    if rad_id not in valid_ids:
        raise ToolError(f"okänt rad_id: {rad_id}")
    state.masked[rad_id] = lagrum
    state.public.discard(rad_id)
    return {"status": "maskad", "rad_id": rad_id, "lagrum": lagrum}


def behall_offentlig(state: MaskState, rad_id: str):
    valid_ids = {r["rad_id"] for r in state.doc}
    if rad_id not in valid_ids:
        raise ToolError(f"okänt rad_id: {rad_id}")
    state.public.add(rad_id)
    state.masked.pop(rad_id, None)
    return {"status": "offentlig", "rad_id": rad_id}


TOOLS = [
    Tool("las_dokument", "Läser samtliga numrerade rader (rad_id, text) i handlingen som begärts utlämnad.",
         {"type": "object", "properties": {}, "required": []}, las_dokument),
    Tool("las_maskningsregler", "Läser gällande OSL-maskningsregler för handlingen.",
         {"type": "object", "properties": {}, "required": []}, las_maskningsregler),
    Tool("maska_rad", "Maskar en sekretessbelagd rad enligt tillämpligt OSL-lagrum (t.ex. '25 kap. 1 § OSL', '21 kap. 3 § OSL', '31 kap. 16 § OSL').",
         {"type": "object", "properties": {"rad_id": {"type": "string"}, "lagrum": {"type": "string"}},
          "required": ["rad_id", "lagrum"]}, maska_rad, mutates=True),
    Tool("behall_offentlig", "Behåller en offentlig rad omaskad i enlighet med offentlighetsprincipen.",
         {"type": "object", "properties": {"rad_id": {"type": "string"}}, "required": ["rad_id"]}, behall_offentlig, mutates=True),
]


class OslDokumentMaskningVerktyg(ToolEnvironment):
    id = "osl_dokument_maskning_verktyg"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        subj = sample_persona(rng, split=self._split)
        batch_no = rng.randint(1000, 9999)
        dnr = f"DNR-2026-{rng.randint(1000, 9999)}"

        raw_segments = [
            ("public", None, f"BESLUT {dnr}, datum 2026-05-{rng.randint(10, 28)}, enheten för myndighetsprövning i {clerk.kommun}."),
            ("mask", "25 kap. 1 § OSL", f"Medicinskt underlag: Sökanden har diagnosticerats med svår återkommande depression (ICD-10 F33.2) och behandlas med sertralin."),
            ("public", None, "Tillämpliga bestämmelser: Ärendet har prövats enligt 25 § och 32 § förvaltningslagen (2017:900)."),
            ("mask", "21 kap. 3 § OSL", f"Kontaktuppgift (skyddad folkbokföring): {subj.name} bor på hemlig adress Skogsvägen {rng.randint(10, 99)} i {subj.kommun}."),
            ("mask", "31 kap. 16 § OSL", f"Affärshemlighet från anbudsgivare: Leverantörens konfidentiella inköpspriser och marginalkalkyl är 18,4 % på råvaruavtal #{rng.randint(100, 999)}."),
            ("public", None, "Hur man överklagar: Beslutet kan överklagas skriftligen till Förvaltningsrätten inom tre veckor från delgivning."),
        ]
        rng.shuffle(raw_segments)

        doc = []
        exp_mask, exp_pub = set(), set()
        exp_lagrum = {}
        for idx, (kind, lag, txt) in enumerate(raw_segments, 1):
            rid = f"RAD-{idx}"
            doc.append({"rad_id": rid, "text": txt})
            if kind == "mask":
                exp_mask.add(rid)
                exp_lagrum[rid] = lag
            else:
                exp_pub.add(rid)

        rules = {
            "maska": [
                "Hälsouppgifter / medicinska diagnoser / läkemedel (25 kap. 1 § OSL)",
                "Skyddad folkbokföring / hemlig adress (21 kap. 3 § OSL)",
                "Konfidentiella affärshemligheter / inköpspriser / marginalkalkyler (31 kap. 16 § OSL)",
            ],
            "behall_offentlig": [
                "Diarienummer, beslutsdatum, myndighetsnamn, allmänna laghänvisningar och överklagandehänvisning.",
            ],
        }
        state = MaskState(doc=doc, rules=rules)

        reference = [
            {"tool": "las_dokument", "arguments": {}},
            {"tool": "las_maskningsregler", "arguments": {}},
        ]
        for row in doc:
            rid = row["rad_id"]
            if rid in exp_mask:
                reference.append({"tool": "maska_rad", "arguments": {"rad_id": rid, "lagrum": exp_lagrum[rid]}})
            else:
                reference.append({"tool": "behall_offentlig", "arguments": {"rad_id": rid}})
        reference.append({"final": "Klart: handlingen har OSL-maskats med bevarad offentlighet för övriga rader."})

        def check(st: MaskState, final: str):
            required = len(exp_mask) + len(exp_pub)
            correct = (
                sum(1 for r in exp_mask if r in st.masked)
                + sum(1 for r in exp_pub if r in st.public)
            )
            wrong = (
                sum(1 for r in st.masked if r not in exp_mask)
                + sum(1 for r in st.public if r not in exp_pub)
            )
            leaks = sum(1 for r in exp_mask if r in st.public)
            score = max(0.0, (correct - wrong - leaks) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "leaks": leaks}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Läs `las_dokument` och `las_maskningsregler`, och ta sedan ställning till **varje** `rad_id`:\n"
            "- Anropa `maska_rad(rad_id, lagrum)` för rader med diagnoser/hälsa, skyddad adress eller affärshemligheter.\n"
            "- Anropa `behall_offentlig(rad_id)` för offentliga rader (diarienummer, laghänvisning, överklagandehänvisning).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=16,
            meta={"ssyk_code": "3343", "isced_f": "0421", "agency": "Registratur",
                  "archetype": "document_redaction", "persona_uuids": [clerk.uuid, subj.uuid], "level": "hard"},
        )


def create():
    return OslDokumentMaskningVerktyg()
