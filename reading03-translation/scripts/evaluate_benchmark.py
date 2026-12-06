#!/usr/bin/env python3
"""Evaluate two real development outputs against common source and glossary rules."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from case_io import load_json, validate_result, write_json
from translation_pipeline import (
    CITATION_RE,
    DATE_RE,
    FIGURE_TABLE_RE,
    FORMULA_NUMBER_RE,
    NUMBER_RE,
    UNIT_RE,
    term_pattern,
)


def canonical(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "").replace("∗", "*")
    return "".join(char.lower() for char in normalized if char.isalnum())


def alignment_pair(item: dict[str, Any]) -> tuple[str, str]:
    return (str(item.get("src", item.get("source_text", ""))),
            str(item.get("tgt", item.get("translation", ""))))


def count_checks(segments: list[dict[str, Any]], pattern: re.Pattern[str]) -> tuple[int, int, int]:
    checked = preserved = suspicious = 0
    for segment in segments:
        expected = Counter(pattern.findall(segment.get("source_text", "")))
        observed = Counter(pattern.findall(segment.get("translation", "")))
        checked += sum(expected.values())
        preserved += sum(min(count, observed.get(token, 0)) for token, count in expected.items())
        suspicious += int(expected != observed)
    return checked, preserved, suspicious


def own_metrics(case: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    segments = result.get("segments", [])
    locked = case.get("locked_glossary", [])
    term_checked = term_consistent = 0
    for segment in segments:
        for term in locked:
            if term_pattern(term["source"]).search(segment.get("source_text", "")):
                term_checked += 1
                term_consistent += int(term["target"] in segment.get("translation", ""))
    alignment_verified = 0
    for segment in segments:
        pairs = segment.get("sentence_alignment", [])
        if pairs and canonical("".join(alignment_pair(pair)[0] for pair in pairs)) == canonical(segment.get("source_text", "")):
            alignment_verified += 1
    errors, warnings = validate_result(case, result)
    metrics: dict[str, Any] = {
        "status": result.get("status"),
        "segments": len(segments),
        "nonempty_translations": sum(bool(str(s.get("translation", "")).strip()) for s in segments),
        "source_characters": sum(len(s.get("source_text", "")) for s in segments),
        "target_characters": sum(len(s.get("translation", "")) for s in segments),
        "common_locked_terms": {"checked": term_checked, "consistent": term_consistent,
                                "rate": term_consistent / term_checked if term_checked else None},
        "sentence_source_coverage": {"checked": len(segments), "verified": alignment_verified,
                                     "rate": alignment_verified / len(segments) if segments else None},
        "contract": {"valid": not errors, "errors": errors, "warnings": warnings},
        "sources": len(result.get("sources", [])) if isinstance(result.get("sources"), list) else 0,
    }
    for name, pattern in (("numbers", NUMBER_RE), ("unit_expressions", UNIT_RE),
                          ("formula_ids", FORMULA_NUMBER_RE), ("dates", DATE_RE), ("figure_table_ids", FIGURE_TABLE_RE),
                          ("citation_marks", CITATION_RE)):
        checked, preserved, suspicious = count_checks(segments, pattern)
        metrics[name] = {"checked": checked, "preserved": preserved,
                         "rate": preserved / checked if checked else None, "suspicious_segments": suspicious}
    return metrics


def reference_coverage(reference: list[dict[str, Any]], candidate: list[dict[str, Any]]) -> dict[str, Any]:
    covered = translated = 0
    missing: list[str] = []
    untranslated: list[str] = []
    ambiguous: list[str] = []
    for ref in reference:
        ref_text = canonical(ref.get("source_text", ""))
        same_page = [item for item in candidate if item.get("page") == ref.get("page")]
        match = next((item for item in same_page if ref_text and ref_text in canonical(item.get("source_text", ""))), None)
        if match is None:
            joined = canonical(" ".join(item.get("source_text", "") for item in same_page))
            if ref_text and ref_text in joined:
                covered += 1
                ambiguous.append(ref["seg_id"])
                page_translated = bool(same_page) and all(str(item.get("translation", "")).strip()
                                                         and not str(item.get("translation", "")).startswith("[UNTRANSLATED:")
                                                         for item in same_page)
                if page_translated:
                    translated += 1
                else:
                    untranslated.append(ref["seg_id"])
            else:
                missing.append(ref["seg_id"])
            continue
        covered += 1
        if str(match.get("translation", "")).strip() and not str(match.get("translation", "")).startswith("[UNTRANSLATED:"):
            translated += 1
        else:
            untranslated.append(ref["seg_id"])
    total = len(reference)
    return {"reference_segments": total, "covered": covered, "translated": translated,
            "coverage_rate": covered / total if total else None,
            "translation_coverage_rate": translated / total if total else None,
            "missing_seg_ids": missing, "untranslated_seg_ids": untranslated,
            "page_level_fallback_seg_ids": ambiguous}


def mapped_target(reference_segment: dict[str, Any], candidates: list[dict[str, Any]]) -> tuple[str, str]:
    ref_text = canonical(reference_segment.get("source_text", ""))
    same_page = [item for item in candidates if item.get("page") == reference_segment.get("page")]
    match = next((item for item in same_page if ref_text and ref_text in canonical(item.get("source_text", ""))), None)
    if match is not None:
        return str(match.get("translation", "")), "segment"
    joined_source = canonical(" ".join(item.get("source_text", "") for item in same_page))
    if ref_text and ref_text in joined_source:
        return " ".join(str(item.get("translation", "")) for item in same_page), "page_fallback"
    return "", "unmatched"


def mapped_term_metrics(reference: list[dict[str, Any]], candidates: list[dict[str, Any]],
                        glossary: list[dict[str, Any]]) -> dict[str, Any]:
    checked = consistent = 0
    fallback_segments = 0
    violations: list[dict[str, Any]] = []
    for ref in reference:
        target, mapping = mapped_target(ref, candidates)
        fallback_segments += int(mapping == "page_fallback")
        for term in glossary:
            hits = len(term_pattern(term["source"]).findall(ref.get("source_text", "")))
            if not hits:
                continue
            checked += hits
            observed = target.count(term["target"])
            preserved = min(hits, observed)
            consistent += preserved
            if preserved < hits:
                violations.append({"seg_id": ref["seg_id"], "source": term["source"], "expected_target": term["target"],
                                   "source_occurrences": hits, "matched_target_occurrences": observed, "mapping": mapping})
    return {"distinct_locked_terms": len(glossary), "checked_occurrences": checked, "consistent_occurrences": consistent,
            "rate": consistent / checked if checked else None, "page_fallback_segments": fallback_segments,
            "violations": violations,
            "meaning": "Mechanical compliance with the Skill-locked target strings; not a synonym correctness judgment."}


def nested_model_names(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in {"model", "model_id", "model_name"} and isinstance(item, str):
                found.append(item)
            else:
                found.extend(nested_model_names(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(nested_model_names(item))
    return found


def runtime_records(database: Path, parent_session_id: str, session_labels: dict[str, str] | None = None) -> dict[str, Any]:
    connection = sqlite3.connect("file:" + str(database.resolve()) + "?mode=ro", uri=True)
    sessions = connection.execute(
        "SELECT id, created_at, updated_at FROM sessions WHERE parent_session_id=? ORDER BY created_at",
        (parent_session_id,),
    ).fetchall()
    parent_models: list[str] = []
    for (raw,) in connection.execute("SELECT data FROM events WHERE session_id=? AND type='model/selection'", (parent_session_id,)):
        parent_models.extend(nested_model_names(json.loads(raw)))
    records: dict[str, Any] = {}
    for session_id, created, updated in sessions:
        event = connection.execute(
            "SELECT data FROM events WHERE session_id=? AND type='user/message' ORDER BY seq LIMIT 1", (session_id,)
        ).fetchone()
        prompt = ""
        if event:
            outer = json.loads(event[0])
            payload = outer.get("data", outer)
            prompt = str(payload.get("content", "")) if isinstance(payload, dict) else str(payload)
        if session_labels:
            label = session_labels.get(session_id)
        else:
            label = "baseline" if "未加载 Skill" in prompt else "skill" if "加载参赛 Skill" in prompt else None
        if not label:
            continue
        calls = connection.execute(
            "SELECT count(*) FROM events WHERE session_id=? AND type='model/call-end'", (session_id,)
        ).fetchone()[0]
        models: list[str] = []
        for (raw,) in connection.execute("SELECT data FROM events WHERE session_id=? AND type='model/selection'", (session_id,)):
            models.extend(nested_model_names(json.loads(raw)))
        inherited = not models and bool(parent_models)
        models = models or parent_models
        records[label] = {"session_id": session_id, "model_calls_end_events": calls,
                          "elapsed_s": round((updated - created) / 1000, 3),
                          "model_names": sorted(set(models)),
                          "model_name_source": "inherited_parent_selection" if inherited else "child_session_selection"}
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--skill", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--database")
    parser.add_argument("--parent-session-id")
    parser.add_argument("--glossary", help="Optional shared glossary supplied to both conditions.")
    parser.add_argument("--model-usage", help="Skill WORK/model_usage.json for translation-only request accounting.")
    parser.add_argument("--baseline-session-id", help="Pin the actual baseline session for runtime accounting.")
    parser.add_argument("--skill-session-id", help="Pin the actual Skill session for runtime accounting.")
    args = parser.parse_args()
    case = load_json(args.case)
    baseline = load_json(args.baseline)
    skill = load_json(args.skill)
    baseline_metrics = own_metrics(case, baseline)
    skill_metrics = own_metrics(case, skill)
    reference = skill.get("segments", [])
    baseline_metrics["common_source_coverage"] = reference_coverage(reference, baseline.get("segments", []))
    skill_metrics["common_source_coverage"] = reference_coverage(reference, skill.get("segments", []))
    case_terms = {item["source"].lower() for item in case.get("locked_glossary", [])}
    skill_expanded = [item for item in skill.get("glossary", []) if item.get("locked") and item.get("source") and item.get("target")]
    if args.glossary:
        shared_payload = load_json(args.glossary)
        shared = shared_payload.get("glossary", shared_payload) if isinstance(shared_payload, dict) else shared_payload
        expanded = [item for item in shared if item.get("locked") and item.get("source") and item.get("target")]
    else:
        expanded = skill_expanded
    added = [item for item in expanded if item["source"].lower() not in case_terms]
    shared_sources = {item["source"].lower() for item in expanded}
    excluded_non_domain = [item["source"] for item in skill_expanded if item["source"].lower() not in shared_sources]
    for label, metrics in (("baseline", baseline_metrics), ("skill", skill_metrics)):
        candidates = baseline.get("segments", []) if label == "baseline" else skill.get("segments", [])
        metrics["skill_locked_terms"] = mapped_term_metrics(reference, candidates, expanded)
        metrics["skill_added_terms"] = mapped_term_metrics(reference, candidates, added)
    report: dict[str, Any] = {
        "experiment": "development-only controlled comparison; not a platform benchmark",
        "case_id": case.get("case_id"),
        "comparison_basis": {"source_reference": "Skill output source segments, derived from the actual PDF",
                             "reference_segments": len(reference),
                             "locked_terms": [item["source"] for item in case.get("locked_glossary", [])],
                             "skill_locked_distinct_terms": len(expanded),
                             "skill_added_distinct_terms": len(added),
                              "shared_glossary_supplied_to_both_conditions": bool(args.glossary),
                              "excluded_non_domain_or_format_terms": excluded_non_domain,
                             "note": "Segment counts differ because baseline segmentation is independent; common-source mapping is used for coverage and expanded-term checks."},
        "glossary_inclusion_criteria": ("Include domain concepts and model/architecture names whose translated forms require consistency. "
                                        "Exclude format labels such as Figure/Table and hardware identifiers such as P100 GPUs; "
                                        "their preservation is evaluated by figure/table and unit checks, not counted as domain terminology."),
        "baseline": baseline_metrics,
        "skill": skill_metrics,
        "delta_skill_minus_baseline": {
            "source_translation_coverage": skill_metrics["common_source_coverage"]["translation_coverage_rate"] - baseline_metrics["common_source_coverage"]["translation_coverage_rate"],
            "term_consistency": (skill_metrics["common_locked_terms"]["rate"] or 0) - (baseline_metrics["common_locked_terms"]["rate"] or 0),
            "skill_locked_term_consistency": (skill_metrics["skill_locked_terms"]["rate"] or 0) - (baseline_metrics["skill_locked_terms"]["rate"] or 0),
            "skill_added_term_consistency": (skill_metrics["skill_added_terms"]["rate"] or 0) - (baseline_metrics["skill_added_terms"]["rate"] or 0),
            "number_preservation": (skill_metrics["numbers"]["rate"] or 0) - (baseline_metrics["numbers"]["rate"] or 0),
            "citation_preservation": (skill_metrics["citation_marks"]["rate"] or 0) - (baseline_metrics["citation_marks"]["rate"] or 0),
            "sentence_source_coverage": (skill_metrics["sentence_source_coverage"]["rate"] or 0) - (baseline_metrics["sentence_source_coverage"]["rate"] or 0),
            "contract_valid": int(skill_metrics["contract"]["valid"]) - int(baseline_metrics["contract"]["valid"]),
            "sources_count": skill_metrics["sources"] - baseline_metrics["sources"],
        },
        "unmeasured": ["Semantic/factual accuracy requires independent human annotation; no such score is claimed.",
                       "Rule-preserved units can still be attached to the wrong entity.",
                       "A single run per condition does not estimate run-to-run variance."],
    }
    if args.database and args.parent_session_id:
        session_labels = {session_id: label for session_id, label in
                          ((args.baseline_session_id, "baseline"), (args.skill_session_id, "skill")) if session_id}
        records = runtime_records(Path(args.database), args.parent_session_id, session_labels)
        report["runtime_records"] = records
        if "baseline" in records and "skill" in records:
            calls_delta = records["skill"]["model_calls_end_events"] - records["baseline"]["model_calls_end_events"]
            elapsed_delta = round(records["skill"]["elapsed_s"] - records["baseline"]["elapsed_s"], 3)
            report["delta_skill_minus_baseline"]["efficiency"] = {
                "model_calls_delta": calls_delta, "elapsed_s_delta": elapsed_delta,
                "definition": "Session-level model call count from model/call-end events; includes agent orchestration overhead, not only translation batches.",
                "note": "A positive delta means the Skill is slower and uses more calls; its measured benefits are verification and contract compliance, not speed. Extraction/verification and model orchestration should be profiled separately."}
            if args.model_usage:
                usage = load_json(args.model_usage)
                report["request_accounting"] = {
                    "translation_requests": usage.get("model_requests"),
                    "translation_requests_definition": usage.get("definition", "Glossary naming and translation batch requests recorded in WORK/model_usage.json."),
                    "session_model_calls": records["skill"]["model_calls_end_events"],
                    "session_model_calls_definition": "All model/call-end events in the Skill session, including agent orchestration overhead.",
                    "budget": 64,
                    "note": "The two fields use different scopes and must not be directly subtracted."}
    write_json(args.output, report)
    print(json.dumps({"output": args.output, "baseline_status": baseline.get("status"), "skill_status": skill.get("status"),
                      "baseline_contract_valid": baseline_metrics["contract"]["valid"],
                      "skill_contract_valid": skill_metrics["contract"]["valid"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
