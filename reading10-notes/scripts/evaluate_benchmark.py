#!/usr/bin/env python3
"""Fair development comparison for structured notes; never estimates platform scores."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

from case_io import load_json, validate_result, write_json
from notes_pipeline import (anchor_index, card_field_items, iter_note_items, knowledge_term,
                            merge_knowledge, normalized_term, verify_loaded)

FIELD_NAMES = ("research_question", "data", "method", "findings", "limitations", "preconditions")


def field_item_counts(result: dict[str, Any]) -> list[int]:
    card = result.get("paper_card", {})
    return [len(card_field_items(card, field)) for field in FIELD_NAMES]


def numeric_ungrounded_rate(report: dict[str, Any]) -> float | None:
    tokens = report["numeric_and_caption_tokens"]
    checked = tokens["checked"]
    return tokens["ungrounded"] / checked if checked else None


def extended_delta(report: dict[str, Any]) -> dict[str, Any]:
    baseline_errors = len(report["baseline"]["note_verification_errors"])
    skill_errors = len(report["skill"]["note_verification_errors"])
    baseline_rate = numeric_ungrounded_rate(report["baseline"])
    skill_rate = numeric_ungrounded_rate(report["skill"])
    baseline_counts = report["baseline"]["field_item_counts"]
    skill_counts = report["skill"]["field_item_counts"]
    return {
        "note_verification_errors": skill_errors - baseline_errors,
        "numeric_ungrounded_rate": None if baseline_rate is None or skill_rate is None else skill_rate - baseline_rate,
        "numeric_ungrounded": report["skill"]["numeric_and_caption_tokens"]["ungrounded"] - report["baseline"]["numeric_and_caption_tokens"]["ungrounded"],
        "contract_valid": f"{str(report['baseline']['contract']['valid']).lower()} -> {str(report['skill']['contract']['valid']).lower()}",
        "field_item_counts": {
            "baseline": baseline_counts, "skill": skill_counts,
            "delta": [skill - baseline for baseline, skill in zip(baseline_counts, skill_counts)],
            "field_order": list(FIELD_NAMES),
        },
    }


def canon(text: Any) -> str:
    return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKC", str(text or "")).casefold(), flags=re.UNICODE)


def lcs_length(left: list[str], right: list[str]) -> int:
    row = [0] * (len(right) + 1)
    for a in left:
        previous = 0
        for j, b in enumerate(right, 1):
            saved = row[j]
            row[j] = previous + 1 if a == b else max(row[j], row[j - 1])
            previous = saved
    return row[-1]


def source_alignment(result: dict[str, Any], source_sections: list[dict[str, Any]]) -> dict[str, Any]:
    source_ids = [str(section.get("section_id")) for section in source_sections]
    source_titles = {str(section.get("section_id")): canon(section.get("title")) for section in source_sections}
    title_to_id = {title: section_id for section_id, title in source_titles.items() if title}
    observed = []
    unresolved = []
    for note in result.get("section_notes", []):
        if not isinstance(note, dict):
            continue
        section_id = str(note.get("section_id") or "")
        if section_id not in source_ids:
            section_id = title_to_id.get(canon(note.get("title")), "")
        if section_id:
            observed.append(section_id)
        else:
            unresolved.append(note.get("title") or note.get("section_id"))
    unique_observed = list(dict.fromkeys(observed))
    matched = [section_id for section_id in source_ids if section_id in set(unique_observed)]
    extra = [section_id for section_id in unique_observed if section_id not in source_ids]
    return {
        "source_sections": len(source_ids), "matched_sections": len(matched),
        "section_alignment_rate": len(matched) / len(source_ids) if source_ids else None,
        "observed_sequence": observed, "source_sequence": source_ids,
        "order_lcs": lcs_length(observed, source_ids),
        "order_consistency_rate": lcs_length(observed, source_ids) / len(source_ids) if source_ids else None,
        "duplicate_section_notes": len(observed) - len(unique_observed),
        "unresolved_note_titles": unresolved, "extra_section_ids": extra,
    }


def precondition_recall(result: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    candidate_blocks = {(anchor.get("artifact"), anchor.get("block_id"))
                        for item in candidates for anchor in item.get("anchors", []) if isinstance(anchor, dict)}
    card = result.get("paper_card", {})
    items = card_field_items(card, "preconditions")
    covered = set()
    for item in items:
        for raw in item.get("anchors", []):
            if isinstance(raw, dict):
                covered.add((raw.get("artifact"), raw.get("block_id")))
    # Batch responses may carry only anchor_id. Resolve it through the candidate
    # and full-anchor index supplied to the evaluator before calling this helper.
    overlap = candidate_blocks & covered
    return {"candidate_blocks": len(candidate_blocks), "covered_candidate_blocks": len(overlap),
            "block_level_candidate_recall": len(overlap) / len(candidate_blocks) if candidate_blocks else None,
            "note": "Anchor-block coverage is a deterministic proxy, not proof that the condition was correctly paraphrased."}


def finding_precondition_linkage(result: dict[str, Any]) -> dict[str, Any]:
    card = result.get("paper_card", {})
    findings = card_field_items(card, "findings")
    finding_ids = {str(item.get("id")) for item in findings if item.get("id")}
    linked = set()
    for item in card_field_items(card, "preconditions"):
        applies_to = item.get("applies_to", "")
        values = applies_to if isinstance(applies_to, list) else [str(applies_to)]
        for value in values:
            for match in re.finditer(r"finding[_\s-]?\d+", str(value), re.I):
                normalized = re.sub(r"[\s-]+", "_", match.group(0)).lower()
                linked.update(fid for fid in finding_ids if fid.lower() == normalized)
    return {
        "findings": len(finding_ids),
        "findings_with_explicit_precondition": len(linked),
        "rate": len(linked) / len(finding_ids) if finding_ids else None,
        "unlinked_finding_ids": sorted(finding_ids - linked),
        "note": "Measures explicit finding-to-condition linkage, not semantic condition recall; block-level candidate coverage remains a separate proxy.",
    }


def acronym_pairing_audit(result: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Internal candidate audit only; not a comparative effectiveness metric."""
    items = result.get("knowledge_points", [])
    successes = 0
    for candidate in candidates:
        full = normalized_term(candidate.get("term"))
        abbr = normalized_term((candidate.get("aliases") or [""])[0])
        found = False
        for item in items:
            values = {normalized_term(knowledge_term(item))} | {normalized_term(a) for a in item.get("aliases", [])}
            full_match = any(value == full or value.endswith(full) for value in values)
            if full_match and abbr in values:
                found = True
                break
        successes += int(found)
    return {"candidate_pairs": len(candidates), "paired_in_notes": successes,
            "note": "Audit counts are descriptive only and are excluded from delta metrics; candidate counts are too small for comparative inference."}


def runtime_record(database: Path, session_id: str) -> dict[str, Any]:
    con = sqlite3.connect("file:" + database.resolve().as_posix() + "?mode=ro", uri=True)
    try:
        row = con.execute("SELECT created_at,updated_at FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise ValueError(f"Session not found: {session_id}")
        created, updated = row
        calls = con.execute("SELECT count(*) FROM events WHERE session_id=? AND type='model/call-end'", (session_id,)).fetchone()[0]
        return {"session_id": session_id, "elapsed_s": round((updated-created)/1000, 3),
                "model_call_end_events": calls, "within_900_s": (updated-created)/1000 <= 900,
                "within_64_calls": calls <= 64}
    finally:
        con.close()


def normalized_precondition_anchors(candidates: list[dict[str, Any]], anchors: list[dict[str, Any]], result: dict[str, Any]) -> None:
    index = anchor_index(anchors)
    card = result.get("paper_card", {})
    items = card_field_items(card, "preconditions")
    for item in items:
        resolved = []
        for raw in item.get("anchors", []):
            if not isinstance(raw, dict):
                resolved.append(raw); continue
            matches = index.get((raw.get("artifact"), raw.get("anchor_id")), [])
            if len(matches) == 1:
                merged = dict(matches[0]); merged.update(raw); resolved.append(merged)
            else:
                resolved.append(raw)
        item["anchors"] = resolved


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    case = load_json(args.case)
    source_sections = load_json(args.source_sections)["sections"]
    anchors = load_json(args.anchors)["anchors"]
    original_plan = load_json(args.plan)
    candidates = load_json(args.precondition_candidates)["items"]
    acronym_candidates = load_json(args.knowledge_candidates)["items"]
    report = {
        "experiment": "Development-only controlled note comparison; not a platform benchmark, formal case, or prepared answer.",
        "case_id": case.get("case_id"),
        "fairness": {"same_case": str(Path(args.case).resolve()), "same_source_sections": str(Path(args.source_sections).resolve()),
                     "same_parser_anchors": str(Path(args.anchors).resolve()), "same_budget_plan": str(Path(args.plan).resolve()),
                     "model_request_limit": args.model_request_limit, "time_budget_seconds": args.time_budget_seconds,
                     "isolation_required": "Baseline must not read Skill instructions or outputs; Skill condition must not read baseline outputs."},
        "baseline": {}, "skill": {},
        "retired_comparative_metrics": [f"Abbreviation candidate pairing excluded: only {len(acronym_candidates)} deterministic candidate pairs; candidate audit is not a gold-standard effectiveness measure."],
    }
    # Claim checks do not need runtime response files. Source/batch coverage is
    # measured independently from the common plan and section order.
    silent_plan = dict(original_plan); silent_plan["selected_batch_ids"] = []
    for label, path in (("baseline", args.baseline), ("skill", args.skill)):
        result = load_json(path)
        normalized_precondition_anchors(candidates, anchors, result)
        verification, _ = verify_loaded(result, anchors, silent_plan, {"__batches__": {}})
        errors, warnings = validate_result(case, result)
        verification.pop("contract", None)
        report[label] = {
            "status": result.get("status"),
            "section_alignment": source_alignment(result, source_sections),
            "field_completeness": verification["field_completeness"],
            "field_completeness_rate": sum(bool(item["anchored"]) for item in verification["field_completeness"].values()) / 6,
            "field_item_counts": field_item_counts(result),
            "field_item_count_note": "Ordered as research_question/data/method/findings/limitations/preconditions; completeness only measures nonempty anchored fields, not content richness.",
            "precondition_items": len(card_field_items(result.get("paper_card", {}), "preconditions")),
            "precondition_coverage": precondition_recall(result, candidates),
            "finding_precondition_linkage": finding_precondition_linkage(result),
            "anchor_resolvability": verification["anchor_resolvability"],
            "anchor_granularity": verification["anchor_granularity"],
            "numeric_and_caption_tokens": verification["numeric_and_caption_tokens"],
            "knowledge_points": verification["knowledge_points"],
            "conflict_candidates_detected": len(result.get("conflicts", [])),
            "contract": {"valid": not errors, "errors": errors, "warnings": warnings},
            "note_verification_errors": verification["errors"],
        }
    report["delta_skill_minus_baseline"] = {}
    for metric in ("section_alignment_rate", "order_consistency_rate"):
        b = report["baseline"]["section_alignment"][metric]; s = report["skill"]["section_alignment"][metric]
        report["delta_skill_minus_baseline"][metric] = None if b is None or s is None else s - b
    for metric in ("field_completeness_rate", "precondition_items"):
        report["delta_skill_minus_baseline"][metric] = report["skill"][metric] - report["baseline"][metric]
    for metric, group in (("block_level_candidate_recall", "precondition_coverage"),
                          ("rate", "finding_precondition_linkage"),
                          ("rate", "anchor_resolvability")):
        b = report["baseline"][group][metric]; s = report["skill"][group][metric]
        report["delta_skill_minus_baseline"][group + "_" + metric] = None if b is None or s is None else s - b
    report["delta_skill_minus_baseline"].update(extended_delta(report))
    if args.database:
        report["runtime"] = {"baseline": runtime_record(Path(args.database), args.baseline_session_id),
                             "skill": runtime_record(Path(args.database), args.skill_session_id)}
        report["runtime"]["skill_minus_baseline_s"] = round(report["runtime"]["skill"]["elapsed_s"] - report["runtime"]["baseline"]["elapsed_s"], 3)
    report["adverse_and_unmeasured"] = [
        "No semantic/factual accuracy score is inferred from token and anchor checks; manual annotation remains necessary.",
        "No efficiency gain is claimed unless actual isolated runtime records are supplied; a slower Skill run must remain visible.",
        "Deterministic precondition candidates are not gold-standard annotations; block coverage and linkage are proxies. Acronym pairing is retired from comparative metrics.",
        "Development papers do not establish performance on platform fixed cases, scans, every discipline, or every language.",
    ]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True); parser.add_argument("--source-sections", required=True)
    parser.add_argument("--anchors", required=True); parser.add_argument("--plan", required=True)
    parser.add_argument("--precondition-candidates", required=True); parser.add_argument("--knowledge-candidates", required=True)
    parser.add_argument("--baseline", required=True); parser.add_argument("--skill", required=True)
    parser.add_argument("--output", required=True); parser.add_argument("--database")
    parser.add_argument("--baseline-session-id"); parser.add_argument("--skill-session-id")
    parser.add_argument("--model-request-limit", type=int, default=64); parser.add_argument("--time-budget-seconds", type=float, default=900.0)
    args = parser.parse_args()
    if args.database and not (args.baseline_session_id and args.skill_session_id):
        parser.error("Runtime extraction requires both comparison session IDs.")
    report = evaluate(args)
    write_json(args.output, report)
    print(json.dumps({"output": args.output, "delta": report["delta_skill_minus_baseline"],
                      "runtime": report.get("runtime")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
