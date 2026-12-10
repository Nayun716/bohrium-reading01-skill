#!/usr/bin/env python3
"""Local deterministic tests; uses synthetic data only and no model calls."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from case_io import initial_result, utc_now, validate_result, write_json
from pdf_evidence import portable_tool_path
from translation_pipeline import (
    collect_translations,
    command_merge,
    command_verify,
    measured_translation_metrics,
    merge_segment,
    plan_batches,
    protect_text,
    restore_placeholders,
    select_with_budget,
    verify_segments,
)


def main() -> int:
    glossary = [
        {"term_id": "t001", "source": "Transformer", "target": "Transformer", "locked": True},
        {"term_id": "t002", "source": "attention mechanism", "target": "注意力机制", "locked": True},
    ]
    source = "The Transformer uses 3.5 days [1]."
    protected, mappings, term_ids = protect_text(source, glossary)
    tokens = [item["id"] for item in mappings]
    assert len(tokens) == 3, (protected, mappings)
    assert term_ids == ["t001"]
    translated_protected = f"该 {tokens[0]} 使用 {tokens[1]} {tokens[2]}。"
    translated = restore_placeholders(translated_protected, mappings)
    assert "Transformer" in translated and "3.5 days" in translated and "[1]" in translated
    segment = {
        "seg_id": "p001_b001", "page": 1, "block_id": "p1_b001", "source_text": source,
        "protected_text": protected, "protected_translation": translated_protected,
        "translation": translated, "placeholders": mappings, "term_ids": term_ids,
        "alignment_status": "source_coverage_verified", "flags": [], "sentence_alignment": [],
    }
    verification, _ = verify_segments([segment], glossary)
    assert verification["placeholder"]["preserved"] == 3
    assert not verification["placeholder"]["violations"]
    assert not verification["citation_marks"]["violations"]
    runtime_metrics = measured_translation_metrics([segment], verification, [], 12.3456)
    assert runtime_metrics["segments_total"] == 1
    assert runtime_metrics["segments_translated"] == 1
    assert runtime_metrics["segments_untranslated"] == 0
    assert runtime_metrics["untranslated_reasons"] == {}
    assert runtime_metrics["term_occurrences_checked"] == verification["term_consistency"]["checked"]
    assert runtime_metrics["numbers_checked"] == verification["numbers_units"]["checked"]
    assert runtime_metrics["citations_preserved"] == 1
    assert runtime_metrics["elapsed_s"] == 12.346

    damaged = merge_segment(segment, {"seg_id": segment["seg_id"], "translation": f"仅 {tokens[0]}。",
                                      "sentence_alignment": [], "flags": []})
    assert damaged["translation"].startswith("[UNTRANSLATED:")
    assert damaged["placeholder_errors"]

    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        write_json(directory / "batch_001.translation.json", {
            "batch_id": "batch_001",
            "translations": [{"seg_id": "p001_b001", "translation": "甲"},
                             {"seg_id": "p001_b001", "translation": "乙"}],
        })
        try:
            collect_translations(directory)
        except ValueError as exc:
            assert "duplicate seg_id" in str(exc)
        else:
            raise AssertionError("Duplicate segment ID was not rejected.")

    negated = {
        "seg_id": "p002_b002", "page": 2, "block_id": "p2_b002",
        "source_text": "The effect is absent without the constraint.",
        "protected_text": "The effect is absent without the constraint.",
        "protected_translation": "该效应具有该性质。", "translation": "该效应具有该性质。",
        "placeholders": [], "term_ids": [], "alignment_status": "source_coverage_verified", "flags": [],
    }
    verification, review = verify_segments([negated], [])
    assert verification["negation_qualifiers"]["checked"] == 2
    assert len(verification["negation_qualifiers"]["flagged_for_review"]) == 2
    assert len(review) == 2

    batches = plan_batches([{"seg_id": "a", "protected_text": "a", "source_text": "a"},
                            {"seg_id": "b", "protected_text": "b", "source_text": "b"}], [], 1, 100)
    assert len(batches) == 2 and batches[0]["context_after"] == "b"
    _, unit_mappings, _ = protect_text("3 Model Architecture uses 3 m and 2 BLEU.", [])
    unit_values = [item["source_value"] for item in unit_mappings if item["kind"] == "number_unit"]
    assert "3 M" not in unit_values and "3 m" in unit_values and "2 BLEU" in unit_values
    date_protected, date_mappings, _ = protect_text("Version date: 2 Aug 2023; id 1706.03762v7.", [])
    assert date_mappings[0]["kind"] == "date" and date_mappings[0]["source_value"] == "2 Aug 2023"
    assert "Aug" not in date_protected and not any(item["source_value"].endswith("v") for item in date_mappings)
    contract_case = {"case_id": "contract-demo", "output_contract": {"properties": {"references": {"type": "array"}}}}
    contract_result = {"case_id": "contract-demo", "status": "success", "status_reason": "References excluded by scope.",
                       "translation_scope": {"include_references": False}, "references": [],
                       "sources": [{"page": 1}], "uncertainty": [], "change_records": [{"step": "test"}]}
    contract_case["output_contract"]["properties"].update({"captions": {"type": "array"}, "formulas": {"type": "array"},
                                                            "manual_review_list": {"type": "array"}})
    contract_result.update({"captions": [], "formulas": [], "manual_review_list": []})
    errors, _ = validate_result(contract_case, contract_result)
    assert not errors
    contract_result["translation_scope"]["include_references"] = True
    errors, _ = validate_result(contract_case, contract_result)
    assert any("references" in error for error in errors)

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        output, work = root / "output", root / "work"
        merge_case = {"case_id": "metrics-merge-demo", "output_contract": {"properties": {
            "segments": {"type": "array"}, "verification": {"type": "object"}}}}
        case_path = root / "case.json"
        write_json(case_path, merge_case)
        write_json(output / "result.json", initial_result(merge_case))
        write_json(work / "translation" / "protected_segments.json", {
            "segments": [segment], "all_segments": [segment], "excluded_segments": [],
            "glossary": glossary, "budget": {}, "run_started_at": utc_now()})
        write_json(work / "translation" / "batches" / "batch_001.json", {"batch_id": "batch_001"})
        write_json(work / "translation" / "translations" / "batch_001.translation.json", {
            "batch_id": "batch_001", "translations": [{"seg_id": segment["seg_id"],
                "translation": translated_protected, "sentence_alignment": [{"src": protected, "tgt": translated_protected}],
                "notes": "", "flags": []}]})
        merge_args = SimpleNamespace(case=str(case_path), output=str(output), work=str(work), translations_dir=None)
        assert command_merge(merge_args) == 0
        merged = json.loads((output / "result.json").read_text(encoding="utf-8"))
        expected_metrics = {"segments_total", "segments_translated", "segments_untranslated", "untranslated_reasons",
                            "term_occurrences_checked", "term_consistency_violations", "numbers_checked",
                            "numbers_preserved", "citations_checked", "citations_preserved", "review_items", "elapsed_s"}
        assert expected_metrics <= merged["metrics"].keys()
        assert merged["metrics"]["segments_translated"] == 1
        assert command_verify(merge_args) == 0
        verified = json.loads((output / "result.json").read_text(encoding="utf-8"))
        assert expected_metrics <= verified["metrics"].keys()

    many = [{"seg_id": f"s{index:02d}", "source_text": "x" * 1000, "protected_text": "x" * 1000} for index in range(12)]
    assert len(plan_batches(many, [], 15, 6000)) == 2
    budget_segments = [
        {"seg_id": "title", "page": 1, "element_type": "title", "section_title": "", "source_text": "Title", "protected_text": "Title"},
        {"seg_id": "body", "page": 2, "element_type": "text", "section_title": "Introduction", "source_text": "Body", "protected_text": "Body"},
        {"seg_id": "caption", "page": 3, "element_type": "caption", "section_title": "", "source_text": "Caption", "protected_text": "Caption"},
        {"seg_id": "table", "page": 4, "element_type": "table", "section_title": "", "source_text": "Table", "protected_text": "Table"},
        {"seg_id": "reference", "page": 5, "element_type": "reference", "section_title": "References", "source_text": "Ref", "protected_text": "Ref"},
    ]
    budget_args = SimpleNamespace(batch_size=1, max_batch_chars=8000, max_batches=55,
                                  seconds_per_batch=10.0, budget_seconds=25.0)
    selected, excluded, _, budget = select_with_budget(budget_segments, [], budget_args, 0.0)
    assert [item["seg_id"] for item in selected] == ["title", "body"]
    assert [item["seg_id"] for item in excluded] == ["caption", "table", "reference"]
    assert budget["projected_total_s"] == 20.0 and budget["excluded_segments"] == 3
    assert budget["batches"] == 2 and budget["observed_development_rate_s_per_batch"] == 10.0
    one_batch_args = SimpleNamespace(batch_size=15, max_batch_chars=8000, max_batches=55,
                                     seconds_per_batch=10.0, budget_seconds=25.0)
    _, _, _, one_batch_budget = select_with_budget(budget_segments, [], one_batch_args, 0.0)
    assert one_batch_budget["projected_total_s"] == 10.0 and one_batch_budget["batches"] == 1
    portable = portable_tool_path(r"C:\Users\private\poppler\Library\bin\pdftotext.EXE")
    assert portable == "<pdftotext>/pdftotext.EXE" and "private" not in portable
    print(json.dumps({"valid": True, "tests": ["placeholder_roundtrip", "tamper_rejection", "duplicate_rejection",
                                                 "negation_review", "batch_context", "unit_token_boundary", "atomic_date",
                                                 "scope_aware_empty_references", "batch_character_limit", "budget_priority_shrinkage",
                                                 "batch_time_projection", "portable_tool_paths", "legitimate_empty_collections", "runtime_metrics",
                                                  "merge_metrics_persist_through_verify"],
                      "data": "synthetic only"},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
