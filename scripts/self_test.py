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
            page.insert_text((50, 160), "Abstract", fontsize=12)
            page.insert_textbox(fitz.Rect(50, 180, 545, 220), "Synthetic evidence only; not a competition case.", fontsize=10)
            page.insert_text((50, 240), "1. Introduction", fontsize=12)
            page.insert_textbox(fitz.Rect(325, 260, 545, 630), "RIGHT_OMEGA follows the left column. " * 8, fontsize=10)
            page.insert_textbox(fitz.Rect(50, 280, 270, 630), "LEFT_ALPHA precedes the right column. " * 8, fontsize=10)
            page.insert_text((50, 650), "*Equal contribution. Synthetic author note.", fontsize=8)
            page.insert_text((50, 790), "Synthetic Conference Proceedings Footer", fontsize=8)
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
    page.insert_text((160, 360), "+ 1", fontsize=14)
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


def make_structure(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = fitz.open()
    first = writer.new_page(width=600, height=800)
    first.insert_text((50, 50), "Synthetic hierarchy and continuation", fontsize=16)
    for y, heading in ((100, "1 Introduction"), (140, "1.1 Data"), (210, "1.1.1 Sampling"),
                       (280, "1.2 Analysis"), (350, "2 Results")):
        first.insert_text((50, y), heading, fontsize=12, fontname="helv")
    first.insert_text((50, 175), "Data body.", fontsize=10)
    first.insert_text((50, 245), "Sampling body.", fontsize=10)
    first.insert_text((50, 315), "Analysis body.", fontsize=10)
    first.insert_text((50, 400), "Left result complete.", fontsize=10)
    first.insert_text((325, 400), "This sentence continues", fontsize=10)
    second = writer.new_page(width=600, height=800)
    second.insert_text((50, 60), "on the next page.", fontsize=10)
    second.insert_text((50, 120), "References", fontsize=12)
    second.insert_text((50, 160), "[7] A. Author, Paper title", fontsize=9)
    second.insert_text((50, 185), "Journal 42 (2024).", fontsize=9)
    second.insert_text((50, 220), "[8] B. Author, Another paper", fontsize=9)
    second.insert_text((50, 260), "Appendix Details", fontsize=12, fontname="hebo")
    second.insert_text((50, 290), "Synthetic thanks.", fontsize=10)
    writer.save(path); writer.close()


def make_continued_table(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = fitz.open()
    for number, rows in ((1, (("Sample", "Value"), ("A", "1"))),
                         (2, (("Sample", "Value"), ("B", "2")))):
        page = writer.new_page(width=400, height=800)
        if number == 1:
            page.insert_text((50, 45), "Synthetic continued table", fontsize=15)
        xs = [50, 150, 250]
        start = 500 if number == 1 else 80
        ys = [start, start + 40, start + 80]
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]))
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y))
        for row_index, row in enumerate(rows):
            for column, value in enumerate(row):
                page.insert_text((xs[column] + 8, ys[row_index] + 25), value, fontsize=10)
    writer.save(path); writer.close()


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

    @register("schema_wrappers_and_partial_type_safety")
    def test_schema_wrappers(root: Path) -> None:
        root_ref = {
            "case_id": "root-ref",
            "output_contract": {
                "$ref": "#/$defs/root",
                "$defs": {
                    "root": {"type": "object", "properties": {
                        "title": {"type": "string"}, "authors": {"$ref": "#/$defs/names"}},
                        "required": ["answer"]},
                    "names": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
        initialized = initial_result(root_ref)
        assert initialized["title"] == "" and initialized["authors"] == [] and "answer" in initialized
        allof = {"output_contract": {"type": "object", "allOf": [
            {"properties": {"title": {"type": "string"}}},
            {"properties": {"authors": {"type": "array"}}, "required": ["answer"]}]}}
        assert set(("title", "authors", "answer")) <= set(initial_result(allof))
        annotated = {"output_contract": {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object", "x-owner": "review", "properties": {"title": {"type": "string"}}}}
        assert set(pe.contract_specs(annotated)) == {"title"}
        direct = {"output_contract": {"properties": {"type": "string"}}}
        assert set(pe.contract_specs(direct)) == {"properties"}
        partial = initial_result({"case_id": "typed-partial", "output_contract": {"title": {"type": "string"}}})
        partial["title"] = []
        errors, _ = validate_result({"case_id": "typed-partial", "output_contract": {"title": {"type": "string"}}}, partial)
        assert any("title" in error for error in errors), errors
        malformed = initial_result({"case_id": "records", "output_contract": {}})
        malformed.update(sources=[{"page": []}], uncertainty=["bad"], change_records=[{"step": "x", "detail": "y"}])
        errors, _ = validate_result({"case_id": "records", "output_contract": {}}, malformed)
        assert any("sources[0].page" in error for error in errors)
        assert any("uncertainty[0]" in error for error in errors)
        assert any("change_records[0].time" in error for error in errors)
        valid_path = initial_result({"case_id": "path", "output_contract": {}})
        valid_path["sources"] = [{"source_path": "paper.pdf", "page": 1}]
        errors, _ = validate_result({"case_id": "path", "output_contract": {}}, valid_path)
        assert not errors, errors

    @register("section_tree_cross_page_paragraph_and_references")
    def test_structure(root: Path) -> None:
        source = root / "structure_input" / "structure.pdf"
        make_structure(source)
        contract = {"type": "object", "properties": {"sectionTree": {"type": "array"},
                    "references": {"type": "array"}, "continuations": {"type": "array"}}}
        result = run_parser(root, "structure", {"case_id": "structure", "pdf_path": "structure.pdf", "output_contract": contract})
        doc = document(result)
        sections = {item["number"]: item for item in doc["sections"] if item.get("number")}
        assert sections["1.1"]["parent_section_id"] == sections["1"]["section_id"]
        assert sections["1.1.1"]["parent_section_id"] == sections["1.1"]["section_id"]
        assert sections["1.2"]["parent_section_id"] == sections["1"]["section_id"]
        assert result["sectionTree"] and result["sectionTree"] != doc["sections"]
        continuation = next(item for item in doc["continuations"] if item["from_page"] == 1 and item["to_page"] == 2)
        assert continuation["from_column_path"] != continuation["to_column_path"]
        assert len(doc["references"]) == 2 and len(doc["references"][0]["parts"]) == 2
        assert "Journal 42" in doc["references"][0]["text"] and "Synthetic thanks" not in doc["references"][-1]["text"]
        ref_sources = [item for item in result["sources"] if item.get("claim") == "references"]
        assert len(ref_sources) == 3 and len({item["block_id"] for item in ref_sources}) == 3
        reader = fitz.open(source)
        try:
            later = pe.classify_document([pe.extract_fitz_page(reader[1], 2)])
        finally:
            reader.close()
        assert later["title"] is None
        missing_parent = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "ordered_block_ids": ["h"], "tables": [], "blocks": [
            {"kind": pe.TEXT, "page": 1, "block_id": "h", "bbox": [50, 50, 250, 65], "text": "3.2.1 Orphan",
             "lines": ["3.2.1 Orphan"], "font_size": 12, "bold_ratio": 1, "orientation": "horizontal", "source_tool": "synthetic"}]}
        orphan = pe.classify_document([missing_parent])
        assert orphan["sections"][0]["parent_section_id"] is None and orphan["hierarchy_warnings"]
        numeric_page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "ordered_block_ids": ["n"], "tables": [], "blocks": [
            {"kind": pe.TEXT, "page": 1, "block_id": "n", "bbox": [50, 50, 350, 65], "text": "81.2 87.9 82.3 88.5",
             "lines": ["81.2 87.9 82.3 88.5"], "font_size": 10, "bold_ratio": 0, "orientation": "horizontal", "source_tool": "synthetic"}]}
        assert pe.classify_document([numeric_page])["sections"] == []
        hanging_blocks = [
            {"kind": pe.TEXT, "page": 1, "block_id": "refh", "bbox": [50, 30, 150, 45], "text": "References", "lines": ["References"], "font_size": 12, "bold_ratio": 1, "orientation": "horizontal", "source_tool": "synthetic"},
            {"kind": pe.TEXT, "page": 1, "block_id": "r1", "bbox": [50, 60, 250, 72], "text": "A. Author and B. Author.", "lines": ["A. Author and B. Author."], "font_size": 9, "bold_ratio": 0, "orientation": "horizontal", "source_tool": "synthetic", "column_path": "1"},
            {"kind": pe.TEXT, "page": 1, "block_id": "r1c", "bbox": [62, 76, 250, 88], "text": "2018. A paper title.", "lines": ["2018. A paper title."], "font_size": 9, "bold_ratio": 0, "orientation": "horizontal", "source_tool": "synthetic", "column_path": "1"},
            {"kind": pe.TEXT, "page": 1, "block_id": "r2", "bbox": [50, 100, 250, 112], "text": "C. Author.", "lines": ["C. Author."], "font_size": 9, "bold_ratio": 0, "orientation": "horizontal", "source_tool": "synthetic", "column_path": "1"},
            {"kind": pe.TEXT, "page": 1, "block_id": "r2c", "bbox": [62, 116, 250, 128], "text": "2020. Another paper.", "lines": ["2020. Another paper."], "font_size": 9, "bold_ratio": 0, "orientation": "horizontal", "source_tool": "synthetic", "column_path": "1"},
        ]
        hanging_page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "ordered_block_ids": [b["block_id"] for b in hanging_blocks], "tables": [], "blocks": hanging_blocks}
        hanging = pe.classify_document([hanging_page])
        assert len(hanging["references"]) == 2 and all(item["index"] is None for item in hanging["references"]), hanging["references"]
        assert all(len(item["parts"]) == 2 for item in hanging["references"])
        permission_page = {"page": 1, "width": 600, "height": 800, "blocks": [
            {"kind": pe.TEXT, "block_id": "permission", "text": "Provided proper attribution is provided, Example hereby grants permission to reproduce the figures for scholarly", "bbox": [80, 30, 520, 50]},
            {"kind": pe.TEXT, "block_id": "permission_cont", "text": "works.", "bbox": [280, 55, 320, 65]},
            {"kind": pe.TEXT, "block_id": "actual_title", "text": "Actual Paper Title", "bbox": [180, 100, 420, 120]}]}
        pe.mark_running_matter([permission_page])
        assert [b["kind"] for b in permission_page["blocks"]] == ["header", "header", pe.TEXT]

    @register("figure_grouping_and_split_heading_controls")
    def test_figure_and_heading_boundaries(root: Path) -> None:
        def text(block_id: str, value: str, box: list[float], order: int, **extra):
            return {"kind": pe.TEXT, "page": 1, "block_id": block_id, "text": value, "bbox": box,
                    "lines": value.splitlines(), "font_size": 10, "bold_ratio": 0,
                    "orientation": "horizontal", "source_tool": "synthetic", "reading_order": order, **extra}
        blocks = [
            text("hn", "2.1", [50, 50, 70, 62], 1, split_from="h", bold_ratio=1),
            text("ht", "Feature-based Approaches", [85, 50, 260, 62], 2, split_from="h", bold_ratio=1),
            text("ft1", "Mask LM", [105, 125, 150, 137], 3),
            {"kind": "image", "page": 1, "block_id": "i1", "text": "", "bbox": [100, 150, 140, 180],
             "source_tool": "synthetic", "reading_order": 4},
            {"kind": "image", "page": 1, "block_id": "i2", "text": "", "bbox": [200, 150, 240, 180],
             "source_tool": "synthetic", "reading_order": 5},
            text("ft2", "Tok 1\nTok 2\nTok 3\nTok 4\nTok 5", [105, 184, 170, 196], 6),
            text("ft3", "1\n [SEP]\n...\nTok ", [175, 184, 220, 196], 6.5),
            text("cap", "Figure 1: Synthetic architecture.", [50, 200, 400, 214], 7),
            text("body", "Narrative paragraph.", [50, 240, 300, 255], 8),
            text("other_n", "2.2", [50, 270, 70, 282], 9, split_from="other-a", bold_ratio=1),
            text("other_t", "Must Not Merge", [85, 270, 200, 282], 10, split_from="other-b", bold_ratio=1),
        ]
        page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "tables": [],
                "blocks": blocks, "ordered_block_ids": [block["block_id"] for block in blocks]}
        doc = pe.classify_document([page])
        assert len(doc["figures"]) == 1
        figure = doc["figures"][0]
        assert figure["component_block_ids"] == ["i1", "i2"]
        assert set(figure["text_block_ids"]) == {"ft1", "ft2", "ft3"} and figure["caption_block_id"] == "cap"
        assert not {"ft1", "ft2", "ft3"} & set(page["ordered_block_ids"])
        assert "i2" not in page["ordered_block_ids"] and "i1" in page["ordered_block_ids"]
        assert {block["block_id"] for block in page["blocks"]} == {block["block_id"] for block in blocks}
        section = next(item for item in doc["sections"] if item.get("number") == "2.1")
        assert section["title"] == "Feature-based Approaches" and section["block_ids"][:2] == ["hn", "ht"]
        assert "body" in section["block_ids"]
        assert not {"ft1", "ft2", "ft3", "cap", "i1", "i2"} & set(section["block_ids"])
        assert not any(item.get("number") == "2.2" for item in doc["sections"])
        uncaptioned = {"page": 1, "width": 600, "height": 800, "tables": [], "blocks": [
            {"kind": "image", "page": 1, "block_id": "single", "text": "", "bbox": [50, 50, 100, 100],
             "source_tool": "synthetic", "reading_order": 1},
            text("nearby", "Independent prose", [50, 105, 200, 118], 2)],
            "ordered_block_ids": ["single", "nearby"]}
        figures, order = pe.group_page_figures(uncaptioned)
        assert len(figures) == 1 and not figures[0]["text_block_ids"] and order == ["single", "nearby"]
        multi_blocks = [
            {"kind": "image", "page": 1, "block_id": "top", "text": "", "bbox": [100, 50, 140, 90],
             "source_tool": "synthetic", "reading_order": 1},
            {"kind": "image", "page": 1, "block_id": "bottom", "text": "", "bbox": [100, 200, 140, 230],
             "source_tool": "synthetic", "reading_order": 2},
            text("multi_cap", "Figure 2: Two vertically separated components.", [50, 300, 400, 320], 3)]
        multi_page = {"page": 1, "width": 600, "height": 800, "tables": [], "blocks": multi_blocks,
                      "ordered_block_ids": ["top", "bottom", "multi_cap"]}
        multi_figures, multi_order = pe.group_page_figures(multi_page)
        assert len(multi_figures) == 1 and multi_figures[0]["component_count"] == 2
        assert multi_order == ["top", "multi_cap"]
        blocked_page = json.loads(json.dumps(multi_page))
        blocked_page["blocks"].append(text("barrier", "Independent body paragraph. " * 8, [50, 240, 400, 285], 4,
                                           lines=["Independent body paragraph."] * 4))
        blocked_page["ordered_block_ids"].append("barrier")
        blocked_figures, _ = pe.group_page_figures(blocked_page)
        assert len(blocked_figures) == 2
        first_page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "tables": [],
                      "blocks": [text("from", "A sentence that continues", [50, 700, 300, 715], 1)],
                      "ordered_block_ids": ["from"]}
        second_page = {"page": 2, "width": 600, "height": 800, "source_tool": "synthetic", "tables": [],
                       "blocks": [text("intervening_cap", "Figure 3: Intervening caption.", [50, 50, 300, 65], 1),
                                  text("to", "after the caption.", [50, 80, 300, 95], 2)],
                       "ordered_block_ids": ["intervening_cap", "to"]}
        continued = pe.classify_document([first_page, second_page])
        assert [(item["from"], item["to"]) for item in continued["continuations"]] == [("from", "to")]
        appendix_blocks = [
            text("refs", "References", [50, 20, 150, 35], 1, font_size=12, bold_ratio=1),
            text("ref", "A. Author.", [50, 45, 250, 58], 2, font_size=9),
            text("a1", "Appendix for “Paper", [100, 100, 300, 114], 3, font_size=14, bold_ratio=1),
            text("a2", "Deep Bidirectional", [110, 116, 290, 130], 4, font_size=14, bold_ratio=1),
            text("a3", "Language Understanding”", [120, 132, 280, 146], 5, font_size=14, bold_ratio=1),
            text("appendix_body", "Appendix body.", [50, 160, 300, 175], 6, font_size=10)]
        appendix_page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "tables": [],
                         "blocks": appendix_blocks, "ordered_block_ids": [block["block_id"] for block in appendix_blocks]}
        appendix_doc = pe.classify_document([appendix_page])
        appendix = next(section for section in appendix_doc["sections"] if section["title"].startswith("Appendix"))
        assert appendix["title"] == "Appendix for “Paper\nDeep Bidirectional\nLanguage Understanding”"
        assert appendix["block_ids"][:3] == ["a1", "a2", "a3"] and "appendix_body" in appendix["block_ids"]
        unclosed_page = json.loads(json.dumps(appendix_page))
        unclosed_page["blocks"][4]["text"] = "Language Understanding"
        value, ids = pe.extend_unbalanced_appendix_heading(unclosed_page, unclosed_page["blocks"][2])
        assert value == "Appendix for “Paper" and ids == ["a1"]
        vector_blocks = [
            text("vbody", "Body text before the plot.", [50, 400, 300, 420], 1, font_size=10.9),
            text("tick1", "76", [60, 500, 75, 508], 2, font_size=7, kind="footnote"),
            text("tick2", "78", [60, 520, 75, 528], 3, font_size=7, kind="footnote"),
            text("axis", "Pre-training Steps", [100, 550, 220, 560], 4, font_size=7, kind="footnote"),
            text("legend", "BERTBASE (Masked LM)", [120, 570, 260, 580], 5, font_size=8),
            text("vector_cap", "Figure 5: Synthetic vector plot.", [50, 600, 290, 625], 6,
                 font_size=9, kind="footnote")]
        vector_page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "tables": [],
                       "blocks": vector_blocks, "ordered_block_ids": [block["block_id"] for block in vector_blocks]}
        vector_doc = pe.classify_document([vector_page])
        assert len(vector_doc["figures"]) == 1 and vector_doc["figures"][0]["vector"]
        assert set(vector_doc["figures"][0]["text_block_ids"]) == {"tick1", "tick2", "axis", "legend"}
        assert not vector_doc["footnotes"] and "vector_cap" in vector_page["ordered_block_ids"]
        assert not {"tick1", "tick2", "axis", "legend"} & set(vector_page["ordered_block_ids"])
        negative_page = json.loads(json.dumps(vector_page))
        negative_page["blocks"][2]["text"] = "not numeric"
        negative_page["blocks"].append(text("vector_barrier", "Independent prose barrier. " * 10,
                                            [50, 580, 290, 598], 7, font_size=9))
        negative_page["ordered_block_ids"].append("vector_barrier")
        negative_doc = pe.classify_document([negative_page])
        assert not negative_doc["figures"]
        diagram_blocks = [text(f"label{index}", value, [50 + index * 80, 540, 110 + index * 80, 550], index + 1,
                               font_size=8) for index, value in enumerate(("Token", "Segment", "Position", "Embedding"))]
        diagram_blocks.append(text("diagram_cap", "Figure 2: Input representation.", [50, 600, 350, 625], 9, font_size=9))
        diagram_page = {"page": 1, "width": 600, "height": 800, "source_tool": "synthetic", "tables": [],
                        "blocks": diagram_blocks, "ordered_block_ids": [block["block_id"] for block in diagram_blocks]}
        diagram_doc = pe.classify_document([diagram_page])
        assert len(diagram_doc["figures"]) == 1 and diagram_doc["figures"][0]["vector"]
        assert len(diagram_doc["figures"][0]["text_block_ids"]) == 4

    @register("formula_subscript_geometry")
    def test_script_geometry(root: Path) -> None:
        path = root / "scripts.pdf"
        writer = fitz.open(); page = writer.new_page(width=500, height=200)
        page.insert_htmlbox(fitz.Rect(50, 50, 450, 150), "H<sub>2</sub>O and x<sup>2</sup>",
                            css="* {font-family: sans-serif; font-size:14px;}")
        writer.save(path); writer.close()
        reader = fitz.open(path)
        try:
            extracted = pe.extract_fitz_page(reader[0], 1)
        finally:
            reader.close()
        spans = [span for block in extracted["blocks"] if block["kind"] == pe.TEXT for span in block["spans"]]
        assert any(span["text"] == "2" and span["script"] == "subscript" for span in spans), spans
        assert any(span["text"] == "2" and span["script"] == "superscript" for span in spans), spans
        assert any(span["text"].startswith("H") and span["script"] == "baseline" for span in spans)

    @register("cross_page_table_group_and_negative_control")
    def test_table_group(root: Path) -> None:
        make_continued_table(root / "table_group_input" / "continued.pdf")
        result = run_parser(root, "table_group", {"case_id": "table-group", "pdf_path": "continued.pdf", "output_contract": {"tableGroups": {"type": "array"}}})
        doc = document(result)
        assert len(doc["tables"]) == 2 and len(doc["table_groups"]) == 1
        group = doc["table_groups"][0]
        assert group["matrix"] == [["Sample", "Value"], ["A", "1"], ["B", "2"]]
        assert doc["tables"][1]["continuation_of"] == doc["tables"][0]["table_id"]
        assert group["header_rows_removed_from_continuations"] == 1 and result["tableGroups"]
        separate = json.loads(json.dumps(doc))
        separate["table_groups"] = []
        for table in separate["tables"]:
            table.pop("logical_table_id", None); table.pop("continuation_of", None); table.pop("repeated_header_rows", None)
        second = next(page for page in separate["pages"] if page["page"] == 2)
        second["blocks"].append({"kind": pe.TEXT, "page": 2, "block_id": "new_caption", "bbox": [50, 60, 180, 75],
                                 "text": "Table 2 Separate", "source_tool": "synthetic"})
        pe.link_cross_page_tables(separate)
        assert separate["table_groups"] == []

    @register("two_column_running_matter_and_table")
    def test_layout(root: Path) -> None:
        make_basic(root / "layout_input" / "synthetic.pdf")
        result = run_parser(root, "layout", {"case_id": "layout", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}})
        doc = document(result); first = doc["pages"][0]
        by_id = {block["block_id"]: block for block in first["blocks"]}
        texts = [by_id[block_id]["text"] for block_id in first["ordered_block_ids"]]
        left = next(i for i, text in enumerate(texts) if "LEFT_ALPHA" in text)
        right = next(i for i, text in enumerate(texts) if "RIGHT_OMEGA" in text)
        assert left < right and len(doc["headers_footers"]) == 5
        assert doc["tables"][0]["matrix"] == [["Sample", "Value"], ["A", "1.0"], ["B", "2.0"]]
        assert not doc["formulas"]  # LEFT_ALPHA and other identifiers are not formulas.
        assert [author["name"] for author in doc["authors"]] == ["Alice Example"]
        roles = pe.author_role_parts({"lines": ["Google Brain", "avaswani@google.com"]})
        assert roles["name"] is None and roles["affiliations"] == ["Google Brain"] and roles["emails"] == ["avaswani@google.com"]
        grouped = pe.author_role_parts({"lines": ["Google AI Language", "{alice,bob}@example.com"]})
        assert grouped["name"] is None and grouped["affiliations"] == ["Google AI Language"]
        assert grouped["emails"] == ["{alice,bob}@example.com"]
        assert len(doc["footnotes"]) == 1 and "Synthetic author note" in doc["footnotes"][0]["text"]
        assert "Equal contribution" not in doc["abstract"] and "Conference Proceedings" not in doc["abstract"]
        assert (root / "layout_output" / "document_synthetic.review.json").is_file()
        assert len(doc["rendered_previews"]) == 2
        assert any(source.get("claim") == "authors" and source.get("quote") == "Alice Example" for source in result["sources"])

    @register("merged_cells_and_formula_number")
    def test_complex(root: Path) -> None:
        make_complex(root / "complex_input" / "complex.pdf")
        result = run_parser(root, "complex", {"case_id": "complex", "pdf_path": "complex.pdf", "output_contract": {"answer": {"type": "string"}}})
        doc = document(result)
        assert any(span["colspan"] == 2 for span in doc["tables"][0]["spans"])
        formula = next(item for item in doc["formulas"] if "E = mc" in item["text"])
        assert formula["number"] == "(3)" and formula["number_block_id"]
        assert formula["text"] == "E = mc^2+ 1" and len(formula["fragment_block_ids"]) == 2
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
        author_sources = [item for item in result["sources"] if item.get("claim") == "authors"]
        assert len(author_sources) == 2 and len({item["artifact"] for item in author_sources}) == 2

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
        contract = {"type": "object", "$defs": {"titleText": {"type": "string"}, "names": {"type": "array", "items": {"type": "string"}}}, "properties": {"title": {"$ref": "#/$defs/titleText"}, "abstract": {"type": "string"}, "tables": {"type": "array"}, "authors": {"$ref": "#/$defs/names"}, "pages": {"type": ["array", "null"]}}}
        result = run_parser(root, "pages", {"case_id": "pages", "pdf_path": "synthetic.pdf", "output_contract": contract}, ["--pages", "1"])
        assert result["document"]["source_page_count"] == 2 and result["document"]["selected_pages"] == [1]
        assert result["title"] == "A Synthetic Two Column Study" and result["abstract"]
        assert result["authors"] and all(isinstance(author, str) for author in result["authors"])
        assert isinstance(result["pages"], list) and result["pages"][0]["page"] == 1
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
        assert pe.is_table_caption_text("Table 2: SQuAD results.")
        assert not pe.is_table_caption_text("Table 2 shows top leaderboard entries.")
        prefixed = {"caption_relation": "above", "page": 1, "matrix": [
            ["this is a long prose row with many words that must not be interpreted as a scientific table before the actual numeric results"] * 3,
            ["another long prose row contains enough words to establish that it is ordinary paragraph content before the actual numeric results"] * 3,
            ["a third long prose row confirms that the candidate includes a paragraph prefix rather than a table header"] * 3,
            ["System", "Dev", "Test"], ["Model A", "81.2", "82.0"], ["Model B", "83.4", "84.1"]],
            "cells": [], "bbox": [0, 0, 100, 100], "note": ""}
        trimmed = pe.trim_above_table_prose(prefixed)
        assert trimmed["n_rows"] == 3 and trimmed["matrix"][0] == ["System", "Dev", "Test"]
        sparse = {"source_tool": "pymupdf-text-above-candidate", "page": 1, "matrix": [["", "H1", "H2"], ["", "", ""], ["", "A", "1"]],
                  "cells": [{"row": 0, "col": 1, "bbox": [1, 1, 2, 2]}, {"row": 2, "col": 2, "bbox": [2, 2, 3, 3]}],
                  "spans": [{"row": 0, "col": 1}], "bbox": [0, 0, 4, 4], "note": ""}
        pruned = pe.prune_empty_table_grid(sparse)
        assert pruned["matrix"] == [["H1", "H2"], ["A", "1"]] and pruned["spans"] == []
        assert [(c["row"], c["col"]) for c in pruned["cells"]] == [(0, 0), (1, 1)]
        numeric_doc = fitz.open()
        numeric_page = numeric_doc.new_page(width=400, height=180)
        rights = [90, 120, 145, 180, 225, 260, 300]
        numeric_page.insert_text((85, 45), "Hyperparams", fontsize=9)
        numeric_page.insert_text((220, 45), "Dev Set Accuracy", fontsize=9)
        rows = [["3", "768", "12", "5.84", "77.9", "79.8", "88.4"],
                ["24", "1024", "16", "3.23", "86.6", "87.8", "93.7"]]
        centers = [right - sum(fitz.get_text_length(row[col], fontsize=9) for row in rows) / 4
                   for col, right in enumerate(rights)]
        for center, label in zip(centers, ["#L", "#H", "#A", "LM (ppl)", "MNLI-m", "MRPC", "SST-2"]):
            numeric_page.insert_text((center - fitz.get_text_length(label, fontsize=9) / 2, 65), label, fontsize=9)
        for y, values in ((85, rows[0]), (105, rows[1])):
            for right, label in zip(rights, values):
                numeric_page.insert_text((right - fitz.get_text_length(label, fontsize=9), y), label, fontsize=9)
        raw_matrix = [["Hyperparams", "", "Dev Set Accuracy", "", ""],
                      ["#L", "#H #A", "LM", "MNLI-m", "MRPC SST-2"],
                      ["3", "768 12", "5.84", "77.9", "79.8 88.4"],
                      ["24 1", "024 16", "3.23", "86.6", "87.8 93.7"]]
        raw_table = {"source_tool": "pymupdf-text-above-candidate", "caption_relation": "above", "page": 1,
                     "bbox": [50, 30, 350, 115], "n_rows": 4, "n_cols": 5, "matrix": raw_matrix,
                     "cells": [{"row": row, "col": 0, "bbox": [50, y0, 350, y1]}
                               for row, (y0, y1) in enumerate(((35, 50), (55, 70), (75, 90), (95, 110)))]}
        rebuilt = pe.rebuild_numeric_aligned_table(raw_table, numeric_page, [])
        assert rebuilt and rebuilt["n_cols"] == 7 and rebuilt["matrix"][-1] == rows[1]
        assert rebuilt["matrix"][1] == ["#L", "#H", "#A", "LM (ppl)", "MNLI-m", "MRPC", "SST-2"], rebuilt["matrix"]
        assert [span["colspan"] for span in rebuilt["spans"]] == [4, 3]
        blank = json.loads(json.dumps(raw_table))
        blank["matrix"][1][2] = "Missing"
        blank["matrix"][2][2] = blank["matrix"][3][2] = ""
        assert pe.rebuild_numeric_aligned_table(blank, numeric_page, []) is None
        for right, label in ((rights[0], "6"), (rights[2], "4.68")):
            numeric_page.insert_text((right - fitz.get_text_length(label, fontsize=9), 125), label, fontsize=9)
        sparse_row = json.loads(json.dumps(raw_table))
        sparse_row["bbox"][3] = 135
        sparse_row["n_rows"] = 5
        sparse_row["matrix"].append(["6", "", "4.68", "", ""])
        sparse_row["cells"].append({"row": 4, "col": 0, "bbox": [50, 115, 350, 130]})
        with_gap = pe.rebuild_numeric_aligned_table(sparse_row, numeric_page, [])
        assert with_gap["matrix"][4] == ["6", "", "4.68", "", "", "", ""], with_gap["matrix"][4]
        gap = next(item for item in with_gap["numeric_row_gaps"] if item["row"] == 4)
        assert gap["missing_columns"] == [1, 3, 4, 5, 6]
        assert with_gap["n_rows"] == 5 and all(any(row) for row in with_gap["matrix"][2:])
        assert all(sum(cell["row"] == row for cell in with_gap["cells"]) == 7 for row in (2, 3, 4))
        repeated = "88.4"
        numeric_page.insert_text((rights[-1] - fitz.get_text_length(repeated, fontsize=9), 88), repeated, fontsize=9)
        with_duplicate = pe.rebuild_numeric_aligned_table(raw_table, numeric_page, [])
        assert with_duplicate is None
        assert raw_table["matrix"][2][-1] == "79.8 88.4"
        source_multi = json.loads(json.dumps(raw_table))
        source_multi["matrix"][2][0] = "3 768 12 5.84 77.9 79.8 88.4 88.4"
        accepted_multi = pe.rebuild_numeric_aligned_table(source_multi, numeric_page, [])
        assert accepted_multi and accepted_multi["numeric_multi_value_cells"]
        multi_cell = accepted_multi["numeric_multi_value_cells"][0]
        assert [token["text"] for token in multi_cell["tokens"]] == ["88.4", "88.4"]
        assert multi_cell["source_cell"] == {"row": 2, "col": 0}
        stored = next(cell for cell in accepted_multi["cells"] if cell["row"] == 2 and cell["col"] == 6)
        assert stored["value_kind"] == "multi_value" and stored["value_status"] == "source_preserved"
        numeric_doc.close()
        header_doc = fitz.open()
        header_page = header_doc.new_page(width=300, height=150)
        for x, label in ((52, "System"), (150, "Dev"), (168, "F1"), (210, "Test"), (235, "F1")):
            header_page.insert_text((x, 45), label, fontsize=9)
        for x, label in ((52, "ELMo"), (85, "(Peters)"), (150, "95.7"), (210, "92.2")):
            header_page.insert_text((x, 65), label, fontsize=9)
        for x, label in ((52, "CVT"), (160, "-"), (210, "92.6")):
            header_page.insert_text((x, 85), label, fontsize=9)
        cropped = {"caption_relation": "above", "source_tool": "pymupdf-text-above-candidate", "page": 1,
                   "bbox": [65, 55, 240, 88], "n_rows": 2, "n_cols": 3,
                   "matrix": [["LMo (Peters)", "95.7", "92.2"], ["CVT", "-", "92.6"]],
                   "cells": [{"row": row, "col": col, "bbox": box, "text": text, "covered": False}
                             for row, boxes in enumerate((([65,55,120,68], [150,55,180,68], [210,55,240,68]),
                                                          ([65,75,120,88], [150,75,180,88], [210,75,240,88])))
                             for col, (box, text) in enumerate(zip(boxes, ["LMo (Peters)" if row == 0 else "CVT", "95.7" if row == 0 else "-", "92.2" if row == 0 else "92.6"]))]}
        repaired_header = pe.repair_left_clipped_cells(cropped, header_page)
        assert repaired_header and repaired_header["matrix"][0][0] == "ELMo (Peters)"
        recovered_header = pe.recover_system_table_header(repaired_header, header_page, [])
        assert recovered_header and recovered_header["n_rows"] == 3
        assert recovered_header["matrix"][0] == ["System", "Dev F1", "Test F1"]
        assert [span["colspan"] for span in recovered_header["spans"]] == [1, 1, 1]
        assert recovered_header["matrix"][1][0] == "ELMo (Peters)"
        header_page.insert_text((52, 105), "Feature-based approach (BERTBASE)", fontsize=9)
        multiline_crop = {"caption_relation": "above", "page": 1, "bbox": [65, 95, 240, 108],
                          "matrix": [["ature-based approach\n(BERTBASE)"]],
                          "cells": [{"row": 0, "col": 0, "bbox": [65, 95, 240, 108],
                                     "text": "ature-based approach\n(BERTBASE)"}]}
        multiline_repaired = pe.repair_left_clipped_cells(multiline_crop, header_page)
        assert multiline_repaired and multiline_repaired["matrix"][0][0] == "Feature-based approach (BERTBASE)"
        subscript_crop = json.loads(json.dumps(multiline_crop))
        subscript_crop["matrix"][0][0] = "ature-based approach (BERT )\nBASE"
        subscript_crop["cells"][0]["text"] = subscript_crop["matrix"][0][0]
        assert pe.repair_left_clipped_cells(subscript_crop, header_page) is None
        wrong_parenthesis = json.loads(json.dumps(multiline_crop))
        wrong_parenthesis["matrix"][0][0] = "ature-based approach (BET )\nBASE"
        wrong_parenthesis["cells"][0]["text"] = wrong_parenthesis["matrix"][0][0]
        assert pe.repair_left_clipped_cells(wrong_parenthesis, header_page) is None
        single_page = header_doc.new_page(width=400, height=160)
        single_page.insert_text((190, 35), "Dev Set", fontsize=9)
        centers = [60, 120, 160, 200, 240, 280]
        matrix = [["Tasks", "MNLI-m", "QNLI", "MRPC", "SST-2", "SQuAD"],
                  ["", "(Acc)", "(Acc)", "(Acc)", "(Acc)", "(F1)"],
                  ["BERT", "84.4", "88.4", "86.7", "92.7", "88.5"]]
        cells = [{"row": row, "col": col, "bbox": [center - 10, 50 + row * 20, center + 10, 60 + row * 20],
                  "text": matrix[row][col], "covered": False}
                 for row in range(3) for col, center in enumerate(centers)]
        single_table = {"caption_relation": "above", "source_tool": "pymupdf-text-above-candidate", "page": 1,
                        "bbox": [50, 45, 350, 120], "n_rows": 3, "n_cols": 6, "matrix": matrix,
                        "cells": cells, "spans": [], "note": ""}
        single_recovered = pe.recover_single_group_table_header(single_table, single_page, [])
        assert single_recovered and single_recovered["n_rows"] == 4
        assert single_recovered["matrix"][0] == ["", "Dev Set", "", "", "", ""]
        assert single_recovered["spans"][0]["col"] == 1 and single_recovered["spans"][0]["colspan"] == 5
        random_page = header_doc.new_page(width=400, height=160)
        random_page.insert_text((190, 35), "Random Set", fontsize=9)
        assert pe.recover_single_group_table_header(single_table, random_page, []) is None
        header_doc.close()
        fragment_doc = fitz.open()
        fragment_page = fragment_doc.new_page(width=300, height=150)
        for x, label in ((52, "System"), (150, "F1"), (210, "Test"), (235, "F1")):
            fragment_page.insert_text((x, 45), label, fontsize=9)
        fragmented = pe.recover_system_table_header(repaired_header, fragment_page, [])
        assert fragmented and fragmented["matrix"][0] == ["System", "F1", "Test F1"], fragmented
        assert fragmented["header_recovery"]["missing_groups"] == ["Dev"]
        assert not fragmented["cells"][1]["covered"] and "Dev" not in fragmented["matrix"][0]
        fragment_doc.close()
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
        prose = {"text": "We used a beam size of 21 and alpha = 0.3 for both WSJ only and the semi-supervised setting with input length + 300.",
                 "lines": ["two line synthetic parameter prose", "with operators but no mathematical font"], "page": 1, "block_id": "prose",
                 "bbox": [50, 100, 300, 125], "fonts": ["Times"], "spans": [], "source_tool": "synthetic"}
        assert pe.formula_record(prose) is None

    @register("benchmark_metric_guards")
    def test_metric_guards(root: Path) -> None:
        pages = [{"page": 1, "width": 600, "height": 800, "blocks": [
            {"block_id": "n", "text": "1", "bbox": [50, 100, 60, 110]},
            {"block_id": "h", "text": "Introduction", "bbox": [65, 100, 150, 110]},
            {"block_id": "b", "text": "Body text", "bbox": [50, 130, 200, 140]}]}]
        annotation = [{"page": 1, "before": "1 Introduction", "after": "Body text"}]
        ordered = {"reading_order": [{"page": 1, "block_ids": ["n", "h", "b"]}]}
        metrics = eb.reading_metrics(annotation, ordered, pages)
        assert metrics["correct_pairs"] == 1 and metrics["details"][0]["before_blocks"] == ["n", "h"]
        reversed_order = {"reading_order": [{"page": 1, "block_ids": ["b", "n", "h"]}]}
        assert eb.reading_metrics(annotation, reversed_order, pages)["correct_pairs"] == 0
        extra = eb.table_metrics([["ok"]], {"tables": [{"matrix": [["ok", "extra"]]}]})
        assert extra["correct_cells"] == 1 and extra["checked_cells"] == 2 and not extra["shape_exact"]
        assert eb.formula_metrics({}, {"formulas": []})["mean_raw_character_similarity"] is None

    @register("deadline_checkpoint")
    def test_deadline(root: Path) -> None:
        make_basic(root / "deadline_input" / "synthetic.pdf")
        result = run_parser(root, "deadline", {"case_id": "deadline", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}}, ["--budget-seconds", "0.001"])
        assert result["status"] == "partial" and result["metrics"]["processed_pages"] == 0

    @register("no_document_is_honest")
    def test_missing(root: Path) -> None:
        result = run_parser(root, "missing", {"case_id": "missing", "pdf_path": "absent.pdf", "output_contract": {"answer": {"type": "string"}}})
        assert result["status"] == "cannot_determine" and result["metrics"]["pages"] == 0

    passed = []; failed = []
    with tempfile.TemporaryDirectory(prefix="pdf-evidence-self-test-") as temporary:
        root = Path(temporary)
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
