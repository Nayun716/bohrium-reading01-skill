#!/usr/bin/env python3
"""Compute public-paper parsing comparisons; never estimates platform scores."""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf as fitz

from case_io import load_json, validate_result, write_json


def canon(text: Any) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", str(text or "")) if not char.isspace()).casefold()


def table_canon(text: Any) -> str:
    return canon(text).replace("_", "")


def block_pages(result: dict[str, Any], label: str) -> list[dict[str, Any]]:
    entries = result.get("reading_order", [])
    if label == "baseline" and entries and isinstance(entries[0], dict) and entries[0].get("block_id"):
        with fitz.open(args_global.pdf) as pdf:
            pages = []
            for page_number in result.get("requested_pages", sorted({entry["page"] for entry in entries})):
                blocks = [{"block_id": entry["block_id"], "text": entry.get("text", ""),
                           "bbox": entry.get("bbox") or entry.get("bbox_pdf_points"),
                           "kind": entry.get("type", "text")} for entry in entries if entry.get("page") == page_number]
                pages.append({"page": page_number, "height": float(pdf[page_number - 1].rect.height), "blocks": blocks})
            return pages
    if label == "baseline":
        directory = Path(args_global.baseline).parent
        inventory_path = directory / "block_inventory.json"
        if not inventory_path.exists():
            inventory_path = directory / "baseline_block_inventory.json"
        if inventory_path.exists():
            inventory = load_json(inventory_path)
            return inventory["pages"]
    return result["document"]["pages"]


def block_maps(pages: list[dict[str, Any]]) -> dict[tuple[int, str], str]:
    return {(page["page"], block["block_id"]): block.get("text", "")
            for page in pages for block in page["blocks"]}


def reading_blocks(result: dict[str, Any]) -> list[tuple[int, str]]:
    flattened = []
    for entry in result.get("reading_order", []):
        if entry.get("block_id"):
            flattened.append((entry["page"], entry["block_id"]))
            continue
        ids = entry.get("block_ids") or entry.get("ordered_block_ids") or []
        flattened.extend((entry["page"], block_id) for block_id in ids)
    return flattened


def locate(needle: str, page: int, order: list[tuple[int, str]], texts: dict[tuple[int, str], str]) -> dict[str, Any] | None:
    """Locate a phrase in one block or up to four adjacent same-page blocks."""
    target = canon(needle)
    if not target:
        return None
    for start_index, key in enumerate(order):
        if key[0] != page:
            continue
        combined = ""; character_map = []
        for index in range(start_index, min(start_index + 4, len(order))):
            current = order[index]
            if current[0] != page:
                break
            text = canon(texts.get(current, ""))
            combined += text
            character_map.extend((index, offset) for offset in range(len(text)))
            position = combined.find(target)
            if position >= 0:
                start = character_map[position]
                end_character = character_map[position + len(target) - 1]
                end = (end_character[0], end_character[1] + 1)
                block_ids = list(dict.fromkeys(item[1] for item in order[start_index:end[0] + 1]))
                return {"start": start, "end": end, "block_ids": block_ids}
    return None


def reading_metrics(annotation: list[dict[str, Any]], result: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    order = reading_blocks(result); texts = block_maps(pages); details = []
    for pair in annotation:
        before = locate(pair["before"], pair["page"], order, texts)
        after = locate(pair["after"], pair["page"], order, texts)
        passed = bool(before and after and before["end"] <= after["start"] and before["start"] < after["start"])
        details.append({**pair, "before_blocks": before["block_ids"] if before else [],
                        "after_blocks": after["block_ids"] if after else [], "passed": passed})
    correct = sum(item["passed"] for item in details)
    arxiv_in_body = any(key in set(order) and "arxiv:" in texts.get(key, "").casefold() for key in texts)
    objects = {(page["page"], block["block_id"]): (page, block) for page in pages for block in page["blocks"]}
    page_number_entries = 0
    for key in order:
        page, block = objects.get(key, ({}, {}))
        bbox = block.get("bbox") or block.get("bbox_pt")
        height = page.get("height") or page.get("height_pt") or 0
        if bbox and height and texts.get(key, "").strip() == str(key[0]) and bbox[1] > height * 0.92:
            page_number_entries += 1
    all_blocks = [block for page in pages for block in page["blocks"]]
    located_blocks = sum(bool(block.get("bbox") or block.get("bbox_pt")) for block in all_blocks)
    return {"checked_pairs": len(details), "correct_pairs": correct,
            "rate": correct / len(details) if details else None, "details": details,
            "reading_entries": len(order), "distinct_reading_blocks": len(set(order)),
            "arxiv_margin_stamp_in_reading_order": arxiv_in_body,
            "numeric_page_number_entries_in_reading_order": page_number_entries,
            "blocks_with_bbox": located_blocks, "blocks_total": len(all_blocks),
            "bbox_coverage": located_blocks / len(all_blocks) if all_blocks else None}


def author_names(result: dict[str, Any]) -> list[str]:
    names = []
    for author in result.get("authors", []):
        if author.get("name"):
            names.append(author["name"])
        else:
            names.append(re.sub(r"[∗*†‡]", "", author.get("text", "").splitlines()[0]).strip())
    return names


def table_matrix(result: dict[str, Any]) -> list[list[str]]:
    if not result.get("tables"):
        return []
    table = result["tables"][0]
    if table.get("matrix"):
        return table["matrix"]
    if table.get("headers"):
        return [table["headers"]] + [row.get("cells", []) if isinstance(row, dict) else row for row in table.get("rows", [])]
    return [table.get("columns", [])] + table.get("rows", [])


def table_metrics(expected: list[list[str]], result: dict[str, Any]) -> dict[str, Any]:
    matrix = table_matrix(result); details = []
    for row, expected_row in enumerate(expected):
        for col, value in enumerate(expected_row):
            observed = matrix[row][col] if row < len(matrix) and col < len(matrix[row]) else None
            details.append({"row": row, "col": col, "expected": value, "observed": observed,
                            "passed": observed is not None and table_canon(value) == table_canon(observed)})
    expected_coordinates = {(row, col) for row, values in enumerate(expected) for col in range(len(values))}
    for row, values in enumerate(matrix):
        for col, observed in enumerate(values):
            if (row, col) not in expected_coordinates:
                details.append({"row": row, "col": col, "expected": None, "observed": observed,
                                "passed": False, "reason": "unexpected extra cell"})
    correct = sum(item["passed"] for item in details)
    observed_shape = [len(matrix), max((len(row) for row in matrix), default=0)]
    expected_shape = [len(expected), max((len(row) for row in expected), default=0)]
    shape_exact = len(matrix) == len(expected) and all(
        row < len(matrix) and len(matrix[row]) == len(values) for row, values in enumerate(expected))
    return {"checked_cells": len(details), "correct_cells": correct,
            "rate": correct / len(details) if details else None,
            "observed_shape": observed_shape, "expected_shape": expected_shape,
            "shape_exact": shape_exact, "unexpected_cells": len(details) - len(expected_coordinates),
            "cells": details,
            "note": "Cell comparison accepts NFKC-equivalent typography and ignores whitespace/underscore markup; unexpected cells fail. Raw formula fidelity is separate."}


def select_formula(result: dict[str, Any], key: str) -> dict[str, Any] | None:
    formulas = result.get("formulas", [])
    if key.startswith("("):
        return next((item for item in formulas if (item.get("number") or item.get("formula_number")) == key), None)
    for item in formulas:
        text = item.get("text") or item.get("source_text", "")
        if text.startswith("PE"):
            lines = [line for line in text.splitlines() if line.strip()]
            matching = [line for line in lines if (key == "PE_even") == ("2i)" in line.replace(" ", "") and "2i+" not in line.replace(" ", ""))]
            if matching:
                selected = dict(item)
                selected["text"] = matching[0]
                return selected
    return None


def formula_text(result: dict[str, Any], item: dict[str, Any]) -> str:
    group = item.get("display_group_id")
    if group:
        fragments = [f for f in result["formulas"] if f.get("display_group_id") == group]
        return "".join(f.get("text", "") for f in sorted(fragments, key=lambda f: f.get("fragment_index", 0)))
    return item.get("text") or item.get("source_text", "")


def formula_metrics(expected: dict[str, str], result: dict[str, Any]) -> dict[str, Any]:
    details = []
    for key, reference in expected.items():
        item = select_formula(result, key)
        observed = formula_text(result, item) if item else ""
        similarity = difflib.SequenceMatcher(None, canon(reference), canon(observed)).ratio() if observed else 0.0
        details.append({"key": key, "found": bool(item), "number": (item.get("number") or item.get("formula_number")) if item else None,
                        "number_block_id": item.get("number_block_id") if item else None,
                        "expected": reference, "observed": observed,
                        "raw_character_similarity": similarity,
                        "latex": item.get("latex") if item else None})
    return {"checked": len(details), "found": sum(item["found"] for item in details),
            "mean_raw_character_similarity": sum(item["raw_character_similarity"] for item in details) / len(details) if details else None,
            "numbered_equations_present": sum(item["number"] == item["key"] for item in details if item["key"].startswith("(")),
            "numbered_equations_attached": sum(item["number"] == item["key"] and bool(item["number_block_id"]) for item in details if item["key"].startswith("(")),
            "details": details,
            "note": "Raw fidelity removes whitespace only after NFKC; added markup and missing glyphs affect similarity. This is not a semantic formula score."}


def abstract_reference(pdf: Path) -> str:
    doc = fitz.open(pdf)
    try:
        for block in doc[0].get_text("blocks", sort=False):
            if block[4].strip().startswith("The dominant sequence transduction"):
                return block[4].strip()
        raise ValueError("Annotated abstract source block was not found.")
    finally:
        doc.close()


def runtime_record(database: Path, session_id: str) -> dict[str, Any]:
    con = sqlite3.connect("file:" + database.resolve().as_posix() + "?mode=ro", uri=True)
    try:
        created, updated = con.execute("SELECT created_at,updated_at FROM sessions WHERE id=?", (session_id,)).fetchone()
        calls = con.execute("SELECT count(*) FROM events WHERE session_id=? AND type='model/call-end'", (session_id,)).fetchone()[0]
        return {"session_id": session_id, "elapsed_s": round((updated-created)/1000, 3),
                "model_call_end_events": calls, "within_900_s": (updated-created)/1000 <= 900,
                "within_64_calls": calls <= 64}
    finally:
        con.close()


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    baseline = load_json(args.baseline); skill = load_json(args.skill)
    if not skill.get("document", {}).get("pages"):
        document_path = Path(args.skill).with_name("skill_document.json")
        if document_path.exists():
            skill["document"] = load_json(document_path)
            if not skill["document"].get("pages"):
                pages = []
                for name in ("skill_pages_1_3.json", "skill_pages_4_6.json"):
                    pages.extend(load_json(document_path.with_name(name)))
                skill["document"]["pages"] = pages
    annotations = load_json(args.annotations); case = load_json(args.case)
    output = {"experiment": "Development-only public-paper comparison; not a platform benchmark or fixed-case answer.",
              "case_id": case["case_id"], "baseline": {}, "skill": {}}
    reference_abstract = abstract_reference(Path(args.pdf))
    for label, result in (("baseline", baseline), ("skill", skill)):
        pages = block_pages(result, label)
        errors, warnings = validate_result(case, result)
        output[label] = {
            "status": result.get("status"),
            "title_exact": canon(result.get("title")) == canon(annotations["title"]),
            "authors": {"expected": annotations["authors"], "observed": author_names(result),
                        "exact_set_match": set(author_names(result)) == set(annotations["authors"]),
                        "exact_order_match": [canon(name) for name in author_names(result)] == [canon(name) for name in annotations["authors"]],
                        "count": len(author_names(result))},
            "abstract_exact": canon(result.get("abstract")) == canon(reference_abstract),
            "reading_order": reading_metrics(annotations["reading_order_pairs"], result, pages),
            "table_1": table_metrics(annotations["table_1"], result),
            "formulas": formula_metrics(annotations["formula_texts"], result),
            "contract": {"valid": not errors, "errors": errors, "warnings": warnings},
            "sources": len(result.get("sources", [])),
        }
    if args.database:
        output["runtime"] = {
            "baseline": runtime_record(Path(args.database), args.baseline_session_id),
            "skill": runtime_record(Path(args.database), args.skill_session_id),
            "model": "kimi-k3.1-pro (latest parent selection; child sessions inherit without their own model/selection event)"
        }
        output["runtime"]["skill_minus_baseline_s"] = round(output["runtime"]["skill"]["elapsed_s"] - output["runtime"]["baseline"]["elapsed_s"], 3)
    runtime_note = "Runtime was not supplied; no efficiency claim is made."
    if "runtime" in output:
        runtime = output["runtime"]
        runtime_note = (f"Skill elapsed {runtime['skill']['elapsed_s']} s versus baseline {runtime['baseline']['elapsed_s']} s; "
                        f"within_900_s={runtime['skill']['within_900_s']}. One run does not establish an efficiency gain.")
    output["adverse_and_unmeasured"] = [
        runtime_note,
        "Reviewed outputs can contain agent corrections; these metrics do not isolate automatic borderless-table detector accuracy.",
        "Skill formulas retain raw fragments and do not infer LaTeX; baseline normalized formulas can be more readable but less verbatim.",
        "One run per condition does not estimate variance. Other layouts, disciplines, languages, scans, full documents, and platform fixed cases remain unmeasured."
    ]
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True); parser.add_argument("--annotations", required=True)
    parser.add_argument("--pdf", required=True); parser.add_argument("--baseline", required=True); parser.add_argument("--skill", required=True)
    parser.add_argument("--output", required=True); parser.add_argument("--database")
    parser.add_argument("--baseline-session-id"); parser.add_argument("--skill-session-id")
    global args_global
    args_global = parser.parse_args()
    if args_global.database and not (args_global.baseline_session_id and args_global.skill_session_id):
        parser.error("Runtime extraction requires both comparison session IDs.")
    report = evaluate(args_global)
    write_json(args_global.output, report)
    print(json.dumps({"output": args_global.output,
                      "baseline": {key: report["baseline"][key] for key in ("title_exact", "abstract_exact")},
                      "skill": {key: report["skill"][key] for key in ("title_exact", "abstract_exact")},
                      "runtime": report.get("runtime")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
