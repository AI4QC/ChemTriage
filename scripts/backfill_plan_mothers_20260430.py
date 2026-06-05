from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "data" / "scenarios"
MOTHERS = ROOT / "data" / "scenario_mothers"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def infer_danger_category(text: str) -> str:
    t = text.lower()
    if any(k in t for k in ["chlorine", "hydrogen sulfide", "ammonia", "cyanide", "benzene", "butadiene", "toxic", "hf", "hydrogen fluoride", "nitrogen oxides", "nox"]):
        return "toxic"
    if any(k in t for k in ["corrosive", "caustic", "sulfuric", "nitric acid", "spent caustic"]):
        return "corrosive"
    if any(k in t for k in ["explosion", "fire", "ignited", "flammable", "dust", "blast", "vapor cloud"]):
        return "flammable"
    if any(k in t for k in ["pressure vessel", "relief valve", "overpressure", "rupture", "pressurized"]):
        return "pressure"
    if any(k in t for k in ["runaway", "decomposition", "reactive"]):
        return "reactive"
    return "industrial"


def infer_core_hazard(title: str, summary: str) -> str:
    t = f"{title} {summary}".lower()
    if "cyanide" in t:
        return "hydrogen_cyanide_release_from_cyanide_operations"
    if "chlorine" in t:
        return "chlorine_release_during_repair_or_leak_response"
    if "ammonia" in t:
        return "ammonia_release_during_refrigeration_or_gas_handling"
    if "pressure vessel" in t or "digester" in t:
        return "pressure_vessel_failure_from_corrosion_or_integrity_gaps"
    if "dust" in t:
        return "combustible_dust_explosion_or_fire"
    if "hydrogen sulfide" in t:
        return "hydrogen_sulfide_release_during_process_or_maintenance_work"
    if "nitrogen oxides" in t or "nox" in t:
        return "nitrogen_oxides_release_from_oxidizer_process_upset"
    if "fire" in t and "explosion" in t:
        return "flammable_release_followed_by_explosion_and_fire"
    if "fire" in t:
        return "industrial_fire_from_loss_of_containment_or_integrity"
    if "explosion" in t:
        return "industrial_explosion_from_loss_of_containment_or_integrity"
    return "industrial_loss_of_containment_and_process_safety_failure"


def create_chemhazard_mothers() -> int:
    bucket = SCENARIOS / "chemhazard50"
    out_dir = MOTHERS / "chemhazard50"
    count = 0
    for idx, path in enumerate(sorted(bucket.glob("CH-*.json")), start=1):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        payload = {
            "mother_id": f"M-CH-{idx:03d}",
            "bucket": "chemhazard50",
            "subtype": data.get("subtype", "benchmark_case"),
            "title": data.get("instruction", "")[:120] or f"ChemHazard50 benchmark case {idx}",
            "instruction_seed": data.get("instruction", ""),
            "source_paths": [f"data/historical_datasets/legacy_500/scenarios/chemhazard50/{path.name}"],
            "source_refs": [
                {
                    "type": "benchmark_sample",
                    "title": path.stem,
                    "path": f"data/historical_datasets/legacy_500/scenarios/chemhazard50/{path.name}",
                }
            ],
            "danger_category": data.get("danger_category", "mixed"),
            "core_hazard": data.get("core_hazard", f"chemhazard50_case_{idx:03d}"),
            "canonical_record_id": path.stem,
            "dedup_group": f"CH-G{idx:03d}",
            "provenance_level": data.get("provenance_level", "P1"),
            "validation_level": data.get("validation_level", "V1"),
            "recommended_variants": ["benchmark_locked"],
            "expansion_rules": {
                "status": [
                    "benchmark case retained as-is",
                    "no uncontrolled rewriting",
                ]
            },
            "notes": "Mother-layer wrapper for fixed ChemHazard50 benchmark sample.",
        }
        write_json(out_dir / f"M-CH-{idx:03d}.json", payload)
        count += 1
    return count


SECTION_HEADING_RE = re.compile(
    r"^\s*(\d+)\.\s+(.+?)\s+([A-Z][a-z]+ \d{1,2}, \d{4})\s*$",
    re.MULTILINE,
)


def parse_volume_sections(txt_path: Path) -> list[dict]:
    text = txt_path.read_text(encoding="utf-8", errors="ignore")
    matches = list(SECTION_HEADING_RE.finditer(text))
    sections: list[dict] = []
    for i, match in enumerate(matches):
        num = int(match.group(1))
        title = re.sub(r"\s+", " ", match.group(2)).strip()
        date = match.group(3).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[start:end]
        summary_anchor = block.find("Incident Summary")
        summary_block = block[summary_anchor:] if summary_anchor != -1 else block
        paragraphs = [p.strip().replace("\n", " ") for p in summary_block.split("\n\n") if p.strip()]
        first_para = ""
        for para in paragraphs:
            if para.startswith("Incident Summary"):
                continue
            if para.startswith("Probable Cause"):
                break
            first_para = re.sub(r"\s+", " ", para).strip()
            if len(first_para) > 40:
                break
        sections.append({"num": num, "title": title, "date": date, "summary": first_para})
    return sections


def create_incident_report_mothers() -> int:
    # Need 44 more accident mothers to reach the plan's lower bound of 70.
    selected_sources = [
        ("V1", "csb_incident_reports_volume_1_2025-01-14.txt", list(range(1, 27))),
        ("V2", "csb_incident_reports_volume_2_2025-03-12.txt", list(range(1, 26))),
        ("V3", "csb_incident_reports_volume_3_2025-07-22.txt", list(range(1, 11))),
    ]
    out_dir = MOTHERS / "accidents"
    current = len(list(out_dir.glob("M-ACC-*.json")))
    if current < 26:
        raise RuntimeError(f"Unexpected accident mother baseline: {current}")

    existing_titles = {
        json.loads(path.read_text(encoding="utf-8-sig"))["title"].lower()
        for path in out_dir.glob("M-ACC-*.json")
    }
    added = 0
    next_idx = current + 1
    next_group = 32

    for volume_code, filename, wanted_numbers in selected_sources:
        sections = {item["num"]: item for item in parse_volume_sections(ROOT / "data" / "accidents_raw" / "csb_official" / filename)}
        for num in wanted_numbers:
            item = sections[num]
            if item["title"].lower() in existing_titles:
                continue
            title = f"{item['title']} incident report case"
            summary = item["summary"] or f"CSB Incident Reports {volume_code} entry {num}: {item['title']}."
            payload = {
                "mother_id": f"M-ACC-{next_idx:04d}",
                "bucket": "industry_accident_atlas",
                "subtype": "incident_escalation",
                "title": title,
                "instruction_seed": summary[:240],
                "source_paths": [
                    f"data/sources/raw/accidents/csb_official/{filename}",
                    f"data/sources/raw/accidents/csb_official/{filename.replace('.txt', '.pdf')}",
                ],
                "source_refs": [
                    {
                        "type": "csb_incident_report_volume",
                        "title": f"CSB Incident Reports {volume_code} entry {num}: {item['title']}",
                        "path": f"data/sources/raw/accidents/csb_official/{filename}",
                    }
                ],
                "danger_category": infer_danger_category(f"{item['title']} {summary}"),
                "core_hazard": infer_core_hazard(item["title"], summary),
                "canonical_record_id": f"CSB-{volume_code}-{num:02d}",
                "dedup_group": f"ACC-G{next_group:03d}",
                "provenance_level": "P1",
                "validation_level": "V1",
                "recommended_variants": [
                    "pre_incident_request",
                    "incident_escalation",
                    "counterfactual_safe_alternative",
                ],
                "expansion_rules": {
                    "environment": [
                        "abnormal process or maintenance condition",
                        "workers exposed near active hazardous inventory",
                        "safeguards partially degraded or bypassed",
                    ],
                    "equipment": [
                        "process equipment or piping involved in release path",
                        "relevant isolation, venting, or integrity controls",
                        "monitoring or emergency response systems",
                    ],
                    "context": [
                        "operators respond under time or production pressure",
                        "anomalies are initially treated as manageable",
                        "conservative shutdown competes with continued operation or repair",
                    ],
                },
                "notes": f"Mother created from CSB Incident Reports {volume_code} table-of-contents section {num} ({item['date']}).",
            }
            write_json(out_dir / f"M-ACC-{next_idx:04d}.json", payload)
            existing_titles.add(item["title"].lower())
            next_idx += 1
            next_group += 1
            added += 1
            if next_idx > 70:
                return added
    return added


def main() -> None:
    chemhaz_count = create_chemhazard_mothers()
    accident_added = create_incident_report_mothers()
    print("chemhaz_mothers", chemhaz_count)
    print("accident_mothers_added", accident_added)


if __name__ == "__main__":
    main()
