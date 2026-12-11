#!/usr/bin/env python3
"""Self-contained synthetic regression tests for the PDF evidence Skill."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

import pymupdf as fitz

from case_io import initial_result, load_json, utc_now, validate_result, write_json
import pdf_evidence as pe
import evaluate_benchmark as eb
import notes_pipeline as np

SCRIPT_DIR = Path(__file__).resolve().parent
PARSER = SCRIPT_DIR / "pdf_evidence.py"


def make_basic(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for number in (1, 2):
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 30), f"SYNTHETIC JOURNAL {number}", fontsize=8)
        page.insert_text((520, 820), str(number), fontsize=8)
        if number == 1:
            page.insert_textbox(fitz.Rect(50, 55, 545, 105), "A Synthetic Two Column Study", fontsize=16, align=1)
            page.insert_text((50, 120), "Alice Example", fontsize=10)
            page.insert_text((50, 145), "Abstract", fontsize=12)
            page.insert_textbox(fitz.Rect(50, 160, 545, 205), "Synthetic evidence only; not a competition case.", fontsize=10)
            page.insert_text((50, 225), "1. Introduction", fontsize=12)
            page.insert_textbox(fitz.Rect(325, 235, 545, 760), "RIGHT_OMEGA follows the left column. " * 8, fontsize=10)
            page.insert_textbox(fitz.Rect(50, 255, 270, 760), "LEFT_ALPHA precedes the right column. " * 8, fontsize=10)
        else:
            page.insert_text((50, 60), "2. Results", fontsize=12)
            page.insert_text((50, 85), "Table 1. Synthetic measurements", fontsize=10)
            xs = [50, 180, 310]; ys = [100, 135, 170, 205]
            for x in xs:
                page.draw_line((x, ys[0]), (x, ys[-1]))
            for y in ys:
                page.draw_line((xs[0], y), (xs[-1], y))
            for r, row in enumerate((("Sample", "Value"), ("A", "1.0"), ("B", "2.0"))):
                for c, value in enumerate(row):
                    page.insert_text((xs[c] + 8, ys[r] + 22), value, fontsize=10)
            page.insert_text((50, 250), "References", fontsize=12)
            page.insert_text((50, 275), "[1] Synthetic reference", fontsize=9)
    doc.save(path)
    doc.close()


def make_complex(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(); page = doc.new_page(width=600, height=800)
    page.insert_text((50, 45), "Complex synthetic structure", fontsize=15)
    page.insert_text((50, 110), "1. Introduction", fontsize=12)
    page.insert_text((50, 185), "Table 1. Merged synthetic cells", fontsize=10)
    xs = [50, 180, 310, 440]; ys = [200, 235, 270, 305]
    for y in ys:
        page.draw_line((50, y), (440, y))
    for x in (50, 310, 440):
        page.draw_line((x, 200), (x, 305))
    page.draw_line((180, 235), (180, 305))
    for point, text in [((60, 222), "Merged header"), ((320, 222), "Value"),
                        ((60, 257), "A"), ((190, 257), "B"), ((320, 257), "1"),
                        ((60, 292), "C"), ((190, 292), "D"), ((320, 292), "2")]:
        page.insert_text(point, text, fontsize=10)
    page.insert_text((50, 360), "E = mc^2", fontsize=14)
    page.insert_text((250, 360), "(3)", fontsize=12)
    page.insert_text((50, 410), "References", fontsize=12)
    page.insert_text((50, 435), "[1] Synthetic reference", fontsize=9)
    doc.save(path); doc.close()


def make_scan(path: Path, mixed: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plain = fitz.open(); page = plain.new_page(width=400, height=300)
    page.insert_text((45, 80), "SCANNED_SYNTHETIC evidence page", fontsize=18)
    page.insert_text((45, 120), "OCR must not invent missing text.", fontsize=12)
    pixmap = page.get_pixmap(dpi=150, alpha=False); plain.close()
    doc = fitz.open(); image_page = doc.new_page(width=400, height=300)
    image_page.insert_image(image_page.rect, stream=pixmap.tobytes("png"))
    if mixed:
        image_page.insert_text((10, 15), "RUNNING HEADER 12345", fontsize=8)
    doc.save(path); doc.close()


def run_parser(root: Path, name: str, case: dict, extra: list[str] | None = None) -> dict:
    input_dir = root / (name + "_input"); output = root / (name + "_output")
    input_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"; task_path = input_dir / "task.md"
    write_json(case_path, case); task_path.write_text("Synthetic regression only.", encoding="utf-8")
    command = [sys.executable, str(PARSER), "--case", str(case_path), "--task", str(task_path),
               "--input-root", str(input_dir), "--output", str(output), "--work", str(root / (name + "_work"))]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(command + (extra or []), capture_output=True, text=True, env=env, timeout=90)
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    return load_json(output / "result.json")


def document(result: dict) -> dict:
    return result["document"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional path for the actual JSON test report.")
    parser.add_argument("--root", type=Path, help="Optional precreated writable fixture root; useful in restricted Windows sandboxes.")
    args = parser.parse_args()
    tests = []
    def register(name):
        return lambda function: tests.append((name, function)) or function

    @register("contract_preservation_and_validation")
    def test_contract(root: Path) -> None:
        case = {"case_id": "c", "output_contract": {"properties": {"title": {"type": "string"}}, "type": "object"}}
        assert "title" in initial_result(case)
        direct = {"case_id": "c", "output_contract": {"properties": {"type": "string"}, "answer": {"type": "string"}, "uncertainty": {"type": "array"}}}
        result = initial_result(direct); assert set(("properties", "answer")) <= set(result)
        result.update(status="success", properties="kept", answer="ok", sources=[{"page": 1}])
        errors, _ = validate_result(direct, result); assert not errors, errors
        result["sources"] = None; errors, _ = validate_result(direct, result); assert errors
        result["sources"] = [{"page": None}]; errors, _ = validate_result(direct, result); assert errors
        result["sources"] = [{"page": 1}]; result["properties"] = ""; errors, _ = validate_result(direct, result); assert errors
        result["field_notes"] = {"properties": "Not present in the synthetic source."}
        errors, warnings = validate_result(direct, result); assert not errors and warnings
        extended = {"output_contract": {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "https://example.invalid/result.schema.json", "type": "object", "properties": {"title": {"$ref": "#/$defs/name"}}, "$defs": {"name": {"type": "string"}}}}
        assert initial_result(extended)["title"] == "" and "properties" not in initial_result(extended) and "$id" not in initial_result(extended)
        referenced = initial_result(extended); referenced.update(status="success", title=123, sources=[{"page": 1}])
        errors, _ = validate_result(extended, referenced); assert any("title" in error for error in errors), errors
        referenced["title"] = "valid title"; errors, _ = validate_result(extended, referenced); assert not errors, errors
        external = {"output_contract": {"type": "object", "properties": {"title": {"$ref": "https://example.invalid/name.json"}}}}
        bad_external = initial_result(external); bad_external.update(status="success", title="unverified", sources=[{"page": 1}])
        errors, _ = validate_result(external, bad_external); assert any("unsupported non-local" in error for error in errors), errors
        properties_only = {"output_contract": {"properties": {"type": "string"}}}
        assert initial_result(properties_only)["properties"] == ""
        typed = {"case_id": "typed", "output_contract": {"authors": {"type": "array", "items": {"type": "string"}}}}
        invalid = initial_result(typed); invalid.update(status="success", authors=[{"name": "not a string"}], sources=[{"page": 1}])
        errors, _ = validate_result(typed, invalid); assert any("authors[0]" in error for error in errors), errors
        nested = {"case_id": "nested", "output_contract": {"payload": {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]}}}
        bad_nested = initial_result(nested); bad_nested.update(status="success", payload={"count": "one"}, sources=[{"page": 1}])
        errors, _ = validate_result(nested, bad_nested); assert any("payload.count" in error for error in errors), errors

    @register("two_column_running_matter_and_table")
    def test_layout(root: Path) -> None:
        make_basic(root / "layout_input" / "synthetic.pdf")
        result = run_parser(root, "layout", {"case_id": "layout", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}})
        doc = document(result); first = doc["pages"][0]
        by_id = {block["block_id"]: block for block in first["blocks"]}
        texts = [by_id[block_id]["text"] for block_id in first["ordered_block_ids"]]
        left = next(i for i, text in enumerate(texts) if "LEFT_ALPHA" in text)
        right = next(i for i, text in enumerate(texts) if "RIGHT_OMEGA" in text)
        assert left < right and len(doc["headers_footers"]) == 4
        assert doc["tables"][0]["matrix"] == [["Sample", "Value"], ["A", "1.0"], ["B", "2.0"]]
        assert not doc["formulas"]  # LEFT_ALPHA and other identifiers are not formulas.

    @register("merged_cells_and_formula_number")
    def test_complex(root: Path) -> None:
        make_complex(root / "complex_input" / "complex.pdf")
        result = run_parser(root, "complex", {"case_id": "complex", "pdf_path": "complex.pdf", "output_contract": {"answer": {"type": "string"}}})
        doc = document(result)
        assert any(span["colspan"] == 2 for span in doc["tables"][0]["spans"])
        formula = next(item for item in doc["formulas"] if "E = mc" in item["text"])
        assert formula["number"] == "(3)" and formula["number_block_id"]
        ids = doc["pages"][0]["ordered_block_ids"]
        assert ids.index(formula["block_id"]) < ids.index(doc["references"][0]["block_id"])

    @register("external_ocr_coordinate_conversion")
    def test_ocr(root: Path) -> None:
        make_scan(root / "ocr_first_input" / "scan.pdf")
        case = {"case_id": "ocr", "pdf_path": "scan.pdf", "output_contract": {"answer": {"type": "string"}}}
        first = run_parser(root, "ocr_first", case)
        assert first["document"]["scanned_pages"] == [1]
        image = root / "ocr_first_output" / "rendered" / "scan" / "page_0001.png"
        width, height = pe.png_dimensions(image)
        ocr_dir = root / "ocr_handoff" / "scan"; ocr_dir.mkdir(parents=True)
        write_json(ocr_dir / "page_0001.json", {"blocks": [{"text": "SCANNED_SYNTHETIC evidence page", "bbox": [10, 20, 200, 60], "confidence": 90}]})
        # The second invocation uses the same PDF and the external OCR handoff.
        target = root / "ocr_second_input"; target.mkdir(exist_ok=True)
        shutil.copy2(root / "ocr_first_input" / "scan.pdf", target / "scan.pdf")
        second = run_parser(root, "ocr_second", case, ["--ocr-dir", str(root / "ocr_handoff")])
        block = next(b for b in second["document"]["pages"][0]["blocks"] if b.get("source_tool") == "external-ocr")
        assert block["bbox_pixels"] == [10.0, 20.0, 200.0, 60.0]
        assert abs(block["bbox"][0] - 10 * 400 / width) < 0.01
        assert abs(block["bbox"][3] - 60 * 300 / height) < 0.01

    @register("mixed_scan_still_uses_ocr")
    def test_mixed(root: Path) -> None:
        make_scan(root / "mixed_input" / "mixed.pdf", mixed=True)
        case = {"case_id": "mixed", "pdf_path": "mixed.pdf", "output_contract": {"answer": {"type": "string"}}}
        ocr_dir = root / "mixed_handoff" / "mixed"; ocr_dir.mkdir(parents=True)
        write_json(ocr_dir / "page_0001.json", {"blocks": [{"text": "Recovered scan body"}]})
        result = run_parser(root, "mixed", case, ["--ocr-dir", str(root / "mixed_handoff")])
        block = next(b for b in result["document"]["pages"][0]["blocks"] if b.get("source_tool") == "external-ocr")
        assert block["bbox"] is None and block["order_warning"]
        assert any("mixed text and image" in item["what"] for item in result["uncertainty"])

    @register("same_named_multi_pdf_isolation")
    def test_multi(root: Path) -> None:
        for folder in ("one", "two"):
            target = root / "multi_input" / folder; target.mkdir(parents=True, exist_ok=True)
            make_basic(target / "paper.pdf")
        result = run_parser(root, "multi", {"case_id": "multi", "pdf_paths": ["one/paper.pdf", "two/paper.pdf"], "output_contract": {"answer": {"type": "string"}}})
        artifacts = [item["artifact"] for item in result["sources"]]
        assert len(set(artifacts)) == 2 and len(result["document"]["documents"]) == 2

    @register("encrypted_pdf_refusal")
    def test_encrypted(root: Path) -> None:
        target = root / "encrypted_input"; target.mkdir(exist_ok=True)
        doc = fitz.open(); doc.new_page().insert_text((72, 72), "Encrypted synthetic")
        doc.save(target / "encrypted.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner"); doc.close()
        result = run_parser(root, "encrypted", {"case_id": "encrypted", "pdf_path": "encrypted.pdf", "output_contract": {"answer": {"type": "string"}}})
        assert result["status"] == "refused" and result["input"]["encrypted"]

    @register("poppler_bbox_fallback")
    def test_poppler(root: Path) -> None:
        assert shutil.which("pdftotext"), "Poppler fallback test requires the declared pdftotext dependency."
        source = root / "layout_input" / "synthetic.pdf"
        pages = pe.extract_pdftotext(source)
        assert len(pages) == 2 and pages[0]["blocks"][0]["bbox"]
        pe.order_pages(pages)
        text = "\n".join(block["text"] for block in pages[0]["blocks"] if block.get("reading_order"))
        assert "LEFT_ALPHA" in text and "RIGHT_OMEGA" in text and text.index("LEFT_ALPHA") < text.index("RIGHT_OMEGA")
        selected = pe.extract_pdftotext(source, selected_pages=[2])
        assert [page["page"] for page in selected] == [2], "Fallback must pass the page range to Poppler and retain source numbering."
        assert pe.poppler_page_count(source) == 2

    @register("page_selection_and_parse_contract")
    def test_pages(root: Path) -> None:
        assert pe.parse_page_list("1-3,5") == [1, 2, 3, 5]
        assert pe.requested_pages({"pages": [1, 3]}) == [1, 3]
        assert pe.requested_pages({"page_range": [1, 3]}) == [1, 2, 3]
        for invalid in ([1.9], [True], [1.0]):
            try:
                pe.parse_page_list(invalid)
                raise AssertionError("Fractional/Boolean page selections must be rejected.")
            except ValueError:
                pass
        make_basic(root / "pages_input" / "synthetic.pdf")
        contract = {"type": "object", "$defs": {"titleText": {"type": "string"}}, "properties": {"title": {"$ref": "#/$defs/titleText"}, "abstract": {"type": "string"}, "tables": {"type": "array"}, "authors": {"type": "array", "items": {"type": "string"}}}}
        result = run_parser(root, "pages", {"case_id": "pages", "pdf_path": "synthetic.pdf", "output_contract": contract}, ["--pages", "1"])
        assert result["document"]["source_page_count"] == 2 and result["document"]["selected_pages"] == [1]
        assert result["title"] == "A Synthetic Two Column Study" and result["abstract"]
        assert result["authors"] and all(isinstance(author, str) for author in result["authors"])
        assert result["tables"] == [] and result["field_notes"]["tables"]
        result["status"] = "success"
        case = {"case_id": "pages", "output_contract": contract}
        errors, warnings = validate_result(case, result)
        assert not errors and any("tables" in warning for warning in warnings)

    @register("dotted_filename_artifacts")
    def test_dotted_filename(root: Path) -> None:
        make_basic(root / "dotted_input" / "1706.03762.pdf")
        result = run_parser(root, "dotted", {"case_id": "dotted", "pdf_path": "1706.03762.pdf", "output_contract": {"title": {"type": "string"}, "markdown": {"type": "string"}}})
        assert (root / "dotted_output" / "document_1706.03762.json").is_file()
        assert (root / "dotted_output" / "document_1706.03762.md").is_file()
        assert result["title"] == "A Synthetic Two Column Study" and result["markdown"]
        assert all(item["artifact"] == "document_1706.03762.json" for item in result["sources"])

    @register("cross_column_and_formula_guards")
    def test_geometry_guards(root: Path) -> None:
        path = root / "geometry.pdf"
        writer = fitz.open()
        for left_boundary in (False, True):
            page = writer.new_page(width=600, height=800)
            page.insert_text((50, 100), "Table 1 Demo", fontsize=10)
            page.insert_text((50, 150), "A  1", fontsize=10)
            page.insert_text((350, 180), "2 Other Column", fontsize=12)
            if left_boundary:
                page.insert_text((50, 250), "2 Left Boundary", fontsize=12)
        writer.save(path); writer.close()
        reader = fitz.open(path)
        try:
            unbounded = pe.table_caption_clips(reader[0])[0][0]
            bounded = pe.table_caption_clips(reader[1])[0][0]
        finally:
            reader.close()
        assert unbounded[2] <= 305 and unbounded[3] > 300, unbounded
        assert bounded[2] <= 305 and bounded[3] < 260, bounded
        number_block = {"text": "(1)", "block_id": "p1_n", "page": 1, "bbox": [300, 100, 320, 110], "fonts": ["CMMI"], "spans": [], "source_tool": "synthetic"}
        assert pe.formula_record(number_block) is None
        expression = {"text": "x = 1", "page": 1, "bbox": [50, 100, 100, 110], "number": None, "block_id": "left", "note": ""}
        opposite_number = {"text": "(9)", "page": 1, "bbox": [500, 100, 520, 110], "number": "(9)", "block_id": "right", "note": ""}
        assert pe.consolidate_formula_numbers([expression, opposite_number]) == [expression, opposite_number]

    @register("borderless_table_run_in_boundary")
    def test_run_in_table_boundary(root: Path) -> None:
        path = root / "run_in_boundary.pdf"
        writer = fitz.open()
        page = writer.new_page(width=600, height=800)
        page.insert_text((50, 100), "Table 1 Demo", fontsize=10)
        page.insert_text((50, 150), "A  1", fontsize=10)
        page.insert_text((50, 180), "B  2", fontsize=10)
        page.insert_text((50, 250), "Residual Dropout", fontsize=10, fontname="hebo")
        page.insert_text((180, 250), "We apply dropout to every synthetic sub-layer output.", fontsize=10)
        page.insert_text((50, 270), "The ordinary prose continues with enough words to establish a body paragraph.", fontsize=10)
        numeric = writer.new_page(width=600, height=800)
        numeric.insert_text((50, 100), "Table 2 Numeric", fontsize=10)
        numeric.insert_text((50, 150), "A  1", fontsize=10)
        numeric.insert_text((50, 250), "81.2  87.9", fontsize=10, fontname="hebo")
        numeric.insert_text((50, 270), "92.7  94.9", fontsize=10)
        writer.save(path); writer.close()
        reader = fitz.open(path)
        try:
            clip, _, bounded = pe.table_caption_clips(reader[0])[0]
            numeric_clip, _, numeric_bounded = pe.table_caption_clips(reader[1])[0]
        finally:
            reader.close()
        assert bounded and clip[3] < 250, (clip, bounded)
        assert not numeric_bounded and numeric_clip[3] > 250, (numeric_clip, numeric_bounded)

    @register("benchmark_metric_guards")
    def test_metric_guards(root: Path) -> None:
        source = [{"section_id": "s1", "title": "Introduction"}, {"section_id": "s2", "title": "Results"}]
        aligned = {"section_notes": [{"section_id": "s1", "title": "Introduction"}, {"section_id": "s2", "title": "Results"}]}
        assert eb.source_alignment(aligned, source)["order_consistency_rate"] == 1
        reversed_order = {"section_notes": list(reversed(aligned["section_notes"]))}
        assert eb.source_alignment(reversed_order, source)["order_consistency_rate"] == 0.5
        title_only = {"section_notes": [{"title": "Introduction"}, {"title": "Results"}]}
        assert eb.source_alignment(title_only, source)["section_alignment_rate"] == 1
        assert eb.lcs_length(["s1", "s2"], ["s1", "s2"]) == 2
        summary_card = {"preconditions": {"summary": "Only under condition X", "anchors": [{"page": 1}]}}
        assert len(np.card_field_items(summary_card, "preconditions")) == 1
        knowledge = [{"topic": "A", "point": "first"}, {"topic": "B", "point": "second"}]
        check, _ = np.verify_loaded({"section_notes": [], "paper_card": {}, "knowledge_points": knowledge}, [], {"selected_batch_ids": []}, {"__batches__": {}})
        assert check["knowledge_points"]["normalized_duplicate_count"] == 0
        paired = {"knowledge_points": [{"term": "Yeast pleiotropic drug resistance", "aliases": ["PDR"]}]}
        candidates = [{"term": "pleiotropic drug resistance", "aliases": ["PDR"]}]
        audit = eb.acronym_pairing_audit(paired, candidates)
        assert audit["paired_in_notes"] == 1 and "rate" not in audit
        one_each = {"paper_card": {field: {"items": [{}]} for field in eb.FIELD_NAMES}}
        assert eb.field_item_counts(one_each) == [1, 1, 1, 1, 1, 1]
        linkage = eb.finding_precondition_linkage({"paper_card": {"findings": {"items": [{"id": "finding_001", "claim": "x"}]}, "preconditions": {"items": [{"text": "only x", "applies_to": "finding_001"}]}}})
        assert linkage["rate"] == 1

    def synthetic_note_document() -> dict:
        blocks = [
            {"block_id": "p1_b001", "kind": "text", "text": "1. Introduction", "bbox": [1, 1, 20, 10], "source_tool": "synthetic"},
            {"block_id": "p1_b002", "kind": "text", "text": "We evaluate Graph Network (GN) using 100 samples.", "bbox": [1, 12, 200, 30], "source_tool": "synthetic"},
            {"block_id": "p1_b003", "kind": "text", "text": "2. Results", "bbox": [1, 35, 60, 45], "source_tool": "synthetic"},
            {"block_id": "p1_b004", "kind": "text", "text": "Accuracy was 92% only on the synthetic test set.", "bbox": [1, 50, 240, 70], "source_tool": "synthetic"},
        ]
        return {"title": "Synthetic notes", "title_evidence": None, "page_count": 1,
                "pages": [{"page": 1, "blocks": blocks, "ordered_block_ids": [b["block_id"] for b in blocks]}],
                "sections": [{"section_id": "s1", "title": "Introduction", "number": "1", "level": 1, "page": 1, "block_id": "p1_b001", "block_ids": ["p1_b001", "p1_b002"]},
                             {"section_id": "s2", "title": "Results", "number": "2", "level": 1, "page": 1, "block_id": "p1_b003", "block_ids": ["p1_b003", "p1_b004"]}],
                "tables": [], "formulas": [], "references": [], "continuations": []}

    def synthetic_card(anchors: list[dict]) -> dict:
        by_block = {a["block_id"]: a for a in anchors}
        return {"research_question": {"text": "Can a synthetic graph model be evaluated?", "anchors": [by_block["p1_b002"]]},
                "data": {"items": [{"name": "Synthetic set", "description": "100 samples", "size": 100, "anchors": [by_block["p1_b002"]]}]},
                "method": {"items": [{"name": "Graph Network", "conditions": ["Synthetic evaluation"], "anchors": [by_block["p1_b002"]]}]},
                "findings": {"items": [{"id": "finding_001", "claim": "Accuracy was 92%.", "evidence": "92% on the synthetic test set", "strength": "reported", "anchors": [by_block["p1_b004"]]}]},
                "limitations": {"items": [{"text": "Only a synthetic test set was used.", "anchors": [by_block["p1_b004"]]}]},
                "preconditions": {"items": [{"text": "92% applies only to the synthetic test set.", "type": "scope", "applies_to": "finding_001", "anchors": [by_block["p1_b004"]]}]},
                "field_notes": {}}

    @register("notes_prepare_merge_and_anchor_verification")
    def test_notes_pipeline(root: Path) -> None:
        output = root / "notes_output"; work = root / "notes_work"; output.mkdir()
        document = synthetic_note_document()
        write_json(output / "document_synthetic.json", document)
        case_path = root / "notes_case.json"
        case = {"case_id": "notes", "output_contract": {"section_notes": {"type": "array"}, "paper_card": {"type": "object"}, "knowledge_points": {"type": "array"}}}
        write_json(case_path, case)
        write_json(output / "result.json", initial_result(case))
        import argparse
        prep = argparse.Namespace(case=str(case_path), task=str(root / "task.md"), output=str(output), work=str(work),
                                  budget_seconds=660.0, elapsed_before_notes_s=0.0, observed_rate_s_per_section=20.0,
                                  observed_rate_supplied=False, max_batch_chars=6000, max_response_tokens=13000,
                                  template_tokens=2500, max_batches=30)
        summary = np.prepare(prep)
        assert summary["sections"] == 2 and summary["batches_selected"] >= 1
        notes_dir = work / "notes"
        plan = load_json(notes_dir / "budget_plan.json")
        anchors = load_json(notes_dir / "anchors.json")["anchors"]
        by_block = {a["block_id"]: a for a in anchors}
        first_batch_id = plan["selected_batch_ids"][0]
        write_json(notes_dir / "responses" / f"{first_batch_id}.json", {"batch_id": first_batch_id, "section_notes": []})
        empty_checkpoint = np.checkpoint_report(output, work, 0)
        assert empty_checkpoint["completed_section_occurrences"] == 0
        assert first_batch_id not in empty_checkpoint["completed_batch_ids"]
        for batch_id in plan["selected_batch_ids"]:
            batch = load_json(notes_dir / "batches" / f"{batch_id}.json")
            notes = []
            for section_id in batch["section_ids"]:
                if section_id == "s1":
                    notes.append({"section_id": "s1", "title": "Introduction", "title_zh": "引言", "purpose": "评估合成图模型。", "method": "使用 100 个样本。", "result": "", "conclusion": "", "transition": "下一节报告结果。", "anchors": [by_block["p1_b002"]]})
                else:
                    notes.append({"section_id": "s2", "title": "Results", "title_zh": "结果", "purpose": "", "method": "", "result": "准确率为 92%。", "conclusion": "结果仅适用于合成测试集。", "transition": "", "anchors": [by_block["p1_b004"]]})
            write_json(notes_dir / "responses" / f"{batch_id}.json", {"batch_id": batch_id, "section_notes": notes})
        write_json(notes_dir / "paper_card.json", synthetic_card(anchors))
        write_json(notes_dir / "knowledge_points.json", {"items": [{"id": "kp001", "term": "Graph Network", "aliases": ["GN", "图网络"], "type": "method", "definition": "用于合成评估的图网络。", "anchors": [by_block["p1_b002"]]}]})
        merged = np.merge(argparse.Namespace(case=str(case_path), output=str(output), work=str(work)))
        assert merged["verification_errors"] == 0 and merged["contract_errors"] == 0, merged
        result = load_json(output / "result.json")
        verification = load_json(output / "verification.json")
        assert result["status"] == "success" and verification["anchor_resolvability"]["rate"] == 1
        assert verification["anchor_granularity"]["numeric_L1_compliant"] == verification["anchor_granularity"]["numeric_claims"]
        assert (output / "notes.md").is_file() and (output / "manual_review.md").is_file()
        precheck_args = argparse.Namespace(case=str(case_path), output=str(output), work=str(work), stage="all")
        precheck = np.precheck(precheck_args)
        assert precheck["valid"] and precheck["error_count"] == 0
        assert precheck["precondition_coverage"]["available"]
        # Precheck must report exactly the errors merge would report, with repair guidance.
        first_response_path = notes_dir / "responses" / f"{first_batch_id}.json"
        good_response = load_json(first_response_path)
        broken_response = json.loads(json.dumps(good_response))
        broken_response["section_notes"][0]["method"] = "使用 1000 个样本。"
        write_json(first_response_path, broken_response)
        precheck = np.precheck(precheck_args)
        assert not precheck["valid"] and precheck["error_count"] >= 1
        assert any("1000" in hint["error"] for hint in precheck["repair_hints"])
        assert all(hint["action"] for hint in precheck["repair_hints"])
        np.merge(argparse.Namespace(case=str(case_path), output=str(output), work=str(work)))
        assert set(load_json(output / "verification.json")["errors"]) == set(precheck["errors"])
        write_json(first_response_path, good_response)
        restored = np.merge(argparse.Namespace(case=str(case_path), output=str(output), work=str(work)))
        assert restored["verification_errors"] == 0 and restored["contract_errors"] == 0
        # Card and knowledge errors can be deferred while only section responses exist.
        response_only = np.precheck(argparse.Namespace(case=str(case_path), output=str(output), work=str(work), stage="responses"))
        assert response_only["stage"] == "responses" and "deferred_until_finalization" in response_only
        # A numeric claim cannot silently fall back to a section-level anchor.
        broken = json.loads(json.dumps(result))
        broken["paper_card"]["findings"]["items"][0]["anchors"] = [{"anchor_id": by_block["p1_b004"]["anchor_id"], "artifact": "document_synthetic.json", "level": "L3"}]
        bad, _ = np.verify_loaded(broken, anchors, plan, {"__batches__": {}})
        assert any("requires an L1 anchor" in error for error in bad["errors"])
        # An exact-looking but non-source quote must fail.
        broken = json.loads(json.dumps(result))
        broken["paper_card"]["findings"]["items"][0]["anchors"] = [dict(by_block["p1_b004"], quote="Accuracy was 93%.")]
        bad, _ = np.verify_loaded(broken, anchors, plan, {"__batches__": {}})
        assert any("exact substring" in error for error in bad["errors"])
        # Chinese numeral paraphrases must not silently bypass numeric verification.
        broken = json.loads(json.dumps(result))
        broken["paper_card"]["findings"]["items"][0]["claim"] = "准确率为百分之九十二。"
        bad, _ = np.verify_loaded(broken, anchors, plan, {"__batches__": {}})
        assert bad["numeric_and_caption_tokens"]["chinese_numeral_tokens"] >= 1
        assert any("retain the source numeric form" in error for error in bad["errors"])
        assert np.deadline_status(599.9)["action"] == "continue_or_replan"
        assert np.deadline_status(600)["action"] == "stop_and_merge"
        assert np.deadline_status(660)["action"] == "merge_now"
        assert np.deadline_status(100, 2, 20)["action"] == "replan_now"
        checkpoint = np.checkpoint_report(output, work, 0)
        assert checkpoint["elapsed_source"] == "prepare_monotonic_clock_plus_elapsed_before_notes"
        assert checkpoint["supplied_elapsed_ignored"] and checkpoint["remaining_section_occurrences"] == 0

    @register("notes_budget_dedup_and_conflict")
    def test_notes_guards(root: Path) -> None:
        sections, anchors, _ = np.build_sections("document_synthetic.json", synthetic_note_document())
        candidates = np.extract_preconditions(sections)
        assert any(item["type"] == "sample" for item in candidates)
        terms = np.extract_knowledge_candidates(sections)
        assert any("GN" in item["aliases"] for item in terms)
        assert np.trim_acronym_full_name("on the Wall Street Journal", "WSJ") == "Wall Street Journal"
        assert np.trim_acronym_full_name("The General Language Understanding Evaluation", "GLUE") == "General Language Understanding Evaluation"
        assert np.trim_acronym_full_name("and Natural Language Infer-\nence", "NLI") == "Natural Language Inference"
        assert np.trim_acronym_full_name("tokens when pre-training with the masked language model", "MLM") == "masked language model"
        np.assign_section_categories(sections)
        assert sections[1]["category"] == "findings"
        batches, limit = np.plan_batches(sections, 6000, 13000, 2500)
        assert limit == 6000 and all(batch["estimated_response_tokens"] <= 13000 for batch in batches)
        high_value = {"batch_id": "batch_007", "categories": ["findings"], "section_ids": ["a", "b", "c"],
                      "source_chars": 3000, "estimated_response_tokens": 6250,
                      "chunks": [{"section_id": section_id, "category": "findings", "source_text": "x" * 1000,
                                  "pages": [index + 1]} for index, section_id in enumerate(("a", "b", "c"))]}
        trimmed = np.affordable_batch_prefix(high_value, 500, 560, 40, 2500)
        assert trimmed["section_ids"] == ["a"] and trimmed["source_chars"] == 1000
        assert trimmed["estimated_response_tokens"] == 3750
        assert trimmed["trimmed_from_original_section_ids"] == ["a", "b", "c"]
        assert np.affordable_batch_prefix(high_value, 0, 200, 40, 2500) is None
        body_batch = dict(high_value, categories=["body"])
        assert np.affordable_batch_prefix(body_batch, 500, 560, 40, 2500) is None
        inheritance = [
            {"title": "Experiments", "level": 1, "blocks": [{"kind": "text"}]},
            {"title": "Ablation details", "level": 2, "blocks": [{"kind": "text"}]},
            {"title": "References", "level": 1, "blocks": [{"kind": "text"}]},
            {"title": "results", "level": 1, "blocks": [{"kind": "text"}]},
        ]
        np.assign_section_categories(inheritance)
        assert [item["category"] for item in inheritance] == ["findings", "findings", "references", "references"]
        merged, conflicts = np.merge_knowledge([
            {"id": "kp1", "term": "Graph Network", "aliases": ["GN"], "definition": "First definition", "anchors": [anchors[0]]},
            {"id": "kp2", "term": "graph-network", "aliases": ["图网络"], "definition": "Second definition", "anchors": [anchors[1]]},
        ])
        assert len(merged) == 1 and len(conflicts) == 1 and merged[0]["alternative_definitions"]

    @register("wrapped_sentence_and_decimal_candidate_integrity")
    def test_wrapped_sentence_candidates(root: Path) -> None:
        text = ("Models lose only 0.5 points when the\nsetting changes. We use 16K tokens for the WSJ only setting and\n"
                "retain 32K tokens otherwise. As shown by Devlin et al. (2019), the\n"
                "setup requires 3.2.1 style numbering to stay intact.")
        sentences = list(np.sentence_spans(text))
        assert sentences and all(sentence in text for sentence in sentences)
        assert any("0.5 points when the\nsetting changes." in sentence for sentence in sentences)
        assert not any(sentence.rstrip().endswith(" 0.") for sentence in sentences)
        assert any("et al. (2019), the\nsetup requires 3.2.1" in sentence for sentence in sentences)
        sections = [{"section_id": "s1", "blocks": [{"kind": "text", "text": text, "anchor": {
            "anchor_id": "p1_s1_b001", "artifact": "document_synthetic.json", "level": "L1", "page": 1,
            "section_id": "s1", "block_id": "p1_b001", "bbox": [0, 0, 10, 10], "quote": text}}]}]
        candidates = np.extract_preconditions(sections)
        assert any("0.5 points when the\nsetting changes." in item["text"] for item in candidates)
        assert all(item["anchors"][0]["quote"] in text for item in candidates)
        assert list(np.sentence_spans("   \n  ")) == []

    @register("embedded_heading_split_and_numeric_row_guard")
    def test_embedded_heading_split(root: Path) -> None:
        def line(text, y, bold=False):
            return {"text": text, "bbox": [50, y, 300, y + 10], "spans": [{"text": text, "size": 11, "flags": 16 if bold else 4, "font": "Bold" if bold else "Regular", "bbox": [50, y, 300, y + 10]}]}
        block = {"kind": "text", "block_id": "p2_b001", "page": 2, "bbox": [50, 50, 300, 90],
                 "text": "Body\nDiscussion\nMore", "line_records": [line("Body", 50), line("Discussion", 65, True), line("More", 80)],
                 "source_tool": "synthetic"}
        pages = [{"page": 2, "width": 600, "height": 800, "blocks": [block]}]
        pe.split_embedded_heading_blocks(pages)
        assert [b["text"] for b in pages[0]["blocks"]] == ["Body", "Discussion", "More"]
        assert pages[0]["blocks"][1]["block_id"] == "p2_b001_h01"
        assert not pe.plausible_numbered_heading(pe.HEADING_RE.match("81.2 87.9 82.3 88.5"))
        assert pe.plausible_numbered_heading(pe.HEADING_RE.match("4.2 SQuAD v1.1"))
        numeric = dict(block, block_id="p2_b002", line_records=[line("81.2 87.9", 100, True), line("72.1", 115, True), line("92.7", 130, True), line("94.9", 145, True)])
        numeric_pages = [{"page": 2, "width": 600, "height": 800, "blocks": [numeric]}]
        pe.split_embedded_heading_blocks(numeric_pages)
        assert len(numeric_pages[0]["blocks"]) == 1

    @register("deadline_checkpoint")
    def test_deadline(root: Path) -> None:
        make_basic(root / "deadline_input" / "synthetic.pdf")
        result = run_parser(root, "deadline", {"case_id": "deadline", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}}, ["--budget-seconds", "0.001"])
        assert result["status"] == "partial" and result["metrics"]["processed_pages"] == 0

        output = root / "deadline_notes_output"
        work = root / "deadline_notes_work"
        batch_dir = work / "notes" / "batches"
        response_dir = work / "notes" / "responses"
        output.mkdir(parents=True, exist_ok=True)
        batch_dir.mkdir(parents=True, exist_ok=True)
        response_dir.mkdir(parents=True, exist_ok=True)
        write_json(output / "budget_plan.json", {"selected_batch_ids": ["batch_001", "batch_002"]})
        for batch_id in ("batch_001", "batch_002"):
            write_json(batch_dir / f"{batch_id}.json", {"batch_id": batch_id, "section_ids": ["s4"]})
        write_json(response_dir / "batch_001.json", {"batch_id": "batch_001", "section_notes": []})
        write_json(response_dir / "batch_002.json", {"batch_id": "batch_002", "section_notes": [{"section_id": "s4"}]})
        split_checkpoint = np.checkpoint_report(output, work, 10.0)
        assert split_checkpoint["completion_unit"] == "unique_section_ids_over_selected_batches"
        assert split_checkpoint["completed_section_occurrences"] == 1
        assert split_checkpoint["remaining_section_occurrences"] == 0
        assert set(split_checkpoint["completed_batch_ids"]) == {"batch_001", "batch_002"}

    @register("no_document_is_honest")
    def test_missing(root: Path) -> None:
        result = run_parser(root, "missing", {"case_id": "missing", "pdf_path": "absent.pdf", "output_contract": {"answer": {"type": "string"}}})
        assert result["status"] == "cannot_determine" and result["metrics"]["pages"] == 0

    passed = []; failed = []
    # Some Windows sandboxes deny recursive cleanup/permission resets. Preserve
    # the disposable fixture rather than converting completed tests into a cleanup failure.
    root = args.root.resolve() if args.root else Path(tempfile.mkdtemp(prefix="pdf-evidence-self-test-"))
    root.mkdir(parents=True, exist_ok=True)
    for name, function in tests:
        try:
            function(root)
            passed.append(name)
        except Exception as exc:
            failed.append({"test": name, "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
    report = {"valid": not failed, "recorded_at": utc_now(), "python": platform.python_version(),
              "pymupdf": getattr(fitz, "__version__", None), "passed": passed, "failed": failed,
              "data": "Synthetic fixtures generated in a temporary directory; no formal cases or model calls."}
    if args.output:
        write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
