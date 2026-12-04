#!/usr/bin/env python3
"""Mine Swedish RL environment blueprints from naiss-se/swedish-personas-v3.

Reads `task_catalogue.parquet` (and optionally `personas_100k.parquet` for SCB workforce
prevalence weights), filters to computer-based and hybrid tasks, maps each SSYK occupation
to UNESCO ISCED-F 2013 + svenska-rl work areas + verifiable RL environment archetypes, and
writes:
  - catalogue/persona_blueprints.json
  - catalogue/persona_blueprints_summary.md
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]

# SSYK-2012 prefix (2-digit or 3-digit) -> (ISCED-F code, ISCED-F label, svenska-rl area, gap_bonus)
# gap_bonus = 1.3 for ISCED-F fields that are empty/sparse on practice.renaissancelabs.eu
SSYK_MAP: list[tuple[str, str, str, str, float]] = [
    # Healthcare & welfare (ISCED-F 09)
    ("221", "0912", "Medicine", "administration", 1.3),
    ("222", "0913", "Nursing and midwifery", "administration", 1.35),
    ("223", "0913", "Nursing and midwifery", "administration", 1.35),
    ("224", "0915", "Therapy and rehabilitation", "administration", 1.35),
    ("225", "0841", "Veterinary", "administration", 1.35),
    ("226", "0911", "Dental studies", "administration", 1.35),
    ("227", "0915", "Therapy and rehabilitation", "administration", 1.35),
    ("228", "0916", "Pharmacy", "administration", 1.35),
    ("321", "0914", "Medical diagnostic and treatment technology", "administration", 1.35),
    ("325", "0911", "Dental studies", "administration", 1.35),
    ("531", "0922", "Child care and youth services", "education", 1.35),
    ("532", "0921", "Care of the elderly and of disabled adults", "administration", 1.35),
    ("533", "0913", "Nursing and midwifery", "administration", 1.35),
    ("534", "0921", "Care of the elderly and of disabled adults", "administration", 1.35),
    ("266", "0923", "Social work and counselling", "administration", 1.35),
    # Education (ISCED-F 01)
    ("231", "0111", "Education science", "education", 1.35),
    ("232", "0114", "Teacher training with subject specialisation", "education", 1.35),
    ("233", "0114", "Teacher training with subject specialisation", "education", 1.35),
    ("234", "0113", "Teacher training without subject specialisation", "education", 1.35),
    ("235", "0111", "Education science", "education", 1.35),
    ("141", "0111", "Education science", "education", 1.3),
    # Law, public administration, social sciences (ISCED-F 03 / 042)
    ("261", "0421", "Law", "administration", 1.25),
    ("335", "0421", "Law", "administration", 1.3),
    ("334", "0415", "Secretarial and office work", "office", 1.15),
    ("242", "0413", "Management and administration", "administration", 1.15),
    ("262", "0322", "Library, information and archival studies", "documents", 1.3),
    ("263", "0311", "Economics", "research", 1.2),
    ("264", "0321", "Journalism and reporting", "marketing", 1.25),
    ("265", "0215", "Music and performing arts", "marketing", 1.2),
    # Finance, accounting, HR, sales, marketing (ISCED-F 041)
    ("241", "0411", "Accounting and taxation", "accounting", 1.1),
    ("331", "0412", "Finance, banking and insurance", "accounting", 1.15),
    ("431", "0411", "Accounting and taxation", "accounting", 1.15),
    ("243", "0414", "Marketing and advertising", "marketing", 1.15),
    ("332", "0416", "Wholesale and retail sales", "purchasing", 1.15),
    ("333", "0413", "Management and administration", "sales", 1.15),
    ("522", "0416", "Wholesale and retail sales", "commerce", 1.2),
    ("422", "0415", "Secretarial and office work", "support", 1.15),
    ("411", "0415", "Secretarial and office work", "office", 1.15),
    # Computing & IT (ISCED-F 06)
    ("251", "0613", "Software and applications development and analysis", "software", 0.9),
    ("351", "0612", "Database and network design and administration", "it", 0.95),
    ("352", "0612", "Database and network design and administration", "it", 1.0),
    ("133", "0613", "Software and applications development and analysis", "it", 0.95),
    # Science, engineering, architecture, construction (ISCED-F 05 / 07)
    ("211", "0533", "Physics", "analytics", 1.1),
    ("212", "0541", "Mathematics", "analytics", 1.05),
    ("213", "0511", "Biology", "research", 1.25),
    ("214", "0714", "Electronics and automation", "manufacturing", 1.15),
    ("216", "0731", "Architecture and town planning", "facilities", 1.3),
    ("311", "0715", "Mechanics and metal trades", "manufacturing", 1.2),
    ("312", "0721", "Food processing", "manufacturing", 1.25),
    ("313", "0713", "Electricity and energy", "manufacturing", 1.2),
    ("315", "1041", "Transport services", "logistics", 1.25),
    ("711", "0732", "Building and civil engineering", "facilities", 1.25),
    ("712", "0732", "Building and civil engineering", "facilities", 1.25),
    ("741", "0713", "Electricity and energy", "facilities", 1.25),
    # Agriculture, forestry, fishery (ISCED-F 08)
    ("611", "0811", "Crop and livestock production", "manufacturing", 1.35),
    ("612", "0811", "Crop and livestock production", "manufacturing", 1.35),
    ("621", "0821", "Forestry", "logistics", 1.35),
    ("622", "0831", "Fisheries", "logistics", 1.35),
    # Logistics, transport, services, facilities (ISCED-F 10)
    ("432", "1041", "Transport services", "logistics", 1.25),
    ("832", "1041", "Transport services", "logistics", 1.25),
    ("833", "1041", "Transport services", "logistics", 1.25),
    ("834", "1041", "Transport services", "logistics", 1.25),
    ("512", "1013", "Hotel, restaurants and catering", "office", 1.25),
    ("513", "1013", "Hotel, restaurants and catering", "support", 1.25),
    ("515", "1011", "Domestic services", "facilities", 1.25),
    ("541", "1032", "Protection of persons and property", "security", 1.3),
    # Management (SSYK 1xx)
    ("121", "0413", "Management and administration", "hr", 1.15),
    ("122", "0414", "Marketing and advertising", "sales", 1.1),
    ("131", "0719", "Engineering and engineering trades", "manufacturing", 1.15),
    ("132", "1041", "Transport services", "logistics", 1.2),
    ("151", "0913", "Nursing and midwifery", "administration", 1.3),
    ("152", "0921", "Care of the elderly and of disabled adults", "administration", 1.3),
    ("153", "0923", "Social work and counselling", "administration", 1.3),
    ("154", "0413", "Management and administration", "administration", 1.2),
    ("161", "0412", "Finance, banking and insurance", "accounting", 1.15),
    ("171", "1013", "Hotel, restaurants and catering", "office", 1.2),
    ("172", "0416", "Wholesale and retail sales", "commerce", 1.15),
    ("173", "0732", "Building and civil engineering", "facilities", 1.2),
]

DEFAULT_BY_SSYK1 = {
    "0": ("1031", "Military and defence", "security", 1.2),
    "1": ("0413", "Management and administration", "projects", 1.1),
    "2": ("0413", "Management and administration", "research", 1.15),
    "3": ("0415", "Secretarial and office work", "office", 1.15),
    "4": ("0415", "Secretarial and office work", "office", 1.15),
    "5": ("1013", "Hotel, restaurants and catering", "support", 1.2),
    "6": ("0811", "Crop and livestock production", "logistics", 1.35),
    "7": ("0732", "Building and civil engineering", "facilities", 1.2),
    "8": ("0729", "Manufacturing and processing", "manufacturing", 1.2),
    "9": ("1011", "Domestic services", "facilities", 1.15),
}


def map_ssyk(code: str) -> tuple[str, str, str, float]:
    for prefix, isced_code, isced_name, area, bonus in SSYK_MAP:
        if code.startswith(prefix):
            return isced_code, isced_name, area, bonus
    return DEFAULT_BY_SSYK1.get(code[:1], ("0011", "Basic programmes and qualifications", "office", 1.0))


def classify_archetype(task: str, tools: list[str], output: str) -> tuple[str, str]:
    """Return (archetype, svrl_interaction) based on Swedish task description, tools, and output."""
    blob = f"{task} {' '.join(tools)} {output}".lower()

    # Editorial / contract-checked Swedish prose
    editorial_kw = (
        "korrekturläs", "språkgransk", "rediger", "klarspråk", "pressmeddeland", "nyhetsbrev",
        "marknadsföringstext", "copy", "sammanfatt", "protokoll", "remissvar", "beslutsmotivering",
        "informationsmaterial", "kommunikationsplan", "artik",
    )
    if any(k in blob for k in editorial_kw):
        return "editorial_contract", "typed_answer"

    # Persona-driven triage / intake / patient or citizen case assessment
    triage_kw = (
        "patient", "triag", "vårdplan", "journal", "cosmic", "takecare", "melior", "1177",
        "bistånd", "ekonomiskt bistånd", "försäkringskass", "handlägg", "ansökan", "utredning",
        "klient", "medborgar", "omsorg", "elevhäls",
    )
    if any(k in blob for k in triage_kw):
        if any(k in blob for k in ("registrer", "boka", "uppdater", "dokumenter", "journal", "system", "skicka")):
            return "persona_intake_triage", "tool_episode"
        return "persona_intake_triage", "typed_answer"

    # Multi-turn stateful tool workflows
    tool_kw = (
        "registrer", "bokför", "boka", "schemalägg", "uppdater", "diarieför", "beställ",
        "hanterar ärenden", "ärendehantering", "crm", "erp", "fortnox", "visma", "sap",
        "jira", "gitlab", "github", "service", "lager", "wms", "order", "fakturer",
        "behörighet", "konfigurer", "återställ", "deploy",
    )
    if any(k in blob for k in tool_kw):
        return "tool_workflow", "tool_episode"

    # Structured calculation / decision / compliance
    return "typed_calculation_decision", "typed_answer"


def slugify(text: str) -> str:
    tr = str.maketrans("åäöéèüÅÄÖÉÈÜ", "aaoeeuaaoeeu")
    s = text.translate(tr).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:48]


def load_persona_weights(personas_path: Path | None) -> tuple[Counter, dict[str, Counter]]:
    occ_counts: Counter = Counter()
    workplaces: dict[str, Counter] = defaultdict(Counter)
    if not personas_path or not personas_path.exists():
        return occ_counts, workplaces
    table = pq.read_table(personas_path, columns=["occupation_code", "workplace"])
    codes = table.column("occupation_code").to_pylist()
    wps = table.column("workplace").to_pylist()
    for code, wp in zip(codes, wps):
        if code:
            occ_counts[str(code)] += 1
            if wp:
                workplaces[str(code)][str(wp)] += 1
    return occ_counts, workplaces


def mine_blueprints(catalogue_path: Path, personas_path: Path | None = None) -> list[dict]:
    rows = pq.read_table(catalogue_path).to_pylist()
    occ_counts, workplaces = load_persona_weights(personas_path)
    total_personas = sum(occ_counts.values()) or 1

    blueprints = []
    for row in rows:
        cb = row.get("computer_based", "nej")
        if cb not in ("helt", "delvis"):
            continue
        code = str(row["occupation_code"])
        isced_code, isced_name, area, gap_bonus = map_ssyk(code)
        tools = list(row.get("tools") or [])
        archetype, interaction = classify_archetype(row["task"], tools, row.get("output") or "")
        cb_weight = 1.0 if cb == "helt" else 0.65
        persona_count = occ_counts.get(code, 0)
        # Log-smoothed SCB prevalence so major Swedish occupations surface without drowning niche gaps
        scb_weight = 1.0 + (persona_count / total_personas) * 100.0
        priority = round(cb_weight * gap_bonus * scb_weight, 4)
        top_workplaces = [wp for wp, _ in workplaces.get(code, Counter()).most_common(3)]
        env_slug = f"ssyk{code}_{slugify(row.get('output') or row['task'][:36])}"

        blueprints.append({
            "task_id": row["task_id"],
            "suggested_env_id": env_slug,
            "ssyk_code": code,
            "occupation": row["occupation"],
            "computer_based": cb,
            "task_sv": row["task"],
            "tools": tools,
            "expected_output": row.get("output") or "",
            "isced_f_code": isced_code,
            "isced_f_name": isced_name,
            "svrl_area": area,
            "archetype": archetype,
            "interaction": interaction,
            "scb_persona_count": persona_count,
            "sample_workplaces": top_workplaces,
            "priority_score": priority,
        })

    blueprints.sort(key=lambda b: (-b["priority_score"], b["task_id"]))
    return blueprints


def write_summary(blueprints: list[dict], out_md: Path) -> None:
    by_archetype = Counter(b["archetype"] for b in blueprints)
    by_isced = Counter(f"{b['isced_f_code']} {b['isced_f_name']}" for b in blueprints)
    by_cb = Counter(b["computer_based"] for b in blueprints)

    lines = [
        "# Svenska RL — Persona-Grounded Environment Blueprints",
        "",
        f"Mined **{len(blueprints)}** verifiable candidate environments from `naiss-se/swedish-personas-v3` (`task_catalogue`).",
        "",
        "## Breakdown by Computer-Based Mode",
        *[f"- `{k}`: {v}" for k, v in by_cb.most_common()],
        "",
        "## Breakdown by Verifiable Archetype",
        *[f"- `{k}`: {v}" for k, v in by_archetype.most_common()],
        "",
        "## Top 15 UNESCO ISCED-F Fields Covered",
        "| ISCED-F Field | Candidate Blueprints |",
        "|---|---:|",
        *[f"| {k} | {v} |" for k, v in by_isced.most_common(15)],
        "",
        "## Top 25 Priority Blueprints (SCB Workforce × ISCED-F Gap × Computer-Based)",
        "| Rank | Task ID | SSYK | Occupation | ISCED-F | Archetype | SCB Personas | Task |",
        "|---:|---|---|---|---|---|---:|---|",
    ]
    for i, b in enumerate(blueprints[:25], 1):
        lines.append(
            f"| {i} | `{b['task_id']}` | `{b['ssyk_code']}` | {b['occupation']} | "
            f"`{b['isced_f_code']}` | `{b['archetype']}` | {b['scb_persona_count']} | {b['task_sv']} |"
        )
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mine Swedish RL blueprints from swedish-personas-v3")
    parser.add_argument("--catalogue", default=str(ROOT / "data/personas_raw/data/task_catalogue.parquet"))
    parser.add_argument("--personas", default=str(ROOT / "data/personas_raw/data/personas_100k.parquet"))
    parser.add_argument("--out-json", default=str(ROOT / "catalogue/persona_blueprints.json"))
    parser.add_argument("--out-md", default=str(ROOT / "catalogue/persona_blueprints_summary.md"))
    args = parser.parse_args()

    personas_path = Path(args.personas) if args.personas else None
    blueprints = mine_blueprints(Path(args.catalogue), personas_path)
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(blueprints, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_summary(blueprints, Path(args.out_md))
    print(json.dumps({
        "blueprints": len(blueprints),
        "out_json": str(out_json),
        "out_md": str(args.out_md),
        "archetypes": dict(Counter(b["archetype"] for b in blueprints)),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
