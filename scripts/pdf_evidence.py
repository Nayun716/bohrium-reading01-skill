#!/usr/bin/env python3
"""Deterministic, evidence-indexed PDF extraction with explicit degradation."""
from __future__ import annotations

import argparse
import html
import hashlib
import importlib.metadata
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

from case_io import add_change, add_uncertainty, contract_document, contract_specs, effective_field_schema, initial_result, load_json, utc_now, value_spec_errors, write_json

try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz  # type: ignore
    except ImportError:
        fitz = None  # type: ignore

TEXT = "text"
CAPTION_RE = re.compile(r"^(?:fig(?:ure)?|table|图|表)\s*[A-Za-z]?\d+", re.I)
HEADING_RE = re.compile(r"^((?:\d+\.)*\d+)(?:\.)?\s+(.{1,160})$", re.S)
ABSTRACT_RE = re.compile(r"^(?:abstract|摘要)\s*[:：]?\s*(.*)$", re.I | re.S)
REFERENCES_RE = re.compile(r"^(?:references|bibliography|参考文献)\s*$", re.I)
FORMULA_NO_RE = re.compile(r"(?:\(|［|\[)\d+(?:[.\-–]\d+)*(?:\)|］|\])\s*$")
UNREADABLE_RE = re.compile(r"\ufffd|\(cid:\d+\)|[\x00-\x08\x0b\x0c\x0e-\x1f]")
AFFILIATION_RE = re.compile(
    r"university|institute|department|laboratory|college|academy|research|centre|center|school|hospital|brain|大学|学院|研究所|实验室|研究院",
    re.I)
COMMON_HEADINGS = {
    "introduction": 1, "background": 1, "methods": 1, "methodology": 1,
    "materials and methods": 1, "results": 1, "discussion": 1,
    "results and discussion": 1, "conclusion": 1, "conclusions": 1,
    "acknowledgements": 1, "acknowledgments": 1, "keywords": 1,
}


class DeadlineExceeded(RuntimeError):
    pass


def check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise DeadlineExceeded("The configured extraction time budget is exhausted.")


def remaining_seconds(deadline: float | None, cap: float) -> float:
    if deadline is None:
        return cap
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise DeadlineExceeded("The configured extraction time budget is exhausted.")
    return max(0.1, min(cap, remaining))


def normalized(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def running_key(value: str) -> str:
    return re.sub(r"\d+", "#", normalized(value)).casefold()


def clean_bbox(value: Any) -> list[float] | None:
    if value is None:
        return None
    return [round(float(item), 3) for item in value]


def union_bbox(items: list[list[float]]) -> list[float] | None:
    if not items:
        return None
    return [min(b[0] for b in items), min(b[1] for b in items),
            max(b[2] for b in items), max(b[3] for b in items)]


def command_version(command: str | None, args: list[str] | None = None) -> str | None:
    if not command:
        return None
    try:
        proc = subprocess.run([command] + (args or ["--version"]), capture_output=True,
                              text=True, timeout=15, errors="replace")
        return (proc.stdout or proc.stderr).splitlines()[0].strip()
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def environment_info() -> dict[str, Any]:
    packages = {}
    for name in ("pymupdf", "pypdf", "pdfplumber", "Pillow", "pytesseract"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    return {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "packages": packages,
        "pdftotext": {"path": shutil.which("pdftotext"), "version": command_version(shutil.which("pdftotext"), ["-v"])},
        "pdftoppm": {"path": shutil.which("pdftoppm"), "version": command_version(shutil.which("pdftoppm"), ["-v"])},
        "tesseract": {"path": shutil.which("tesseract"), "version": command_version(shutil.which("tesseract"))},
    }


def discover_pdfs(case: Any, input_root: Path) -> list[Path]:
    candidates: list[Path] = []
    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str) and value.lower().split("?")[0].endswith(".pdf"):
            raw = Path(value)
            candidates.append(raw if raw.is_absolute() else input_root / raw)
    def resolve(items: list[Path]) -> list[Path]:
        unique = []
        seen = set()
        for candidate in items:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if resolved.is_file() and str(resolved) not in seen:
                seen.add(str(resolved))
                unique.append(resolved)
        return unique
    visit(case)
    primary = resolve(candidates)
    if primary:
        return primary
    # An invalid explicit reference must not hide a real input PDF.
    if input_root.exists():
        fallback = list(input_root.rglob("*.pdf")) + list(input_root.rglob("*.PDF"))
        return resolve(fallback)
    return []


def parse_page_list(value: Any) -> list[int] | None:
    """Parse explicit one-based page selections; None means the full document."""
    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        value = [value]
    if isinstance(value, list):
        if any(not isinstance(item, int) or isinstance(item, bool) for item in value):
            raise ValueError("Page lists must contain integers only; fractional and Boolean entries are invalid.")
        pages = sorted(set(value))
    elif isinstance(value, str):
        pages = []
        for part in value.split(","):
            match = re.fullmatch(r"\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*", part)
            if not match:
                raise ValueError(f"Invalid page selection component: {part!r}")
            start = int(match.group(1)); end = int(match.group(2) or start)
            if end < start:
                raise ValueError(f"Descending page range: {part!r}")
            pages.extend(range(start, end + 1))
        pages = sorted(set(pages))
    else:
        raise ValueError("Page selection must be a page number, list, or range string.")
    if not pages or pages[0] < 1:
        raise ValueError("Page numbers are one-based and the selection cannot be empty.")
    return pages


def requested_pages(case: Any, override: str | None = None) -> list[int] | None:
    if override:
        return parse_page_list(override)
    if not isinstance(case, dict):
        return None
    for container in (case, case.get("input", {})):
        if not isinstance(container, dict):
            continue
        for key in ("pages", "page_numbers", "pageNumbers"):
            if key in container:
                return parse_page_list(container[key])
        for key in ("page_range", "pageRange"):
            if key in container:
                value = container[key]
                if isinstance(value, list) and len(value) == 2:
                    return parse_page_list(f"{value[0]}-{value[1]}")
                return parse_page_list(value)
    return None


def safe_pdf_stem(pdf_path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", pdf_path.stem) or "document"


def artifact_file(prefix: Path, extension: str) -> Path:
    """Append an artifact extension without truncating dotted document stems."""
    return prefix.with_name(prefix.name + extension)


def unique_pdf_stems(pdf_paths: list[Path]) -> dict[Path, str]:
    counts: dict[str, int] = {}
    for path in pdf_paths:
        base = safe_pdf_stem(path)
        counts[base] = counts.get(base, 0) + 1
    result = {}
    for path in pdf_paths:
        base = safe_pdf_stem(path)
        if counts[base] > 1:
            digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:8]
            result[path] = f"{base}_{digest}"
        else:
            result[path] = base
    return result


def markdown_table(matrix: list[list[str]]) -> str:
    if not matrix:
        return ""
    width = max(len(row) for row in matrix)
    rows = [row + [""] * (width - len(row)) for row in matrix]
    def esc(cell: str) -> str:
        return cell.replace("|", "\\|").replace("\n", "<br>")
    lines = ["| " + " | ".join(esc(cell) for cell in rows[0]) + " |",
             "| " + " | ".join("---" for _ in range(width)) + " |"]
    lines.extend("| " + " | ".join(esc(cell) for cell in row) + " |" for row in rows[1:])
    return "\n".join(lines)


def html_table(matrix: list[list[str]]) -> str:
    rows = []
    for row in matrix:
        cells = "".join("<td>" + html.escape(cell).replace("\n", "<br>") + "</td>" for cell in row)
        rows.append("<tr>" + cells + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def refine_borderless_table(table: dict[str, Any], blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Recover regular borderless grids from complete cell-text blocks, not word-width cuts."""
    if table.get("source_tool") not in {"pymupdf-text-candidate", "pymupdf-text-above-candidate"}:
        return None
    source = [block for block in blocks if block.get("kind") == "table_cell_text"
              and block.get("superseded_by") == table["table_id"] and block.get("bbox")
              and normalized(block.get("text", ""))]
    if len(source) < 6:
        return None
    def row_y(block: dict[str, Any]) -> float:
        baselines = [span["bbox"][3] for span in block.get("spans", [])
                     if span.get("script") == "baseline" and span.get("bbox")]
        return statistics.median(baselines) if baselines else (block["bbox"][1] + block["bbox"][3]) / 2
    rows: list[list[dict[str, Any]]] = []
    for block in sorted(source, key=lambda item: (row_y(item), item["bbox"][0])):
        if not rows or abs(row_y(block) - statistics.median(row_y(item) for item in rows[-1])) > 2.5:
            rows.append([block])
        else:
            rows[-1].append(block)
    left_edge = table["bbox"][0]
    anchored = [[*sorted(row, key=lambda item: item["bbox"][0])] for row in rows
                if min(item["bbox"][0] for item in row) <= left_edge + 5]
    if len(anchored) < 3:
        return None
    counts = [len(row) for row in anchored]
    column_count = statistics.mode(counts)
    if column_count < 2 or counts.count(column_count) < 3 or any(count != column_count for count in counts):
        return None
    centers = [statistics.median((row[col]["bbox"][0] + row[col]["bbox"][2]) / 2 for row in anchored)
               for col in range(column_count)]
    if any(b <= a for a, b in zip(centers, centers[1:])):
        return None
    merged_rows: list[list[list[dict[str, Any]]]] = []
    for row in rows:
        row = sorted(row, key=lambda item: item["bbox"][0])
        is_anchor = min(item["bbox"][0] for item in row) <= left_edge + 5
        if is_anchor:
            merged_rows.append([[item] for item in row])
            continue
        if not merged_rows or len(row) > column_count:
            return None
        assignments: dict[int, list[dict[str, Any]]] = {}
        for item in row:
            center = (item["bbox"][0] + item["bbox"][2]) / 2
            col = min(range(column_count), key=lambda index: abs(centers[index] - center))
            if col in assignments:
                return None
            assignments[col] = [item]
        for col, items in assignments.items():
            merged_rows[-1][col].extend(items)
    if any(len(row) != column_count for row in merged_rows):
        return None
    matrix = []
    cells = []
    for row_index, row in enumerate(merged_rows):
        values = []
        for col_index, items in enumerate(row):
            text = "\n".join(item["text"] for item in items)
            values.append(text)
            cells.append({"row": row_index, "col": col_index,
                          "bbox": clean_bbox(union_bbox([item["bbox"] for item in items])),
                          "text": text, "covered": False,
                          "source_block_ids": [item["block_id"] for item in items]})
        matrix.append(values)
    refined = dict(table)
    refined_bbox = clean_bbox(union_bbox([block["bbox"] for block in source]))
    refined.update({"bbox": refined_bbox, "n_rows": len(matrix), "n_cols": column_count, "matrix": matrix, "cells": cells,
                    "spans": [], "markdown": markdown_table(matrix), "html": html_table(matrix),
                    "source_tool": "pymupdf-text-center-clusters",
                    "evidence": {"page": table["page"], "bbox": refined_bbox,
                                 "source_block_ids": [block["block_id"] for block in source]},
                    "note": "Regular column centers and continuation rows were inferred from complete cell-text blocks; semantic headers and grid still require visual verification."})
    return refined


def infer_spans(rows: list[Any], matrix: list[list[str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cells: list[dict[str, Any]] = []
    boxes = [cell for row in rows for cell in row.cells if cell is not None]
    x_edges = sorted({round(float(edge), 2) for box in boxes for edge in (box[0], box[2])})
    y_edges = sorted({round(float(edge), 2) for row in rows if row.bbox for edge in (row.bbox[1], row.bbox[3])})
    spans = []
    for r, row in enumerate(rows):
        for c, bbox in enumerate(row.cells):
            text = matrix[r][c] if r < len(matrix) and c < len(matrix[r]) else ""
            cells.append({"row": r, "col": c, "bbox": clean_bbox(bbox), "text": text,
                          "covered": bbox is None})
            if bbox is None:
                continue
            # A merged cell occurs once with an expanded bbox and None in the
            # covered positions; infer its span from the global grid edges.
            col_indices = [i for i in range(len(x_edges) - 1)
                           if x_edges[i] >= bbox[0] - 0.6 and x_edges[i + 1] <= bbox[2] + 0.6]
            row_indices = [i for i in range(len(y_edges) - 1)
                           if y_edges[i] >= bbox[1] - 0.6 and y_edges[i + 1] <= bbox[3] + 0.6]
            if len(col_indices) > 1 or len(row_indices) > 1:
                spans.append({"row": min(row_indices) if row_indices else r,
                              "col": min(col_indices) if col_indices else c,
                              "rowspan": len(row_indices) or 1, "colspan": len(col_indices) or 1,
                              "bbox": clean_bbox(bbox),
                              "basis": "cell bbox covers global row/column grid intervals; verify visually"})
    return cells, spans


def is_table_caption_text(value: str) -> bool:
    match = re.match(r"^(?:table|表)\s*[A-Za-z]?\d+", value, re.I)
    if not match:
        return False
    tail = value[match.end():].lstrip()
    if tail.startswith((":", "：", ".")):
        return True
    return not re.match(r"^(?:shows?|reports?|presents?|summari[sz]es?|lists?|compares?|contains?|illustrates?|demonstrates?|is|are|was|were|显示|展示|给出|列出|汇总|报告|比较)\b", tail, re.I)


def is_table_boundary_text(value: str) -> bool:
    if is_table_caption_text(value):
        return True
    heading = HEADING_RE.match(value)
    if not heading:
        return False
    tokens = heading.group(2).split()
    numeric = sum(bool(re.fullmatch(r"[\d.,:+\-–]+", token)) for token in tokens)
    return not (numeric >= 2 and numeric * 2 >= len(tokens))


def table_caption_clips(page: Any) -> list[tuple[list[float], str, bool]]:
    """Bound borderless detection by a caption and the next structural boundary."""
    items = []
    for block in page.get_text("dict", sort=False).get("blocks", []):
        if block.get("type") != 0:
            continue
        text = normalized(" ".join("".join(span.get("text", "") for span in line.get("spans", []))
                                   for line in block.get("lines", [])))
        if text and block.get("bbox"):
            items.append({"text": text, "bbox": block["bbox"]})
    captions = [item for item in items if is_table_caption_text(item["text"])]
    clips = []
    for caption in captions:
        cb = caption["bbox"]
        caption_width = max(1.0, float(cb[2]) - float(cb[0]))
        def same_table_column(item: dict[str, Any]) -> bool:
            bbox = item["bbox"]
            overlap = max(0.0, min(float(cb[2]), float(bbox[2])) - max(float(cb[0]), float(bbox[0])))
            return overlap >= 0.25 * min(caption_width, max(1.0, float(bbox[2]) - float(bbox[0])))
        y0 = float(cb[3]) + 1
        boundaries = [item["bbox"][1] for item in items
                      if item is not caption and same_table_column(item) and item["bbox"][1] >= cb[3] - 1
                      and is_table_boundary_text(item["text"])]
        bounded = bool(boundaries)
        y1 = min(boundaries) - 1 if bounded else min(float(page.rect.height), y0 + float(page.rect.height) * 0.35)
        width = float(page.rect.width); midpoint = width / 2
        if cb[0] < midpoint < cb[2]:
            x0, x1 = 0.0, width
        elif (cb[0] + cb[2]) / 2 < midpoint:
            x0, x1 = 0.0, midpoint + 5
        else:
            x0, x1 = midpoint - 5, width
        if y1 - y0 >= 18:
            clips.append(([x0, y0, x1, y1], caption["text"], bounded))
    return clips


def table_caption_above_clips(page: Any) -> list[tuple[list[float], str, bool]]:
    """Bounded search region for tables placed above their captions."""
    items = []
    for block in page.get_text("dict", sort=False).get("blocks", []):
        if block.get("type") != 0:
            continue
        text = normalized(" ".join("".join(span.get("text", "") for span in line.get("spans", []))
                                   for line in block.get("lines", [])))
        if text and block.get("bbox"):
            items.append({"text": text, "bbox": block["bbox"]})
    clips = []
    for caption in (item for item in items if is_table_caption_text(item["text"])):
        cb = caption["bbox"]
        caption_width = max(1.0, float(cb[2]) - float(cb[0]))
        def same_table_column(item: dict[str, Any]) -> bool:
            bbox = item["bbox"]
            overlap = max(0.0, min(float(cb[2]), float(bbox[2])) - max(float(cb[0]), float(bbox[0])))
            return overlap >= 0.25 * min(caption_width, max(1.0, float(bbox[2]) - float(bbox[0])))
        y1 = float(cb[1]) - 1
        boundaries = [item["bbox"][3] for item in items if item is not caption and same_table_column(item) and item["bbox"][3] <= cb[1] + 1
                      and is_table_boundary_text(item["text"])]
        y0 = max(boundaries) + 1 if boundaries else max(35.0, y1 - float(page.rect.height) * 0.35)
        width = float(page.rect.width); midpoint = width / 2
        if cb[0] < midpoint < cb[2]:
            x0, x1 = 0.0, width
        elif (cb[0] + cb[2]) / 2 < midpoint:
            x0, x1 = 0.0, midpoint + 5
        else:
            x0, x1 = midpoint - 5, width
        if y1 - y0 >= 18:
            clips.append(([x0, y0, x1, y1], caption["text"], bool(boundaries)))
    return clips


def trim_above_table_prose(table: dict[str, Any]) -> dict[str, Any]:
    """Remove a prose prefix only when a numeric table band remains near its caption."""
    matrix = table.get("matrix", [])
    if table.get("caption_relation") != "above" or len(matrix) < 5:
        return table
    prose_rows = []
    for index, row in enumerate(matrix):
        joined = " ".join(row)
        letters = sum(char.isalpha() for char in joined)
        filled = [cell for cell in row if normalized(cell)]
        numeric_ratio = sum(bool(re.search(r"\d", cell)) for cell in filled) / max(len(filled), 1)
        if letters >= 30 and numeric_ratio < 0.20:
            prose_rows.append(index)
    if len(prose_rows) < 3:
        return table
    start = max(prose_rows) + 1
    while start < len(matrix) - 2:
        current = " ".join(matrix[start])
        following = " ".join(matrix[start + 1])
        current_words = re.findall(r"[A-Za-z]{2,}", current)
        if 0 < len(current_words) <= 3 and len(re.findall(r"[A-Za-z]{2,}", following)) > len(current_words) and not re.search(r"\d", current):
            start += 1
            continue
        if not current.strip():
            start += 1
            continue
        break
    suffix = matrix[start:]
    if len(suffix) < 2:
        return table
    numeric_rows = 0
    for row in suffix:
        filled = [cell for cell in row if normalized(cell)]
        if filled and sum(bool(re.search(r"\d", cell)) for cell in filled) / len(filled) >= 0.20:
            numeric_rows += 1
    if numeric_rows < 2 or numeric_rows * 2 < len(suffix):
        return table
    trimmed = dict(table)
    trimmed["matrix"] = suffix
    trimmed["n_rows"] = len(suffix)
    cells = []
    for cell in table.get("cells", []):
        if cell.get("row", -1) >= start:
            copied = dict(cell)
            copied["row"] = cell["row"] - start
            cells.append(copied)
    trimmed["cells"] = cells
    boxes = [cell["bbox"] for cell in cells if cell.get("bbox")]
    if boxes:
        trimmed["bbox"] = clean_bbox(union_bbox(boxes))
        trimmed["evidence"] = {"page": table["page"], "bbox": trimmed["bbox"]}
    trimmed["markdown"] = markdown_table(suffix)
    trimmed["html"] = html_table(suffix)
    trimmed["note"] = table.get("note", "") + f" Removed {start} prose-like leading rows before a numeric above-caption table band; verify the retained header and top edge."
    return trimmed


def prune_empty_table_grid(table: dict[str, Any]) -> dict[str, Any]:
    """Drop only wholly empty rows/columns and keep all cell indices synchronized."""
    matrix = table.get("matrix", [])
    if not matrix or table.get("source_tool") not in {"pymupdf-text-candidate", "pymupdf-text-above-candidate"}:
        return table
    keep_rows = [index for index, row in enumerate(matrix) if any(normalized(cell) for cell in row)]
    width = max((len(row) for row in matrix), default=0)
    keep_cols = [col for col in range(width)
                 if any(row_index < len(matrix) and col < len(matrix[row_index]) and normalized(matrix[row_index][col])
                        for row_index in keep_rows)]
    if keep_rows == list(range(len(matrix))) and keep_cols == list(range(width)):
        return table
    pruned = dict(table)
    pruned["matrix"] = [[matrix[row][col] if col < len(matrix[row]) else "" for col in keep_cols] for row in keep_rows]
    pruned["n_rows"] = len(keep_rows); pruned["n_cols"] = len(keep_cols)
    row_map = {old: new for new, old in enumerate(keep_rows)}
    col_map = {old: new for new, old in enumerate(keep_cols)}
    cells = []
    for cell in table.get("cells", []):
        if cell.get("row") in row_map and cell.get("col") in col_map:
            copied = dict(cell)
            copied["row"] = row_map[cell["row"]]; copied["col"] = col_map[cell["col"]]
            cells.append(copied)
    pruned["cells"] = cells
    pruned["spans"] = []
    boxes = [cell["bbox"] for cell in cells if cell.get("bbox")]
    if boxes:
        pruned["bbox"] = clean_bbox(union_bbox(boxes))
        pruned["evidence"] = {"page": table["page"], "bbox": pruned["bbox"]}
    pruned["markdown"] = markdown_table(pruned["matrix"])
    pruned["html"] = html_table(pruned["matrix"])
    pruned["note"] = table.get("note", "") + " Removed only wholly empty rows/columns; inferred spans were cleared for visual verification."
    return pruned


def repair_left_clipped_cells(table: dict[str, Any], page: Any) -> dict[str, Any] | None:
    """Restore a clipped leading token only when the expanded source line proves its suffix relation."""
    if table.get("caption_relation") != "above":
        return None
    work = json.loads(json.dumps(table))
    changed = False
    for cell in work.get("cells", []):
        text = cell.get("text", "")
        if cell.get("col") != 0 or not cell.get("bbox") or not text:
            continue
        x0, y0, x1, y1 = cell["bbox"]
        words = [word for word in page.get_text("words", clip=[work["bbox"][0] - 15, y0 - 1, x1 - 0.5, y1 + 1])
                 if y0 - 2 <= (word[1] + word[3]) / 2 <= y1 + 2]
        words.sort(key=lambda word: word[0])
        expanded = " ".join(word[4] for word in words)
        old_parts = re.split(r"\s+", text.strip(), maxsplit=1)
        new_parts = re.split(r"\s+", expanded.strip(), maxsplit=1)
        if len(old_parts) != len(new_parts) or len(old_parts) == 0 or len(new_parts) == 0:
            continue
        if old_parts[0] == new_parts[0] or len(old_parts[0]) < 2 or not new_parts[0].endswith(old_parts[0]):
            continue
        old_rest = re.sub(r"\s+", "", old_parts[1] if len(old_parts) > 1 else "").casefold()
        new_rest = re.sub(r"\s+", "", new_parts[1] if len(new_parts) > 1 else "").casefold()
        same_rest = old_rest == new_rest
        if not 1 <= len(new_parts[0]) - len(old_parts[0]) <= 3 or not same_rest:
            continue
        row = cell["row"]
        cell["text"] = expanded
        work["matrix"][row][0] = expanded
        cell["bbox"][0] = min(cell["bbox"][0], words[0][0])
        work["bbox"][0] = min(work["bbox"][0], words[0][0])
        changed = True
    if not changed:
        return None
    work["evidence"] = {"page": work["page"], "bbox": clean_bbox(work["bbox"])}
    work["markdown"] = markdown_table(work["matrix"])
    work["html"] = html_table(work["matrix"])
    work["note"] = work.get("note", "") + " Restored left-clipped leading tokens only where expanded source words proved the suffix relation."
    return work


def recover_system_table_header(table: dict[str, Any], page: Any, blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Recover available System/Dev/Test labels, preserving any absent group as blank."""
    if table.get("caption_relation") != "above" or not table.get("matrix"):
        return None
    if any("system" in normalized(cell).casefold() for cell in table["matrix"][0]):
        return None
    x0, y0, x1, _ = table["bbox"]
    words = [word for word in page.get_text("words", clip=[x0 - 15, y0 - 20, x1 + 15, y0 - 1]) if normalized(word[4])]
    lines = []
    for word in sorted(words, key=lambda item: (item[1], item[0])):
        if not lines or abs(word[1] - statistics.median(item[1] for item in lines[-1])) > 2:
            lines.append([word])
        else:
            lines[-1].append(word)
    allowed = {"system", "dev", "test", "f1"}
    candidates = []
    for line in lines:
        tokens = [normalized(word[4]) for word in line]
        lowered = [token.casefold() for token in tokens]
        if all(token in allowed for token in lowered) and {"system", "test"}.issubset(lowered):
            candidates.append(line)
    if not candidates:
        return None
    header = max(candidates, key=lambda line: statistics.median(word[1] for word in line))
    header.sort(key=lambda word: word[0])
    starts = [index for index, word in enumerate(header) if normalized(word[4]).casefold() in {"system", "dev", "test"}]
    labels = [normalized(header[index][4]).casefold() for index in starts]
    if labels not in (["system", "dev", "test"], ["system", "test"]):
        return None
    groups = [header[start:(starts[position + 1] if position + 1 < len(starts) else len(header))]
              for position, start in enumerate(starts)]
    group_centers = [statistics.median((word[0] + word[2]) / 2 for word in group) for group in groups]
    missing_dev = labels == ["system", "test"]
    if missing_dev:
        middle = groups[0][1:]
        groups[0] = groups[0][:1]
        groups.insert(1, middle)
        group_centers = [statistics.median((word[0] + word[2]) / 2 for word in group) if group else 0.0 for group in groups]
        if not middle:
            group_centers[1] = (group_centers[0] + group_centers[2]) / 2
    column_centers = []
    for col in range(table["n_cols"]):
        boxes = [cell["bbox"] for cell in table.get("cells", []) if cell.get("col") == col and cell.get("bbox") and not cell.get("covered")]
        if not boxes:
            return None
        column_centers.append(statistics.median((box[0] + box[2]) / 2 for box in boxes))
    assignments = [min(range(3), key=lambda index: abs(center - group_centers[index])) for center in column_centers]
    if assignments != sorted(assignments) or set(assignments) != {0, 1, 2}:
        return None
    group_columns = [[col for col, assigned in enumerate(assignments) if assigned == group_index]
                     for group_index in range(3)]
    if any(not columns for columns in group_columns):
        return None
    original_block_map: dict[int, list[str]] = defaultdict(list)
    for block in blocks:
        if block.get("original_block_index") is not None:
            original_block_map[block["original_block_index"]].append(block["block_id"])
    work = json.loads(json.dumps(table))
    for cell in work.get("cells", []):
        cell["row"] += 1
        for token in cell.get("numeric_tokens", []):
            if token.get("source_cell"):
                token["source_cell"]["row"] += 1
    for span in work.get("spans", []):
        span["row"] += 1
    for key in ("numeric_row_gaps", "numeric_token_conflicts", "numeric_multi_value_cells"):
        for item in work.get(key, []):
            item["row"] += 1
            if item.get("source_cell"):
                item["source_cell"]["row"] += 1
            for token in item.get("tokens", []):
                if token.get("source_cell"):
                    token["source_cell"]["row"] += 1
    header_values = [""] * work["n_cols"]
    header_cells = []
    header_spans = []
    for group_index, group in enumerate(groups):
        if not group:
            continue
        columns = group_columns[group_index]
        start, end = columns[0], columns[-1]
        boxes = [[float(word[0]), float(word[1]), float(word[2]), float(word[3])] for word in group]
        text = " ".join(word[4] for word in group)
        source_ids = sorted({block_id for word in group for block_id in original_block_map.get(word[5], [])})
        header_values[start] = text
        header_spans.append({"row": 0, "col": start, "rowspan": 1, "colspan": end - start + 1,
                             "bbox": clean_bbox(union_bbox(boxes)), "text": text, "source_block_ids": source_ids,
                             "source_tool": "pymupdf-header-recovery"})
    header_cells = []
    for col in range(work["n_cols"]):
        group_index = assignments[col]
        group = groups[group_index]
        columns = group_columns[group_index]
        start, end = columns[0], columns[-1]
        boxes = [[float(word[0]), float(word[1]), float(word[2]), float(word[3])] for word in group]
        source_ids = sorted({block_id for word in group for block_id in original_block_map.get(word[5], [])})
        header_cells.append({"row": 0, "col": col, "bbox": clean_bbox(union_bbox(boxes)) if col == start else None,
                             "text": header_values[col], "covered": bool(group) and start < col <= end,
                             "source_block_ids": source_ids if col == start else [], "numeric_tokens": [], "value_kind": "text"})
    work["matrix"] = [header_values] + work["matrix"]
    work["cells"] = header_cells + work["cells"]
    work["spans"] = header_spans + work.get("spans", [])
    work["n_rows"] += 1
    work["bbox"] = clean_bbox(union_bbox([work["bbox"]] + [[word[0], word[1], word[2], word[3]] for word in header]))
    work["evidence"] = {"page": work["page"], "bbox": work["bbox"]}
    work["markdown"] = markdown_table(work["matrix"])
    work["html"] = html_table(work["matrix"])
    work["header_recovery"] = {"source_tool": "pymupdf-header-recovery", "row": 0,
                               "text": " ".join(word[4] for word in header),
                               "missing_groups": ["Dev"] if missing_dev else [],
                               "fragment_groups": [{"index": 1, "text": " ".join(word[4] for word in groups[1])}]
                                                 if missing_dev and groups[1] else [],
                               "requires_visual_verification": True}
    work["note"] = work.get("note", "") + " Recovered available System/Dev/Test labels immediately above the cropped table; absent groups remain blank and spans are geometric candidates."
    return work


def recover_single_group_table_header(table: dict[str, Any], page: Any,
                                      blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Recover one visible Dev/Test/Validation Set group above a cropped table."""
    if (table.get("caption_relation") != "above" or table.get("n_cols", 0) < 3
            or not table.get("matrix") or any(normalized(cell).casefold() in {"dev set", "test set", "validation set"}
                                             for cell in table["matrix"][0])):
        return None
    x0, y0, x1, _ = table["bbox"]
    words = [word for word in page.get_text("words", clip=[x0 - 10, y0 - 20, x1 + 10, y0 - 1])
             if normalized(word[4])]
    lines = []
    for word in sorted(words, key=lambda item: (item[1], item[0])):
        if not lines or abs(word[1] - statistics.median(item[1] for item in lines[-1])) > 2:
            lines.append([word])
        else:
            lines[-1].append(word)
    candidates = []
    for line in lines:
        label = normalized(" ".join(word[4] for word in sorted(line, key=lambda item: item[0]))).casefold()
        if label in {"dev", "dev set", "test", "test set", "validation", "validation set"}:
            candidates.append(line)
    if len(candidates) != 1:
        return None
    header = sorted(candidates[0], key=lambda word: word[0])
    column_centers = []
    for col in range(table["n_cols"]):
        boxes = [cell["bbox"] for cell in table.get("cells", []) if cell.get("col") == col and cell.get("bbox")
                 and not cell.get("covered")]
        if not boxes:
            return None
        column_centers.append(statistics.median((box[0] + box[2]) / 2 for box in boxes))
    spacings = [right - left for left, right in zip(column_centers, column_centers[1:]) if right > left]
    tolerance = max(6.0, statistics.median(spacings) * 0.35 if spacings else 6.0)
    header_center = statistics.median((word[0] + word[2]) / 2 for word in header)
    sequences = []
    for start in range(table["n_cols"]):
        for end in range(start + 1, table["n_cols"]):
            midpoint = (column_centers[start] + column_centers[end]) / 2
            distance = abs(midpoint - header_center)
            if distance <= tolerance:
                sequences.append((start, end, distance))
    if not sequences:
        return None
    max_length = max(end - start + 1 for start, end, _ in sequences)
    sequences = [item for item in sequences if item[1] - item[0] + 1 == max_length]
    if len(sequences) != 1:
        return None
    start, end, _ = sequences[0]
    first_label = normalized(table["matrix"][0][0]).casefold() if table["matrix"][0] else ""
    if start == 0 and first_label in {"tasks", "system", "model", "architecture"}:
        return None
    original_block_map: dict[int, list[str]] = defaultdict(list)
    for block in blocks:
        if block.get("original_block_index") is not None:
            original_block_map[block["original_block_index"]].append(block["block_id"])
    work = json.loads(json.dumps(table))
    for cell in work.get("cells", []):
        cell["row"] += 1
        for token in cell.get("numeric_tokens", []):
            if token.get("source_cell"):
                token["source_cell"]["row"] += 1
    for span in work.get("spans", []):
        span["row"] += 1
    for key in ("numeric_row_gaps", "numeric_token_conflicts", "numeric_multi_value_cells"):
        for item in work.get(key, []):
            item["row"] += 1
            if item.get("source_cell"):
                item["source_cell"]["row"] += 1
            for token in item.get("tokens", []):
                if token.get("source_cell"):
                    token["source_cell"]["row"] += 1
    boxes = [[float(word[0]), float(word[1]), float(word[2]), float(word[3])] for word in header]
    header_box = clean_bbox(union_bbox(boxes))
    text = " ".join(word[4] for word in header)
    block_by_id = {block["block_id"]: block for block in blocks}
    precise_source_ids = set()
    for word in header:
        candidates = original_block_map.get(word[5], [])
        center = ((word[0] + word[2]) / 2, (word[1] + word[3]) / 2)
        exact = [block_id for block_id in candidates
                 if (block_by_id[block_id].get("bbox")
                     and block_by_id[block_id]["bbox"][0] - 0.5 <= center[0] <= block_by_id[block_id]["bbox"][2] + 0.5
                     and block_by_id[block_id]["bbox"][1] - 0.5 <= center[1] <= block_by_id[block_id]["bbox"][3] + 0.5)]
        precise_source_ids.update(exact or candidates)
    source_ids = sorted(precise_source_ids)
    values = [""] * work["n_cols"]
    values[start] = text
    cells = []
    for col in range(work["n_cols"]):
        cells.append({"row": 0, "col": col, "bbox": header_box if col == start else None,
                      "text": values[col], "covered": start < col <= end,
                      "source_block_ids": source_ids if col == start else [], "numeric_tokens": [], "value_kind": "text"})
    span = {"row": 0, "col": start, "rowspan": 1, "colspan": end - start + 1,
            "bbox": header_box, "text": text, "source_block_ids": source_ids,
            "source_tool": "pymupdf-header-recovery"}
    work["matrix"] = [values] + work["matrix"]
    work["cells"] = cells + work["cells"]
    work["spans"] = [span] + work.get("spans", [])
    work["n_rows"] += 1
    work["bbox"] = clean_bbox(union_bbox([work["bbox"]] + boxes))
    work["evidence"] = {"page": work["page"], "bbox": work["bbox"]}
    work["markdown"] = markdown_table(work["matrix"])
    work["html"] = html_table(work["matrix"])
    work["header_recovery"] = {"source_tool": "pymupdf-header-recovery", "row": 0,
                               "text": text, "kind": "single_group", "requires_visual_verification": True}
    work["note"] = work.get("note", "") + " Recovered one visible group label immediately above the crop; the span is a geometric candidate."
    return work


def source_supported_multi_value(table: dict[str, Any], row: int, col: int,
                                 members: list[Any], numeric_assignments: dict[int, Any]) -> dict[str, Any] | None:
    """Accept multiple values only when one original cell explicitly contains all of them."""
    numeric_members = [word for word in members if id(word) in numeric_assignments]
    if len(numeric_members) < 2:
        return None
    hits = []
    for word in numeric_members:
        center_x, center_y = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
        candidates = [cell for cell in table.get("cells", []) if cell.get("row") == row and cell.get("bbox")
                      and cell["bbox"][0] - 0.5 <= center_x <= cell["bbox"][2] + 0.5
                      and cell["bbox"][1] - 0.5 <= center_y <= cell["bbox"][3] + 0.5]
        if len(candidates) != 1:
            return None
        hits.append(candidates[0]["col"])
    if len(set(hits)) != 1:
        return None
    boxes = [clean_bbox([word[0], word[1], word[2], word[3]]) for word in numeric_members]
    if len({tuple(box) for box in boxes}) != len(boxes):
        return None
    source_col = hits[0]
    source_text = table.get("matrix", [])[row][source_col]
    cursor = 0
    for word in numeric_members:
        found = source_text.find(word[4], cursor)
        if found < 0:
            return None
        cursor = found + len(word[4])
    return {"row": row, "col": col, "source_cell": {"row": row, "col": source_col},
            "text": source_text, "disposition": "source_supported_multi_value"}


def rebuild_numeric_aligned_table(table: dict[str, Any], page: Any, blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Repair clipped columns from repeated numeric word anchors, without filling blank columns."""
    if table.get("caption_relation") != "above" or table.get("source_tool") != "pymupdf-text-above-candidate":
        return None
    matrix = table.get("matrix", [])
    if len(matrix) < 3 or table.get("n_cols", 0) < 3:
        return None
    words = [word for word in page.get_text("words", clip=table["bbox"]) if normalized(word[4])]
    raw_row_cells: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for cell in table.get("cells", []):
        if cell.get("bbox"):
            raw_row_cells[cell["row"]].append(cell)
    bounds = {row: (min(cell["bbox"][1] for cell in cells), max(cell["bbox"][3] for cell in cells))
              for row, cells in raw_row_cells.items()}
    if len(bounds) != len(matrix):
        return None
    numeric_re = re.compile(r"^[+-]?(?:\d[\d.,/]*%?|-)$")
    numeric = []
    word_rows = {}
    for word in words:
        cy = (word[1] + word[3]) / 2
        candidates = [row for row, (y0, y1) in bounds.items() if y0 - 3 <= cy <= y1 + 3]
        if not candidates:
            continue
        row = min(candidates, key=lambda item: abs(cy - (bounds[item][0] + bounds[item][1]) / 2))
        word_rows[id(word)] = row
        if numeric_re.fullmatch(normalized(word[4])):
            numeric.append((word, row))
    data_rows = sorted(row for row in set(row for _, row in numeric)
                       if sum(item_row == row for _, item_row in numeric) >= 2)
    if len(data_rows) < 2:
        return None
    # Remove a blank data column only when its header is a clipped fragment of a neighbor.
    header_rows = [row for row in range(len(matrix)) if row not in data_rows]
    for col in range(table["n_cols"]):
        if any(normalized(matrix[row][col]) for row in data_rows if row < len(matrix)):
            continue
        fragments = [normalized(matrix[row][col]) for row in header_rows]
        continuation = False
        for row in header_rows:
            text = normalized(matrix[row][col])
            right = normalized(matrix[row][col + 1]) if col + 1 < table["n_cols"] else ""
            left = normalized(matrix[row][col - 1]) if col else ""
            if text and ((right and (len(text) <= 4 or len(right) <= 4)) or (left and (len(text) <= 4 or len(left) <= 4))):
                continuation = True
        if any(fragments) and not continuation:
            return None
    clusters = []
    for word, row in sorted(numeric, key=lambda item: item[0][2]):
        right = float(word[2])
        if clusters and abs(right - statistics.median(item[0][2] for item in clusters[-1])) <= 10:
            clusters[-1].append((word, row))
        else:
            clusters.append([(word, row)])
    support = [len({row for _, row in cluster}) for cluster in clusters]
    minimum_support = max(2, math.ceil(max(support, default=0) * 0.5))
    anchors = [cluster for cluster, count in zip(clusters, support) if count >= minimum_support]
    anchors.sort(key=lambda cluster: statistics.median(word[2] for word, _ in cluster))
    if len(anchors) < 2:
        return None
    first_numeric_left = statistics.median(word[0] for word, _ in anchors[0])
    first_numeric_center = statistics.median((word[0] + word[2]) / 2 for word, _ in anchors[0])
    prefix = any(not numeric_re.fullmatch(normalized(word[4])) and word[2] < first_numeric_left - 2
                 and word_rows.get(id(word)) in data_rows for word in words)
    derived_columns = len(anchors) + int(prefix)
    if derived_columns == table["n_cols"] or derived_columns < 2:
        return None
    anchor_centers = [statistics.median((word[0] + word[2]) / 2 for word, _ in cluster) for cluster in anchors]
    nearest_spacing = min((right - left for left, right in zip(anchor_centers, anchor_centers[1:])), default=20.0)
    original_block_map: dict[int, list[str]] = defaultdict(list)
    for block in blocks:
        if block.get("original_block_index") is not None:
            original_block_map[block["original_block_index"]].append(block["block_id"])
    assigned: dict[tuple[int, int], list[Any]] = defaultdict(list)
    numeric_assignments = {}
    for word in words:
        row = word_rows.get(id(word))
        if row is None:
            continue
        text = normalized(word[4])
        is_numeric = bool(numeric_re.fullmatch(text))
        if prefix and text == "-" and word[2] < first_numeric_left - 5:
            col = 0
        elif is_numeric:
            center = (word[0] + word[2]) / 2
            ranked = sorted((abs(center - anchor_center), index) for index, anchor_center in enumerate(anchor_centers))
            if row in data_rows and len(ranked) > 1 and ranked[1][0] - ranked[0][0] <= max(1.5, nearest_spacing * 0.08):
                return None
            numeric_assignments[id(word)] = {"col": ranked[0][1] + int(prefix),
                                             "column_candidates": [{"col": index + int(prefix), "center_distance": round(distance, 3)}
                                                                   for distance, index in ranked[:2]]}
            col = numeric_assignments[id(word)]["col"]
        elif prefix and (word[2] < first_numeric_left - 2 or (row in data_rows and (word[0] + word[2]) / 2 < first_numeric_center)):
            col = 0
        else:
            center = (word[0] + word[2]) / 2
            col = min(range(len(anchors)), key=lambda index: abs(center - anchor_centers[index])) + int(prefix)
        assigned[(row, col)].append(word)
    header_spans = []
    if not prefix and data_rows:
        for row in header_rows:
            if row != min(header_rows):
                continue
            members = [word for word in words if word_rows.get(id(word)) == row]
            if not members or any(numeric_re.fullmatch(normalized(word[4])) for word in members):
                continue
            line_groups: dict[tuple[int, int], list[Any]] = defaultdict(list)
            for word in members:
                line_groups[(word[5], word[6])].append(word)
            groups = sorted(line_groups.values(), key=lambda group: min(word[0] for word in group))
            if len(groups) != 2:
                continue
            boundary = (max(word[2] for word in groups[0]) + min(word[0] for word in groups[1])) / 2
            left_count = sum(center < boundary for center in anchor_centers)
            if not 1 <= left_count < derived_columns:
                continue
            for col in range(derived_columns):
                assigned.pop((row, col), None)
            for start, group in ((0, groups[0]), (left_count, groups[1])):
                assigned[(row, start)].extend(group)
                boxes = [[float(word[0]), float(word[1]), float(word[2]), float(word[3])] for word in group]
                span = left_count if start == 0 else derived_columns - left_count
                header_spans.append({"row": row, "col": start, "rowspan": 1, "colspan": span,
                                     "bbox": clean_bbox(union_bbox(boxes)),
                                     "text": normalized(" ".join(word[4] for word in sorted(group, key=lambda item: item[0]))),
                                     "source_block_ids": sorted({block_id for word in group for block_id in original_block_map.get(word[5], [])})})
    if not prefix and len(matrix) >= 3 and header_rows:
        row = min(header_rows) + 1
        next_row = row + 1
        last_col = derived_columns - 1
        previous_col = last_col - 1
        terminal = assigned.get((row, last_col), [])
        if (next_row < len(matrix) and terminal and not assigned.get((row, previous_col), [])
                and assigned.get((next_row, last_col), []) and assigned.get((next_row, previous_col), [])
                and sum(bool(assigned.get((row, col), [])) for col in range(derived_columns)) >= 3
                and not any(numeric_re.fullmatch(normalized(word[4])) for word in terminal)):
            assigned[(row, previous_col)] = terminal
            assigned[(row, last_col)] = []
            boxes = [[float(word[0]), float(word[1]), float(word[2]), float(word[3])] for word in terminal]
            header_spans.append({"row": row, "col": previous_col, "rowspan": 1, "colspan": 2,
                                 "bbox": clean_bbox(union_bbox(boxes)),
                                 "text": normalized(" ".join(word[4] for word in terminal)),
                                 "source_block_ids": sorted({block_id for word in terminal for block_id in original_block_map.get(word[5], [])})})
    covered = {(span["row"], col) for span in header_spans
               for col in range(span["col"] + 1, span["col"] + span["colspan"])}
    cells = []
    numeric_conflicts = []
    multi_value_cells = []
    output = []
    for row in range(len(matrix)):
        values = []
        for col in range(derived_columns):
            members = sorted(assigned.get((row, col), []), key=lambda word: (word[1], word[0]))
            lines = []
            for word in members:
                if not lines or abs(word[1] - statistics.median(item[1] for item in lines[-1])) > 2.5:
                    lines.append([word])
                else:
                    lines[-1].append(word)
            # Never deduplicate numeric tokens: repeated values can be real observations.
            text = "\n".join(" ".join(word[4] for word in sorted(line, key=lambda item: item[0])) for line in lines)
            values.append(text)
            boxes = [[float(word[0]), float(word[1]), float(word[2]), float(word[3])] for word in members]
            source_ids = sorted({block_id for word in members for block_id in original_block_map.get(word[5], [])})
            token_candidates = [{"text": word[4], "bbox": clean_bbox([word[0], word[1], word[2], word[3]]),
                                 "source_block_ids": sorted(original_block_map.get(word[5], [])),
                                 **numeric_assignments.get(id(word), {})}
                                for word in members if id(word) in numeric_assignments]
            support = source_supported_multi_value(table, row, col, members, numeric_assignments) if len(token_candidates) > 1 else None
            if support:
                for token in token_candidates:
                    token["source_cell"] = support["source_cell"]
                multi_value_cells.append({**support, "source_text": support["text"], "text": text, "tokens": token_candidates})
            cell_record = {"row": row, "col": col, "bbox": clean_bbox(union_bbox(boxes)) if boxes else None,
                           "text": text, "covered": (row, col) in covered, "source_block_ids": source_ids,
                           "numeric_tokens": token_candidates,
                           "value_kind": "multi_value" if support else ("scalar" if len(token_candidates) == 1 else "text")}
            if support:
                cell_record["source_cell"] = support["source_cell"]
                cell_record["value_status"] = "source_preserved"
            cells.append(cell_record)
            if len(token_candidates) > 1 and not support:
                numeric_conflicts.append({"row": row, "col": col, "covered": (row, col) in covered,
                                          "tokens": token_candidates, "disposition": "unsupported_multi_token_cell_rejected"})
        output.append(values)
    if numeric_conflicts:
        return None
    numeric_row_gaps = []
    expected_numeric_columns = set(range(int(prefix), derived_columns))
    for row in data_rows:
        row_cells = [cell for cell in cells if cell["row"] == row]
        occupied = {cell["col"] for cell in row_cells if cell["numeric_tokens"]}
        missing = sorted(expected_numeric_columns - occupied)
        if missing:
            numeric_row_gaps.append({"row": row, "observed_token_count": sum(len(cell["numeric_tokens"]) for cell in row_cells),
                                     "occupied_columns": sorted(occupied), "missing_columns": missing,
                                     "disposition": "blank_cells_retained_center_assignment"})
    if sum(len(cell["numeric_tokens"]) for cell in cells) != len(numeric_assignments):
        return None
    rebuilt = dict(table)
    rebuilt.update({"n_cols": derived_columns, "matrix": output, "cells": cells, "spans": header_spans,
                    "numeric_token_conflicts": numeric_conflicts, "numeric_multi_value_cells": multi_value_cells,
                    "numeric_row_gaps": numeric_row_gaps,
                    "markdown": markdown_table(output), "html": html_table(output),
                    "source_tool": "pymupdf-word-numeric-grid",
                    "note": "Rebuilt from repeated numeric word anchors and center-based assignment; ambiguous or unsupported multi-token cells reject reconstruction. Source-supported multi-value cells retain every token with original positions. Missing-value rows are explicit and group spans require visual verification."})
    return rebuilt


def extract_tables(page: Any, page_number: int, deadline: float | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    strategies = [({"strategy": "lines"}, "pymupdf-lines", None)]
    # Text-only alignment is attempted only below an explicit table caption.
    # The next numbered heading or caption prevents the candidate from consuming
    # the rest of the page; an unbounded fallback remains explicitly uncertain.
    clips = table_caption_clips(page)
    above_clips = table_caption_above_clips(page)
    caption_count = len(clips)
    for clip, caption, bounded in above_clips:
        strategies.append(({"strategy": "text", "clip": clip,
                            "min_words_vertical": 3, "min_words_horizontal": 2}, "pymupdf-text-above-candidate", caption))
        if not bounded:
            warnings.append(f"Borderless table region above {caption[:80]!r} has no preceding structural boundary; verify its top edge.")
    for clip, caption, bounded in clips:
        strategies.append(({"strategy": "text", "clip": clip,
                            "min_words_vertical": 3, "min_words_horizontal": 2}, "pymupdf-text-candidate", caption))
        if not bounded:
            warnings.append(f"Borderless table region after {caption[:80]!r} has no following structural boundary; verify its bottom edge.")
    found: list[tuple[Any, str, str | None, str | None]] = []
    for kwargs, source, caption in strategies:
        check_deadline(deadline)
        # One ruled table plus one caption does not justify a noisy second pass;
        # multiple captions may indicate a separate borderless table.
        if source.endswith("candidate") and caption_count < 2:
            usable_lines = False
            for existing, existing_source, _, _ in found:
                if existing_source != "pymupdf-lines":
                    continue
                raw_existing = existing.extract()
                flat_existing = [cell for row in raw_existing for cell in row if normalized(cell)]
                fill_existing = len(flat_existing) / max(len(raw_existing) * max((len(row) for row in raw_existing), default=0), 1)
                if len(raw_existing) >= 2 and fill_existing >= 0.20:
                    usable_lines = True
                    break
            if usable_lines:
                continue
        try:
            candidates = list(page.find_tables(**kwargs).tables)
            for table in candidates:
                bbox = table.bbox
                if source.endswith("candidate") and table.row_count > 30 and bbox[3] - bbox[1] > page.rect.height * 0.5:
                    warnings.append(f"Rejected a {table.row_count}-row text-alignment candidate covering most of page {page_number}; likely prose, verify visually.")
                    continue
                duplicate = False
                for previous, _, _, _ in found:
                    old = previous.bbox
                    intersection = max(0, min(bbox[2], old[2]) - max(bbox[0], old[0])) * max(0, min(bbox[3], old[3]) - max(bbox[1], old[1]))
                    old_area = max(1, (old[2] - old[0]) * (old[3] - old[1]))
                    new_area = max(1, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                    if intersection / min(old_area, new_area) > 0.8:
                        duplicate = True
                        break
                if not duplicate:
                    relation = "above" if "above" in source else "below" if source.endswith("candidate") else None
                    found.append((table, source, relation, caption))
            if source.endswith("candidate") and candidates:
                warnings.append("Borderless table candidate inferred from text alignment; verify grid and headers visually.")
        except Exception as exc:
            warnings.append(f"Table strategy {source} failed: {type(exc).__name__}: {exc}")
    preferred_above_captions = set()
    for table, source, relation, caption in found:
        if relation != "above" or not caption:
            continue
        raw = table.extract()
        flat = [cell for row in raw for cell in row if normalized(cell)]
        numeric_ratio = sum(bool(re.search(r"\d", cell)) for cell in flat) / max(len(flat), 1)
        if len(raw) >= 2 and numeric_ratio >= 0.12:
            preferred_above_captions.add(caption)
    found = [item for item in found if not (item[2] == "below" and item[3] in preferred_above_captions)]
    tables = []
    for index, (table, source, relation, caption) in enumerate(found, 1):
        check_deadline(deadline)
        try:
            raw = table.extract()
            matrix = [[cell or "" for cell in row] for row in raw]
            cells, spans = infer_spans(table.rows, matrix)
            record = {
                "table_id": f"p{page_number}_t{index:02d}", "page": page_number,
                "bbox": clean_bbox(table.bbox), "n_rows": int(table.row_count),
                "n_cols": int(table.col_count), "header_rows": None,
                "markdown": markdown_table(matrix), "html": html_table(matrix),
                "matrix": matrix, "cells": cells, "spans": spans,
                "source_tool": source, "caption_relation": relation, "caption_text": caption, "evidence": {"page": page_number, "bbox": clean_bbox(table.bbox)},
                "note": "Markdown uses the first row for presentation only; semantic header rows and spans require verification."
            }
            tables.append(prune_empty_table_grid(trim_above_table_prose(record)))
        except Exception as exc:
            warnings.append(f"Table {index} extraction failed: {type(exc).__name__}: {exc}")
    return tables, warnings


def footnote_separators(page: Any, width: float, height: float) -> list[float]:
    values = []
    try:
        for drawing in page.get_drawings():
            for item in drawing.get("items", []):
                if item[0] == "l":
                    p1, p2 = item[1], item[2]
                    if abs(p1.y - p2.y) < 1 and p1.y > height * 0.45:
                        length = abs(p2.x - p1.x)
                        if width * 0.12 < length < width * 0.75:
                            values.append(float(p1.y))
                elif item[0] == "re":
                    rect = item[1]
                    if rect.y0 > height * 0.45 and rect.height < 2 and width * 0.12 < rect.width < width * 0.75:
                        values.append(float(rect.y0))
    except Exception:
        pass
    return values


def split_merged_text_block(block: dict[str, Any], page_width: float) -> list[dict[str, Any]]:
    """Split source blocks that contain horizontally disjoint columns."""
    lines = [line for line in block.get("line_records", []) if line.get("bbox") and line.get("text", "").strip()]
    if len(lines) < 2:
        return [block]
    groups: list[list[dict[str, Any]]] = []
    for line in lines:
        if not groups:
            groups.append([line])
            continue
        current_box = union_bbox([entry["bbox"] for entry in groups[-1]])
        box = line["bbox"]
        overlap = min(current_box[2], box[2]) - max(current_box[0], box[0])
        center_delta = abs((current_box[0] + current_box[2] - box[0] - box[2]) / 2)
        if overlap < 0 and center_delta > page_width * 0.12:
            groups.append([line])
        else:
            groups[-1].append(line)
    if len(groups) < 2:
        return [block]
    centers = [(min(line["bbox"][0] for line in group) + max(line["bbox"][2] for line in group)) / 2 for group in groups]
    if max(centers) - min(centers) < page_width * 0.18:
        return [block]
    pieces = []
    for index, group in enumerate(groups, 1):
        piece = dict(block)
        piece["block_id"] = f"{block['block_id']}_s{index}"
        piece["split_from"] = block["block_id"]
        piece["lines"] = [line["text"] for line in group]
        piece["line_records"] = group
        piece["text"] = "\n".join(piece["lines"])
        piece["bbox"] = union_bbox([line["bbox"] for line in group])
        piece["spans"] = [span for line in group for span in line["spans"]]
        sizes = [span["size"] for span in piece["spans"] for _ in range(max(1, min(len(span["text"]), 100))) if span.get("size")]
        piece["font_size"] = round(statistics.median(sizes), 3) if sizes else block.get("font_size")
        bold = sum(len(span["text"]) for span in piece["spans"] if span["flags"] & 16 or "bold" in str(span.get("font", "")).lower())
        total = sum(len(span["text"]) for span in piece["spans"])
        piece["bold_ratio"] = round(bold / max(total, 1), 3)
        piece["fonts"] = sorted({str(span["font"]) for span in piece["spans"] if span.get("font")})
        pieces.append(piece)
    return pieces


def extract_fitz_page(page: Any, page_number: int, deadline: float | None = None) -> dict[str, Any]:
    width, height = float(page.rect.width), float(page.rect.height)
    raw = page.get_text("dict", sort=False)
    blocks = []
    text_index = 0
    image_index = 0
    for original_index, item in enumerate(raw.get("blocks", [])):
        bbox = clean_bbox(item.get("bbox"))
        if item.get("type") == 1:
            image_index += 1
            blocks.append({"kind": "image", "page": page_number,
                           "block_id": f"p{page_number}_img{image_index:02d}",
                           "bbox": bbox, "text": "", "source_tool": "pymupdf"})
            continue
        if item.get("type") != 0:
            continue
        lines = []
        line_records = []
        spans_out = []
        sizes = []
        bold_chars = 0
        total_chars = 0
        fonts = set()
        for line in item.get("lines", []):
            line_spans = line.get("spans", [])
            line_text = "".join(span.get("text", "") for span in line_spans)
            lines.append(line_text)
            line_span_start = len(spans_out)
            baseline_samples = []
            for span in line_spans:
                origin = span.get("origin")
                if origin and len(origin) >= 2:
                    baseline_samples.extend([float(origin[1])] * min(max(len(span.get("text", "")), 1), 100))
            line_baseline = statistics.median(baseline_samples) if baseline_samples else None
            dominant_size = statistics.median([float(span.get("size", 0)) for span in line_spans if span.get("size")]) if any(span.get("size") for span in line_spans) else 0.0
            for span in line_spans:
                value = span.get("text", "")
                flags = int(span.get("flags", 0))
                origin = span.get("origin")
                size = float(span.get("size", 0))
                script = "unknown"
                if flags & 1:
                    script = "superscript"
                elif origin and line_baseline is not None:
                    offset = line_baseline - float(origin[1])
                    tolerance = max(0.8, dominant_size * 0.16)
                    if offset > tolerance:
                        script = "superscript"
                    elif offset < -tolerance and size <= dominant_size * 1.05:
                        script = "subscript"
                    else:
                        script = "baseline"
                spans_out.append({"text": value, "font": span.get("font"),
                                  "size": round(size, 3), "flags": flags,
                                  "script": script, "baseline_offset": round(line_baseline - float(origin[1]), 3) if origin and line_baseline is not None else None,
                                  "bbox": clean_bbox(span.get("bbox"))})
                weight = max(len(value), 1)
                sizes.extend([float(span.get("size", 0))] * min(weight, 100))
                total_chars += len(value)
                if flags & 16 or "bold" in str(span.get("font", "")).lower():
                    bold_chars += len(value)
                if span.get("font"):
                    fonts.add(str(span["font"]))
            line_records.append({"text": line_text, "bbox": clean_bbox(line.get("bbox")),
                                 "dir": list(line.get("dir", (1.0, 0.0))),
                                 "spans": spans_out[line_span_start:]})
        value = "\n".join(lines)
        if not value.strip():
            continue
        text_index += 1
        vertical_lines = sum(1 for line in line_records
                             if abs(float(line["dir"][1])) > abs(float(line["dir"][0])))
        orientation = "vertical" if vertical_lines > len(line_records) / 2 else "horizontal"
        text_block = {
            "kind": TEXT, "page": page_number, "block_id": f"p{page_number}_b{text_index:03d}",
            "original_block_index": original_index, "bbox": bbox, "text": value,
            "lines": lines, "line_records": line_records, "orientation": orientation,
            "font_size": round(statistics.median(sizes), 3) if sizes else None,
            "bold_ratio": round(bold_chars / max(total_chars, 1), 3), "fonts": sorted(fonts),
            "spans": spans_out, "source_tool": "pymupdf", "column_path": ""
        }
        blocks.extend(split_merged_text_block(text_block, width))
    check_deadline(deadline)
    tables, table_warnings = extract_fitz_tables_safe(page, page_number, deadline)
    check_deadline(deadline)
    table_regions = [table["bbox"] for table in tables if table["bbox"]]
    retained = []
    for block in blocks:
        if block["kind"] == TEXT and block["bbox"]:
            cx = (block["bbox"][0] + block["bbox"][2]) / 2
            cy = (block["bbox"][1] + block["bbox"][3]) / 2
            if any(region[0] <= cx <= region[2] and region[1] <= cy <= region[3] for region in table_regions):
                block["kind"] = "table_cell_text"
                block["superseded_by"] = next(table["table_id"] for table in tables if table["bbox"] and
                                               table["bbox"][0] <= cx <= table["bbox"][2] and table["bbox"][1] <= cy <= table["bbox"][3])
        retained.append(block)
    refined_ids = set()
    for index, table in enumerate(tables):
        repaired = repair_left_clipped_cells(table, page)
        if repaired:
            tables[index] = repaired
            table = repaired
            table_warnings.append(f"Table {table['table_id']} received a source-proven left-edge token repair; verify the table boundary.")
        rebuilt = rebuild_numeric_aligned_table(table, page, retained)
        if rebuilt:
            tables[index] = rebuilt
            table = rebuilt
            table_warnings.append(f"Table {table['table_id']} was rebuilt from repeated numeric word anchors into {rebuilt['n_rows']}x{rebuilt['n_cols']}; verify headers visually.")
        recovered = recover_system_table_header(table, page, retained)
        if recovered:
            tables[index] = recovered
            table = recovered
            table_warnings.append(f"Table {table['table_id']} recovered a System/Dev/Test header row above its crop; verify its spans visually.")
        recovered_single = recover_single_group_table_header(table, page, retained)
        if recovered_single:
            tables[index] = recovered_single
            table = recovered_single
            table_warnings.append(f"Table {table['table_id']} recovered one group header above its crop; verify its span visually.")
        recovered_source_ids = {block_id for span in table.get("spans", []) if span.get("row") == 0
                                and span.get("source_tool") == "pymupdf-header-recovery"
                                for block_id in span.get("source_block_ids", [])}
        for block in retained:
            if block["block_id"] in recovered_source_ids:
                block["kind"] = "table_cell_text"
                block["superseded_by"] = table["table_id"]
        refined = None if table.get("caption_relation") == "above" else refine_borderless_table(table, retained)
        if refined:
            raw_cells = table.get("n_rows", 0) * table.get("n_cols", 0)
            refined_cells = refined.get("n_rows", 0) * refined.get("n_cols", 0)
            raw_fill = sum(bool(normalized(cell)) for row in table.get("matrix", []) for cell in row) / max(raw_cells, 1)
            refined_fill = sum(bool(normalized(cell)) for row in refined.get("matrix", []) for cell in row) / max(refined_cells, 1)
            if refined.get("n_cols", 0) < table.get("n_cols", 0) and refined_fill < raw_fill + 0.08:
                table_warnings.append(f"Table {table['table_id']} center-cluster refinement was rejected because it reduced {table['n_cols']} columns to {refined['n_cols']} without a meaningful fill-ratio gain.")
                continue
            tables[index] = refined
            refined_ids.add(table["table_id"])
            table_warnings.append(f"Table {table['table_id']} was rebuilt from {refined['n_rows']}x{refined['n_cols']} cell-center clusters; verify visually.")
    accepted_tables = []
    image_count = sum(block.get("kind") == "image" for block in blocks)
    caption_present = bool(table_caption_clips(page) or table_caption_above_clips(page))
    for table in tables:
        source = table.get("source_tool", "")
        flat = [cell for row in table.get("matrix", []) for cell in row if normalized(cell)]
        numeric_ratio = sum(bool(re.search(r"\d", cell)) for cell in flat) / max(len(flat), 1)
        fill_ratio = len(flat) / max(table.get("n_rows", 0) * table.get("n_cols", 0), 1)
        reject = None
        if source == "pymupdf-lines" and table.get("n_rows", 0) < 2:
            reject = "single-row ruled candidate is more likely a figure or diagram fragment"
        elif source == "pymupdf-lines" and image_count >= 4 and not caption_present:
            reject = "uncaptioned ruled candidate lies on a page dominated by multiple image/vector regions"
        elif source == "pymupdf-lines" and fill_ratio < 0.20:
            reject = "ruled candidate has a very sparse matrix and is likely a drawing grid"
        elif source in {"pymupdf-text-candidate", "pymupdf-text-above-candidate"} and table["table_id"] not in refined_ids:
            if table.get("n_rows", 0) < 2 or numeric_ratio < 0.12:
                reject = "unrefined text-alignment candidate lacks both a consistent cell-center grid and sufficient numeric table evidence"
        if reject:
            table_warnings.append(f"Rejected table {table['table_id']}: {reject}; original text blocks retained.")
            for block in retained:
                if block.get("superseded_by") == table["table_id"]:
                    block["kind"] = TEXT
                    block.pop("superseded_by", None)
            continue
        accepted_tables.append(table)
    tables = accepted_tables
    for table in tables:
        retained.append({"kind": "table", "page": page_number, "block_id": table["table_id"],
                         "bbox": table["bbox"], "text": "", "source_tool": table["source_tool"], "column_path": ""})
    return {"page": page_number, "width": width, "height": height, "blocks": retained,
            "tables": tables, "table_warnings": table_warnings,
            "footnote_separators": footnote_separators(page, width, height),
            "source_tool": "pymupdf"}


def extract_fitz_tables_safe(page: Any, page_number: int,
                             deadline: float | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    return extract_tables(page, page_number, deadline)


def gap_cut(blocks: list[dict[str, Any]], axis: int, minimum: float) -> tuple[float, list[dict[str, Any]], list[dict[str, Any]]] | None:
    if len(blocks) < 2 or any(not block.get("bbox") for block in blocks):
        return None
    low = min(block["bbox"][axis] for block in blocks)
    high = max(block["bbox"][axis + 2] for block in blocks)
    edges = sorted({float(block["bbox"][axis]) for block in blocks} |
                   {float(block["bbox"][axis + 2]) for block in blocks})
    candidates = []
    for left, right in zip(edges, edges[1:]):
        if right - left < minimum or left < low - 0.1 or right > high + 0.1:
            continue
        crossing = [block for block in blocks if block["bbox"][axis] < right - 0.5 and block["bbox"][axis + 2] > left + 0.5]
        if not crossing:
            candidates.append((right - left, (left + right) / 2))
    for _, cut in sorted(candidates, reverse=True):
        first = [block for block in blocks if (block["bbox"][axis] + block["bbox"][axis + 2]) / 2 < cut]
        second = [block for block in blocks if block not in first]
        if first and second:
            return cut, first, second
    return None


def ranges_overlap(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> float:
    a0 = min(b["bbox"][1] for b in first); a1 = max(b["bbox"][3] for b in first)
    b0 = min(b["bbox"][1] for b in second); b1 = max(b["bbox"][3] for b in second)
    return max(0.0, min(a1, b1) - max(a0, b0)) / max(1.0, min(a1 - a0, b1 - b0))


def order_xy(blocks: list[dict[str, Any]], depth: int = 0, column_path: str = "") -> list[dict[str, Any]]:
    if len(blocks) <= 1 or depth > 14:
        for block in blocks:
            block["column_path"] = column_path
        return sorted(blocks, key=lambda b: ((b.get("bbox") or [0, 0])[1], (b.get("bbox") or [0, 0])[0]))
    vertical = gap_cut(blocks, 0, 9.0)
    if vertical and ranges_overlap(vertical[1], vertical[2]) >= 0.12:
        _, left, right = vertical
        return order_xy(left, depth + 1, column_path + "1") + order_xy(right, depth + 1, column_path + "2")
    horizontal = gap_cut(blocks, 1, 2.0)
    if horizontal:
        _, top, bottom = horizontal
        return order_xy(top, depth + 1, column_path) + order_xy(bottom, depth + 1, column_path)
    for block in blocks:
        block["column_path"] = column_path
    return sorted(blocks, key=lambda b: (round(b["bbox"][1], 1), b["bbox"][0]))


def mark_running_matter(pages: list[dict[str, Any]]) -> None:
    occurrences: dict[str, set[int]] = defaultdict(set)
    candidates = []
    for page in pages:
        for block in page["blocks"]:
            if block["kind"] != TEXT or not block.get("bbox"):
                continue
            y0, y1 = block["bbox"][1], block["bbox"][3]
            region = "header" if y1 < page["height"] * 0.12 else "footer" if y0 > page["height"] * 0.88 else None
            top_permission = bool(y0 < page["height"] * 0.16 and len(normalized(block["text"])) <= 400
                                  and re.search(r"\b(?:provided proper attribution|hereby grants? permission|permission to reproduce|permission is granted)\b", block["text"], re.I))
            if top_permission:
                region = "header"
            if region:
                key = running_key(block["text"])
                occurrences[key].add(page["page"])
                candidates.append((block, region, key, page))
    threshold = max(2, math.ceil(len(pages) * 0.5))
    for block, region, key, page in candidates:
        page_number_only = bool(re.fullmatch(r"(?:page\s*)?[-–—]?\s*\d+\s*[-–—]?", normalized(block["text"]), re.I))
        if page_number_only and region == "footer" and block["bbox"][1] <= page["height"] * 0.92:
            page_number_only = False  # Avoid numeric footnote markers above the page-number band.
        venue_footer = bool(region == "footer" and block["bbox"][1] > page["height"] * 0.90
                            and len(normalized(block["text"])) <= 250
                            and re.search(r"\b(?:conference|proceedings|journal|copyright|preprint)\b|©|all rights reserved",
                                          block["text"], re.I))
        permission_header = bool(region == "header" and re.search(r"\b(?:provided proper attribution|hereby grants? permission|permission to reproduce|permission is granted)\b", block["text"], re.I))
        if len(occurrences[key]) >= threshold or page_number_only or venue_footer or permission_header:
            block["kind"] = region
            block["detection"] = ("repeated margin text" if len(occurrences[key]) >= threshold else
                                  "page number in margin" if page_number_only else "top attribution/permission notice" if permission_header else "venue/copyright notice in bottom margin")


    for page in pages:
        ordered = sorted(page["blocks"], key=lambda block: ((block.get("bbox") or [0, 0])[1], (block.get("bbox") or [0, 0])[0]))
        previous = None
        for block in ordered:
            if previous and previous.get("kind") == "header" and previous.get("detection", "").startswith("top attribution/permission") and block.get("kind") == TEXT and block.get("bbox"):
                a = previous["bbox"]; b = block["bbox"]
                overlap = min(a[2], b[2]) - max(a[0], b[0])
                if 0 <= b[1] - a[3] <= 20 and overlap > 0 and len(normalized(block["text"])) <= 180:
                    block["kind"] = "header"
                    block["detection"] = "top attribution/permission notice continuation"
            previous = block


def block_baseline(block: dict[str, Any]) -> float:
    values = [span["bbox"][3] for span in block.get("spans", [])
              if span.get("script") == "baseline" and span.get("bbox")]
    if values:
        return statistics.median(values)
    bbox = block.get("bbox") or [0, 0, 0, 0]
    return (bbox[1] + bbox[3]) / 2


def is_short_math_fragment(block: dict[str, Any]) -> bool:
    text = normalized(block.get("text", ""))
    if not text or len(text) > 30 or re.search(r"\b(?:the|and|where|which|with|from|that)\b", text, re.I):
        return False
    if re.search(r"[=+^≈≤≥<>±×÷∑∫√]|[αβγδεζηθικλμνξοπρστυφχψω]", text):
        return True
    return any(re.search(r"math|cmmi|cmsy|cmex|symbol|mtmi|cmr", str(font), re.I)
               for font in block.get("fonts", []))


def attach_formula_numbers(page: dict[str, Any]) -> None:
    """Keep a right-aligned equation number with its expression during XY cuts."""
    text_blocks = [b for b in page["blocks"] if b["kind"] == TEXT and b.get("bbox")]
    for number_block in text_blocks:
        if not FORMULA_NO_RE.fullmatch(normalized(number_block["text"])):
            continue
        best = None
        for target in text_blocks:
            if target is number_block:
                continue
            target_text = normalized(target["text"])
            equation_like = bool(re.search(r"[=≈≤≥<>±×÷∑∫√]", target_text)) or any(
                char in "αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ" for char in target_text)
            if not equation_like:
                continue
            a = number_block["bbox"]; b = target["bbox"]
            if a[0] < b[2] - 2:
                continue  # Equation numbers are attached only on the right.
            midpoint = page["width"] / 2
            number_center = (a[0] + a[2]) / 2
            if (b[2] <= midpoint and number_center > midpoint) or (b[0] >= midpoint and number_center < midpoint):
                continue  # Do not bind a number from the other page column.
            intervening = any(
                other is not target and other is not number_block and other.get("bbox")
                and other["bbox"][0] > b[2] + 2 and other["bbox"][0] < a[0] - 2
                and min(a[3], other["bbox"][3]) - max(a[1], other["bbox"][1]) > min(a[3] - a[1], other["bbox"][3] - other["bbox"][1]) * 0.2
                and not is_short_math_fragment(other)
                for other in text_blocks)
            if intervening:
                continue  # A separate text region lies between the expression and number.
            overlap = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            if overlap < min(a[3] - a[1], b[3] - b[1]) * 0.45:
                continue
            distance = max(0, a[0] - b[2], b[0] - a[2])
            if distance <= 180 and (best is None or distance < best[0]):
                best = (distance, target)
        if best:
            target = best[1]
            number_block["kind"] = "formula_number"
            number_block["attached_to"] = target["block_id"]
            target["formula_number"] = normalized(number_block["text"])
            target["formula_number_block_id"] = number_block["block_id"]
            target["formula_number_verification"] = "required"


def order_pages(pages: list[dict[str, Any]]) -> None:
    mark_running_matter(pages)
    for page in pages:
        sizes = [b["font_size"] for b in page["blocks"] if b["kind"] == TEXT and b.get("font_size")]
        median_size = statistics.median(sizes) if sizes else 0
        for block in page["blocks"]:
            if block["kind"] != TEXT or not block.get("bbox"):
                continue
            text = normalized(block["text"])
            vertical_margin = block.get("orientation") == "vertical" and (
                block["bbox"][2] < page["width"] * 0.15 or block["bbox"][0] > page["width"] * 0.85)
            if vertical_margin:
                block["kind"] = "margin_note"
                block["detection"] = "vertical text outside the central body region"
                continue
            small = median_size and block.get("font_size") and block["font_size"] < median_size * 0.97
            marker = bool(re.match(r"^(?:\d+|[*†‡§∗]|\[\d+\])", text))
            above_separator = any(0 <= block["bbox"][1] - y <= 120 for y in page.get("footnote_separators", []))
            explicit = bool(re.match(r"^(?:[*†‡§∗]|received\b|corresponding author\b)", text, re.I))
            if small and block["bbox"][1] > page["height"] * 0.55 and (above_separator and marker or explicit):
                block["kind"] = "footnote"
                block["detection"] = "small bottom text with separator or explicit footnote marker"
        footnote_boxes = [block["bbox"] for block in page["blocks"] if block["kind"] == "footnote" and block.get("bbox")]
        for block in page["blocks"]:
            if block["kind"] != TEXT or not block.get("bbox") or not block.get("font_size"):
                continue
            small = median_size and block["font_size"] < median_size * 0.97
            contained_in_footnote = any(
                min(block["bbox"][2], box[2]) - max(block["bbox"][0], box[0]) > 0
                and block["bbox"][1] >= box[1] - 2 and block["bbox"][1] <= box[3] + 24
                for box in footnote_boxes)
            if small and block["bbox"][1] > page["height"] * 0.55 and contained_in_footnote:
                block["kind"] = "footnote"
                block["detection"] = "small bottom text continuing or nested in an explicit footnote region"
        attach_formula_numbers(page)
        body = [b for b in page["blocks"] if b["kind"] in {TEXT, "table", "image"}]
        located = [b for b in body if b.get("bbox")]
        unlocated = [b for b in body if not b.get("bbox")]
        ordered = order_xy(located)
        ordered += sorted(unlocated, key=lambda b: b.get("original_block_index", 0))
        start = 0
        while start < len(ordered):
            split_from = ordered[start].get("split_from")
            end = start + 1
            while split_from and end < len(ordered) and ordered[end].get("split_from") == split_from:
                end += 1
            if end - start > 1:
                ordered[start:end] = sorted(ordered[start:end], key=lambda block: int(
                    re.search(r"_s(\d+)$", block["block_id"]).group(1)) if re.search(r"_s(\d+)$", block["block_id"]) else 0)
            start = end
        page["ordering_warnings"] = []
        for block in unlocated:
            block["order_warning"] = "Missing bbox; appended in source order rather than placed at a fabricated coordinate."
            page["ordering_warnings"].append(f"{block['block_id']} has no bbox and was appended in source order.")
        attached = defaultdict(list)
        for block in page["blocks"]:
            if block["kind"] == "formula_number" and block.get("attached_to"):
                attached[block["attached_to"]].append(block)
        expanded = []
        consumed_formula_fragments = set()
        for index, block in enumerate(ordered):
            if block["block_id"] in consumed_formula_fragments:
                continue
            expanded.append(block)
            for number in attached.get(block["block_id"], []):
                following = index + 1
                while following < len(ordered):
                    candidate = ordered[following]
                    if (candidate["kind"] == TEXT and candidate.get("bbox") and number.get("bbox")
                            and candidate["bbox"][0] < number["bbox"][0]
                            and abs(block_baseline(candidate) - block_baseline(block)) <= 10
                            and is_short_math_fragment(candidate)):
                        expanded.append(candidate)
                        consumed_formula_fragments.add(candidate["block_id"])
                        following += 1
                    else:
                        break
                expanded.append(number)
        ordered = expanded
        if page["page"] == 1:
            front_end = next((index for index, block in enumerate(ordered)
                              if block["kind"] == TEXT and ABSTRACT_RE.match(normalized(block.get("text", "")))), 0)
            if front_end:
                ordered[:front_end] = sorted(ordered[:front_end], key=lambda block: (
                    block.get("original_block_index", 0),
                    int(re.search(r"_s(\d+)$", block["block_id"]).group(1)) if re.search(r"_s(\d+)$", block["block_id"]) else 0))
        ordered += sorted([b for b in page["blocks"] if b["kind"] == "footnote"],
                          key=lambda b: b["bbox"][1] if b.get("bbox") else 0)
        for index, block in enumerate(ordered, 1):
            block["reading_order"] = index
        page["ordered_block_ids"] = [b["block_id"] for b in ordered]


def nearest_caption(blocks: list[dict[str, Any]], image: dict[str, Any]) -> dict[str, Any] | None:
    if not image.get("bbox"):
        return None
    candidates = []
    for block in blocks:
        if block["kind"] != TEXT or not CAPTION_RE.match(normalized(block["text"])) or not block.get("bbox"):
            continue
        vertical_below = block["bbox"][1] - image["bbox"][3]
        vertical_above = image["bbox"][1] - block["bbox"][3]
        horizontal_overlap = min(image["bbox"][2], block["bbox"][2]) - max(image["bbox"][0], block["bbox"][0])
        narrower = max(1, min(image["bbox"][2] - image["bbox"][0], block["bbox"][2] - block["bbox"][0]))
        if horizontal_overlap < narrower * 0.25:
            continue
        if -10 <= vertical_below <= 180 or -10 <= vertical_above <= 100:
            distance = min(abs(vertical_below), abs(vertical_above))
            candidates.append((distance, block))
    return min(candidates, key=lambda pair: pair[0])[1] if candidates else None


def formula_record(block: dict[str, Any]) -> dict[str, Any] | None:
    text = normalized(block["text"])
    if len(text) > 700:
        return None
    math_chars = sum(char in "∑∏∫√∞≈≠≤≥±×÷∂∇αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ" for char in text)
    number = FORMULA_NO_RE.search(text)
    number_text = number.group(0) if number else block.get("formula_number")
    number_only = bool(FORMULA_NO_RE.fullmatch(text))
    math_font = any(re.search(r"math|cmmi|cmsy|cmex|symbol|mtmi", str(font), re.I) for font in block.get("fonts", []))
    # A math font often supplies only author markers such as ∗ or †. It is
    # insufficient by itself for an unnumbered formula candidate.
    equation_like = math_chars >= 1 or bool(re.search(r"[=≈≤≥<>±×÷∑∫√]", text))
    if number_only:
        return None  # Numbers attach only through the geometry-gated page pass.
    if not number:
        if not equation_like or len(text) > 300:
            return None
        words = re.findall(r"[A-Za-z]{2,}", text)
        prose_markers = re.search(r"\b(?:the|and|we|is|are|was|were|used|use|using|for|both|with|from|respectively)\b", text, re.I)
        if (math_chars == 0 and len(block.get("lines", [])) > 2) or len(words) > 18 or (len(words) > 8 and prose_markers):
            return None
    if number and not (equation_like or math_font):
        return None
    if not number and len(text.split()) > 35:
        return None
    note = "Raw Unicode and font/script geometry preserved; LaTeX is not guessed."
    if block.get("formula_number_verification"):
        note += " Adjacent equation number requires visual verification."
    return {"formula_id": f"formula_{block['block_id']}", "number": number_text,
            "number_block_id": block.get("formula_number_block_id"),
            "page": block["page"], "block_id": block["block_id"], "bbox": block["bbox"],
            "text": block["text"], "latex": None, "spans": block.get("spans", []),
            "source_tool": block["source_tool"], "note": note}


def page_formula_clusters(page: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Join short mathematical fragments only on the same baseline and within one display band."""
    by_id = {block["block_id"]: block for block in page["blocks"]}
    clusters: dict[str, dict[str, Any]] = {}
    consumed: set[str] = set()
    for target in page["blocks"]:
        if target["kind"] != TEXT or not target.get("bbox"):
            continue
        number_block = by_id.get(target.get("formula_number_block_id"))
        if target.get("formula_number") and (not number_block or not number_block.get("bbox")):
            continue
        if not target.get("formula_number") and ("=" not in target.get("text", "") or len(target["text"]) > 300):
            continue
        fragments = []
        for other in page["blocks"]:
            if other is target or other is number_block or other["kind"] != TEXT or not other.get("bbox"):
                continue
            a = target["bbox"]; b = other["bbox"]
            if number_block:
                n = number_block["bbox"]
                in_horizontal_span = b[0] >= a[0] + 2 and b[2] <= n[2] + 2
            else:
                in_horizontal_span = b[0] >= a[0] + 2 and b[0] - a[2] <= 220
            same_baseline = abs(block_baseline(other) - block_baseline(target)) <= 10
            if in_horizontal_span and same_baseline and is_short_math_fragment(other):
                fragments.append(other)
        if not fragments or (not number_block and len(fragments) < 2):
            continue
        fragments.sort(key=lambda block: (block["bbox"][0], block["bbox"][1]))
        merged = dict(target)
        parts = [target] + fragments
        merged["text"] = "".join(block["text"] for block in parts)
        merged["bbox"] = union_bbox([block["bbox"] for block in parts])
        merged["spans"] = [span for block in parts for span in block.get("spans", [])]
        merged["fonts"] = sorted({font for block in parts for font in block.get("fonts", [])})
        record = formula_record(merged)
        if record:
            record["fragment_block_ids"] = [block["block_id"] for block in parts]
            record["note"] += " Short same-baseline mathematical fragments were concatenated without adding characters."
            clusters[target["block_id"]] = record
            consumed.update(block["block_id"] for block in fragments)
    return clusters, consumed


def consolidate_formula_numbers(formulas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return candidates unchanged; attachment is exclusively geometry-gated per page."""
    # A second document-level pass lacks page width and intervening-block context,
    # and can attach a number from the opposite column. Do not reintroduce it.
    return list(formulas)


def is_affiliation_line(value: str) -> bool:
    return bool(AFFILIATION_RE.search(value) or re.search(r"\b(?:AI|R&D)\b", value))


def author_role_parts(block: dict[str, Any]) -> dict[str, Any] | None:
    """Separate a leading person-name line from affiliation/email lines without deleting evidence."""
    raw_lines = block.get("lines") or block.get("text", "").splitlines()
    lines = [normalized(line) for line in raw_lines if normalized(line)]
    if not lines:
        return None
    name_text = None
    for line in lines[:2]:
        candidate = re.sub(r"[∗*†‡§]+$", "", line).strip()
        words = candidate.split()
        if (2 <= len(words) <= 6 and 4 <= len(candidate) <= 100 and "@" not in candidate
                and not is_affiliation_line(candidate) and all(any(char.isalpha() for char in word) for word in words)
                and not re.match(r"^(?:abstract|keywords?|introduction|references)\b", candidate, re.I)):
            name_text = line
            break
    emails = sorted({email for line in lines for pattern in (r"\{[^{}]+\}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
                     for email in re.findall(pattern, line)})
    affiliation_lines = [line for line in lines if "@" not in line and is_affiliation_line(line)]
    if name_text in affiliation_lines:
        name_text = None  # An affiliation-only block must not become a person merely because it has two words.
    if not name_text and not affiliation_lines and not emails:
        return None
    return {"name_text": name_text, "name": re.sub(r"[∗*†‡§]+$", "", name_text).strip() if name_text else None,
            "affiliations": affiliation_lines, "emails": emails}


def link_cross_page_tables(document: dict[str, Any]) -> None:
    """Link only strongly supported continued tables; preserve every page part."""
    groups: list[dict[str, Any]] = []
    pages = {page["page"]: page for page in document["pages"]}
    by_page: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for table in document["tables"]:
        by_page[table["page"]].append(table)
    for page_number in sorted(by_page):
        if page_number + 1 not in by_page or not by_page[page_number] or not by_page[page_number + 1]:
            continue
        previous = by_page[page_number][-1]
        current = by_page[page_number + 1][0]
        if previous.get("n_cols", 0) < 2 or previous.get("n_cols") != current.get("n_cols"):
            continue
        if not previous.get("matrix") or not current.get("matrix") or len(previous["matrix"]) < 2 or len(current["matrix"]) < 2:
            continue
        first_page = pages[page_number]; second_page = pages[page_number + 1]
        a = previous.get("bbox"); b = current.get("bbox")
        if not a or not b or a[3] < first_page["height"] * 0.55 or b[1] > second_page["height"] * 0.45:
            continue
        overlap = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
        widths = [max(1.0, a[2] - a[0]), max(1.0, b[2] - b[0])]
        if overlap < 0.8 * min(widths) or max(widths) / min(widths) > 1.15:
            continue
        previous_header = [normalized(cell) for cell in previous["matrix"][0]]
        current_header = [normalized(cell) for cell in current["matrix"][0]]
        if previous_header != current_header or not any(previous_header):
            continue
        new_caption = False
        for block in second_page["blocks"]:
            if block.get("kind") != TEXT or not block.get("bbox") or block["bbox"][3] > b[1] + 2 or b[1] - block["bbox"][3] > 60:
                continue
            caption = normalized(block.get("text", ""))
            if CAPTION_RE.match(caption) and not re.search(r"continued|contin\.|续表", caption, re.I):
                new_caption = True
        if new_caption:
            continue
        logical_id = previous.get("logical_table_id") or f"logical_table_{len(groups) + 1}"
        group = next((item for item in groups if item["logical_table_id"] == logical_id), None)
        if group is None:
            group = {"logical_table_id": logical_id, "part_table_ids": [previous["table_id"]],
                     "pages": [previous["page"]], "parts": [{"table_id": previous["table_id"], "page": previous["page"], "bbox": previous["bbox"]}],
                     "matrix": [list(row) for row in previous["matrix"]],
                     "header_rows_removed_from_continuations": 0,
                     "note": "Adjacent parts have identical first rows and compatible geometry; repeated headers are omitted only in this derived matrix. Verify the logical grouping visually."}
            groups.append(group)
            previous["logical_table_id"] = logical_id
        current["logical_table_id"] = logical_id
        current["continuation_of"] = previous["table_id"]
        current["repeated_header_rows"] = 1
        group["part_table_ids"].append(current["table_id"])
        group["pages"].append(current["page"])
        group["parts"].append({"table_id": current["table_id"], "page": current["page"], "bbox": current["bbox"]})
        group["matrix"].extend(list(row) for row in current["matrix"][1:])
        group["header_rows_removed_from_continuations"] += 1
    document["table_groups"] = groups


def split_numbered_headings(page: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Join a number/title pair only when both came from the same PDF block."""
    blocks = [block for block in page["blocks"] if block.get("kind") == TEXT and block.get("bbox")]
    combined: dict[str, dict[str, Any]] = {}
    consumed: set[str] = set()
    for number_block in blocks:
        source_id = number_block.get("split_from")
        number = normalized(number_block.get("text", ""))
        if not source_id or not re.fullmatch(r"\d+(?:\.\d+)*", number):
            continue
        candidates = [block for block in blocks if block is not number_block
                      and block.get("split_from") == source_id and block["block_id"] not in consumed]
        if len(candidates) != 1:
            continue
        title_block = candidates[0]
        title = normalized(title_block.get("text", ""))
        a = number_block["bbox"]; b = title_block["bbox"]
        adjacent = (number_block.get("reading_order") is not None and title_block.get("reading_order") is not None
                    and title_block["reading_order"] - number_block["reading_order"] == 1)
        vertical_overlap = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        if (not adjacent or not title or len(number) + len(title) >= 140 or CAPTION_RE.match(title)
                or b[0] < a[2] - 1 or b[0] - a[2] > 40
                or vertical_overlap < 0.7 * min(a[3] - a[1], b[3] - b[1])):
            continue
        merged = dict(number_block)
        merged["text"] = number + "\n" + title
        merged["lines"] = list(number_block.get("lines", [])) + list(title_block.get("lines", []))
        merged["bbox"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
        merged["bold_ratio"] = max(number_block.get("bold_ratio", 0), title_block.get("bold_ratio", 0))
        merged["_heading_block_ids"] = [number_block["block_id"], title_block["block_id"]]
        combined[number_block["block_id"]] = merged
        consumed.add(title_block["block_id"])
    return combined, consumed


def extend_unbalanced_appendix_heading(page: dict[str, Any], block: dict[str, Any]) -> tuple[str, list[str]]:
    """Complete a quoted Appendix heading only when its closing line is typographically proven."""
    text = normalized(block.get("text", ""))
    original_ids = [block["block_id"]]
    if not re.match(r"^appendix\b", text, re.I) or text.count("“") <= text.count("”"):
        return text, original_ids
    by_id = {item["block_id"]: item for item in page["blocks"]}
    ordered = page.get("ordered_block_ids", [])
    try:
        position = ordered.index(block["block_id"])
    except ValueError:
        return text, original_ids
    parts = [text]
    ids = original_ids.copy()
    previous = block
    for next_id in ordered[position + 1:position + 4]:
        candidate = by_id[next_id]
        if candidate.get("kind") != TEXT or not candidate.get("bbox") or len(candidate.get("lines", [])) != 1:
            break
        value = normalized(candidate.get("text", ""))
        a = previous["bbox"]; b = candidate["bbox"]
        same_size = abs((candidate.get("font_size") or 0) - (block.get("font_size") or 0)) <= 0.2
        centered = abs((a[0] + a[2]) / 2 - (b[0] + b[2]) / 2) <= 4
        if (not value or len(value) >= 140 or not same_size or not centered
                or candidate.get("bold_ratio", 0) < 0.45 or not 0 <= b[1] - a[3] <= 4
                or HEADING_RE.match(value) or CAPTION_RE.match(value)):
            break
        parts.append(value)
        ids.append(next_id)
        previous = candidate
        combined = "\n".join(parts)
        if combined.count("“") <= combined.count("”"):
            return combined, ids
    return text, original_ids


def group_page_figures(page: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Group captioned image components and retain figure text outside narrative order."""
    images = [block for block in page["blocks"] if block.get("kind") == "image" and block.get("bbox")]
    by_id = {block["block_id"]: block for block in page["blocks"]}
    grouped: dict[str, dict[str, Any]] = {}
    for image in images:
        caption = nearest_caption(page["blocks"], image)
        key = caption["block_id"] if caption else image["block_id"]
        group = grouped.setdefault(key, {"images": [], "caption": caption})
        group["images"].append(image)
    captioned_keys = [key for key, group in grouped.items() if group["caption"] and group["caption"].get("bbox")]
    if len(captioned_keys) == 1:
        target_key = captioned_keys[0]
        target = grouped[target_key]
        caption = target["caption"]
        target_boxes = [image["bbox"] for image in target["images"]]
        target_left = min(box[0] for box in target_boxes)
        target_right = max(box[2] for box in target_boxes)
        for key, candidate in list(grouped.items()):
            if key == target_key or candidate["caption"]:
                continue
            image = candidate["images"][0]
            box = image["bbox"]
            overlap = max(0.0, min(box[2], target_right) - max(box[0], target_left))
            if (box[3] > caption["bbox"][1] + 2 or overlap < 0.5 * max(1.0, box[2] - box[0])
                    or min(abs(box[1] - target_box[3]) for target_box in target_boxes) > 400):
                continue
            blocked = False
            for text_block in page["blocks"]:
                if text_block.get("kind") != TEXT or not text_block.get("bbox"):
                    continue
                text_box = text_block["bbox"]
                if not (box[3] - 2 <= text_box[1] and text_box[3] <= caption["bbox"][1] + 2):
                    continue
                if len(normalized(text_block.get("text", ""))) > 180 and len(text_block.get("lines", [])) > 3:
                    blocked = True
                    break
            if not blocked:
                target["images"].extend(candidate["images"])
                del grouped[key]
    figures: list[dict[str, Any]] = []
    excluded: set[str] = set()
    for key, group in grouped.items():
        members = sorted(group["images"], key=lambda block: (
            block.get("reading_order") if block.get("reading_order") is not None else 10**9,
            block.get("original_block_index", 10**9), block["block_id"]))
        caption = group["caption"]
        representative = members[0]
        figure_id = f"figure_{key}" if caption else f"figure_{representative['block_id']}"
        text_members: list[dict[str, Any]] = []
        if caption and caption.get("bbox"):
            image_boxes = [image["bbox"] for image in members]
            left = min(box[0] for box in image_boxes) - 3
            right = max(box[2] for box in image_boxes) + 3
            top = min(box[1] for box in image_boxes) - 25
            caption_top = caption["bbox"][1]
            for block in page["blocks"]:
                if (block.get("kind") != TEXT or not block.get("bbox") or block["block_id"] == caption["block_id"]):
                    continue
                text = normalized(block.get("text", ""))
                box = block["bbox"]
                center_x = (box[0] + box[2]) / 2
                if not (top <= box[1] and box[3] <= caption_top + 2 and left <= center_x <= right):
                    continue
                if (not text or len(text) > 180 or (len(block.get("lines", [])) > 4 and box[3] - box[1] > 35)
                        or CAPTION_RE.match(text)
                        or (HEADING_RE.match(text) and block.get("bold_ratio", 0) >= 0.45)
                        or text.casefold().rstrip(":：") in COMMON_HEADINGS):
                    continue
                text_members.append(block)
        for position, image in enumerate(members):
            image["figure_id"] = figure_id
            image["element_type"] = "figure" if position == 0 else "figure_component"
            if position:
                excluded.add(image["block_id"])
        for block in text_members:
            block["figure_id"] = figure_id
            block["element_type"] = "figure_text"
            excluded.add(block["block_id"])
        all_members = members + text_members
        boxes = [block["bbox"] for block in all_members]
        figures.append({"figure_id": figure_id, "page": page["page"],
            "block_id": representative["block_id"], "bbox": [min(box[0] for box in boxes),
            min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)],
            "caption": caption["text"] if caption else None,
            "caption_block_id": caption["block_id"] if caption else None,
            "caption_verification": "required" if caption else None,
            "source_tool": representative["source_tool"],
            "component_block_ids": [block["block_id"] for block in members],
            "text_block_ids": [block["block_id"] for block in text_members],
            "component_count": len(members),
            "text_preservation": "Figure-internal text remains in page blocks with locators but is excluded from narrative reading order and section content."})
    captioned_ids = {figure["caption_block_id"] for figure in figures if figure.get("caption_block_id")}
    for caption in page["blocks"]:
        text = normalized(caption.get("text", ""))
        if (caption.get("kind") != TEXT or not caption.get("bbox") or caption["block_id"] in captioned_ids
                or not re.match(r"^(?:figure|fig\.?)\s*[A-Za-z]?\d+\s*:", text, re.I)):
            continue
        caption_box = caption["bbox"]
        candidates = []
        for block in page["blocks"]:
            if (block.get("kind") not in {TEXT, "footnote", "margin_note"} or not block.get("bbox")
                    or block["block_id"] == caption["block_id"] or (block.get("font_size") or 99) > 10.05):
                continue
            value = normalized(block.get("text", ""))
            box = block["bbox"]
            center_x = (box[0] + box[2]) / 2
            if not (caption_box[1] - 300 <= box[3] <= caption_box[1] + 2
                    and caption_box[0] - 20 <= center_x <= caption_box[2] + 20):
                continue
            if (not value or len(value) > 180 or CAPTION_RE.match(value)
                    or (HEADING_RE.match(value) and block.get("bold_ratio", 0) >= 0.45)
                    or value.casefold().rstrip(":：") in COMMON_HEADINGS):
                continue
            candidates.append(block)
        nearby = [block for block in candidates if block["bbox"][3] >= caption_box[1] - 160]
        blocked = any(block.get("kind") == TEXT and block["block_id"] != caption["block_id"] and block.get("bbox")
                      and caption_box[1] - 160 <= block["bbox"][3] <= caption_box[1] + 2
                      and caption_box[0] - 20 <= (block["bbox"][0] + block["bbox"][2]) / 2 <= caption_box[2] + 20
                      and len(normalized(block.get("text", ""))) > 180
                      for block in page["blocks"])
        if blocked:
            continue
        numeric_ticks = [block for block in nearby
                         if re.fullmatch(r"[\d\s.,%]+", normalized(block.get("text", "")))
                         and re.search(r"\d", normalized(block.get("text", "")))]
        lengths = [len(normalized(block.get("text", ""))) for block in nearby]
        if nearby:
            horizontal_coverage = ((max(block["bbox"][2] for block in nearby) - min(block["bbox"][0] for block in nearby))
                                   / max(1.0, caption_box[2] - caption_box[0]))
            nearest_gap = min(caption_box[1] - block["bbox"][3] for block in nearby)
        else:
            horizontal_coverage = 0.0
            nearest_gap = 999.0
        diagram_evidence = bool(len(nearby) >= 4 and statistics.median(lengths) <= 45
                                and horizontal_coverage >= 0.25 and -2 <= nearest_gap <= 70)
        if len(numeric_ticks) < 2 and not diagram_evidence:
            continue
        candidates = nearby
        figure_id = f"figure_{caption['block_id']}"
        for block in candidates:
            if block["kind"] != TEXT:
                block["recovered_from"] = block["kind"]
                block["kind"] = TEXT
            block["figure_id"] = figure_id
            block["element_type"] = "figure_text"
            excluded.add(block["block_id"])
        boxes = [block["bbox"] for block in candidates]
        figures.append({"figure_id": figure_id, "page": page["page"], "block_id": caption["block_id"],
            "bbox": [min(box[0] for box in boxes), min(box[1] for box in boxes),
                     max(box[2] for box in boxes), max(box[3] for box in boxes)],
            "caption": caption["text"], "caption_block_id": caption["block_id"],
            "caption_verification": "required", "source_tool": candidates[0]["source_tool"],
            "component_block_ids": [], "text_block_ids": [block["block_id"] for block in candidates],
            "component_count": 0, "vector": True,
            "detection": ("same-column small-text vector figure with at least two numeric tick blocks"
                          if len(numeric_ticks) >= 2 else
                          "caption-adjacent short-label vector diagram with horizontal coverage and no long-prose barrier"),
            "text_preservation": "Vector-axis and legend text remains in page blocks with locators but is excluded from narrative reading order, running matter and section content."})
    figures.sort(key=lambda figure: figure["block_id"])
    ordered = [block_id for block_id in page.get("ordered_block_ids", []) if block_id not in excluded]
    return figures, ordered


def classify_document(pages: list[dict[str, Any]]) -> dict[str, Any]:
    for page in pages:
        for block in page["blocks"]:
            text = normalized(block.get("text", ""))
            if (block.get("kind") in {"footnote", "header", "footer"}
                    and re.match(r"^(?:figure|fig\.?)\s*[A-Za-z]?\d+\s*:", text, re.I)):
                block["recovered_from"] = block["kind"]
                block["kind"] = TEXT
                block["detection"] = "explicit figure caption recovered from running-matter classification"
    all_sizes = [b["font_size"] for p in pages for b in p["blocks"] if b["kind"] == TEXT and b.get("font_size")]
    median_size = statistics.median(all_sizes) if all_sizes else 0
    title_candidates = []
    first_is_source_page_one = bool(pages and pages[0].get("page") == 1)
    for block in pages[0]["blocks"] if first_is_source_page_one else []:
        if block["kind"] == TEXT and block.get("bbox") and block["bbox"][1] < pages[0]["height"] * 0.42:
            text = normalized(block["text"])
            vertical = block.get("orientation") == "vertical" or (
                not block.get("orientation") and block["bbox"][3] - block["bbox"][1] > 2 * (block["bbox"][2] - block["bbox"][0]))
            if not vertical and not re.match(r"^arxiv\s*:", text, re.I) and 3 <= len(text) <= 400:
                title_candidates.append(block)
    title_block = max(title_candidates, key=lambda b: (b.get("font_size") or 0, -(b["bbox"][1])), default=None)
    title_parts = [title_block] if title_block else []
    if title_block:
        following = sorted((block for block in title_candidates if block is not title_block),
                           key=lambda block: block.get("original_block_index", 0))
        previous = title_block
        for candidate in following:
            if candidate.get("original_block_index", -10) != previous.get("original_block_index", -1) + 1:
                continue
            a = previous["bbox"]; b = candidate["bbox"]
            same_size = abs((candidate.get("font_size") or 0) - (previous.get("font_size") or 0)) <= 0.5
            aligned = abs((a[0] + a[2]) - (b[0] + b[2])) <= 40 or abs(a[0] - b[0]) <= 10
            if same_size and aligned and 0 <= b[1] - a[3] <= 20:
                title_parts.append(candidate)
                previous = candidate
    title_block_ids = [block["block_id"] for block in title_parts]
    document: dict[str, Any] = {"title": "\n".join(block["text"] for block in title_parts) if title_parts else None,
                                "title_evidence": title_block["block_id"] if title_block else None,
                                "title_block_ids": title_block_ids,
                                "authors": [], "affiliations": [], "emails": [], "abstract": "", "keywords": "",
                                "sections": [], "figures": [], "tables": [], "formulas": [],
                                "references": [], "headers_footers": [], "footnotes": [], "margin_notes": [],
                                "continuations": [], "section_tree": [], "hierarchy_warnings": [], "table_groups": [], "pages": pages}
    def append_section(new_section: dict[str, Any]) -> None:
        new_section["parent_section_id"] = None
        new_section["children"] = []
        number = new_section.get("number")
        if number and "." in number:
            expected_parent = number.rsplit(".", 1)[0]
            parent = next((item for item in reversed(document["sections"]) if item.get("number") == expected_parent), None)
            if parent:
                new_section["parent_section_id"] = parent["section_id"]
                parent["children"].append(new_section["section_id"])
            else:
                note = f"Heading {number} has no detected parent {expected_parent}; no synthetic ancestor was created."
                new_section["hierarchy_note"] = note
                document["hierarchy_warnings"].append({"section_id": new_section["section_id"], "note": note})
        document["sections"].append(new_section)
    section = None
    in_abstract = False
    in_references = False
    in_keywords = False
    front_matter_open = first_is_source_page_one
    for page in pages:
        for block in page["blocks"]:
            if block["kind"] in {"header", "footer"}:
                document["headers_footers"].append({"page": page["page"], "region": block["kind"],
                    "block_id": block["block_id"], "text": block["text"], "bbox": block["bbox"],
                    "detection": block.get("detection")})
        for block in page["blocks"]:
            if block["kind"] == "margin_note":
                document["margin_notes"].append({"page": page["page"], "block_id": block["block_id"],
                    "text": block["text"], "bbox": block["bbox"], "detection": block.get("detection")})
    abstract_parts = []
    keyword_parts = []
    previous_body = None
    reference_numbered_mode = False
    reference_column_origins: dict[str, float] = {}
    for page in pages:
        by_id = {b["block_id"]: b for b in page["blocks"]}
        page_figures, narrative_order = group_page_figures(page)
        page["ordered_block_ids"] = narrative_order
        figures_by_representative = {figure["block_id"]: figure for figure in page_figures}
        split_headings, split_heading_titles = split_numbered_headings(page)
        formula_clusters, formula_fragments = page_formula_clusters(page)
        for block_id in page.get("ordered_block_ids", []):
            if block_id in split_heading_titles:
                continue
            block = split_headings.get(block_id, by_id[block_id])
            kind = block["kind"]
            if kind in {"header", "footer"}:
                document["headers_footers"].append({"page": page["page"], "region": kind,
                    "block_id": block_id, "text": block["text"], "bbox": block["bbox"],
                    "detection": block.get("detection")})
                continue
            if kind == "margin_note":
                document["margin_notes"].append({"page": page["page"], "block_id": block_id,
                    "text": block["text"], "bbox": block["bbox"], "detection": block.get("detection")})
                continue
            if kind == "footnote":
                document["footnotes"].append({"page": page["page"], "block_id": block_id,
                    "text": block["text"], "bbox": block["bbox"], "detection": block.get("detection")})
                continue
            if kind == "table":
                table = next(t for t in page["tables"] if t["table_id"] == block_id)
                document["tables"].append(table)
                continue
            if kind == "image":
                figure = figures_by_representative.get(block_id)
                if figure:
                    document["figures"].append(figure)
                continue
            if kind != TEXT:
                continue
            text = normalized(block["text"])
            if not text:
                continue
            is_caption = bool(CAPTION_RE.match(text) and (
                not re.match(r"^(?:table|表)\s*[A-Za-z]?\d+", text, re.I) or is_table_caption_text(text)))
            if is_caption:
                block["element_type"] = "caption"
                vector_figure = figures_by_representative.get(block_id)
                if vector_figure and vector_figure.get("vector"):
                    document["figures"].append(vector_figure)
                if in_references:
                    in_references = False
                continue
            abstract_match = ABSTRACT_RE.match(text)
            if abstract_match:
                front_matter_open = False
                in_abstract = True
                in_references = False
                in_keywords = False
                if abstract_match.group(1):
                    abstract_parts.append(abstract_match.group(1))
                section = {"section_id": f"s{len(document['sections']) + 1}", "level": 1,
                           "number": None, "title": "Abstract", "page": page["page"],
                           "block_id": block_id, "block_ids": [block_id]}
                append_section(section)
                previous_body = block if abstract_match.group(1) else None
                continue
            if REFERENCES_RE.match(text):
                front_matter_open = False
                in_references = True
                in_abstract = False
                in_keywords = False
                section = {"section_id": f"s{len(document['sections']) + 1}", "level": 1,
                           "number": None, "title": text, "page": page["page"],
                           "block_id": block_id, "block_ids": [block_id]}
                append_section(section)
                previous_body = None
                continue
            heading = HEADING_RE.match(text)
            heading_tokens = heading.group(2).split() if heading else []
            numeric_tokens = sum(bool(re.fullmatch(r"[\d.,:+\-–]+", token)) for token in heading_tokens)
            mostly_numeric_heading = numeric_tokens >= 2 and numeric_tokens * 2 >= len(heading_tokens)
            common_level = COMMON_HEADINGS.get(text.casefold().rstrip(":："))
            is_common = common_level is not None and len(block.get("lines", [])) <= 2
            is_numbered = bool(heading and not mostly_numeric_heading and len(text) < 140 and len(block.get("lines", [])) <= 2 and
                               (block.get("bold_ratio", 0) >= 0.45 or
                                (median_size and (block.get("font_size") or 0) >= median_size * 1.05) or
                                (len(block.get("lines", [])) == 1 and len(text) < 90 and not text.endswith("."))))
            is_reference_heading = bool(in_references and len(block.get("lines", [])) <= 2 and len(text) < 120
                                        and not text.endswith((".", "。")) and not CAPTION_RE.match(text)
                                        and not re.match(r"^(?:\[(\d{1,3})\]|(\d{1,3})[.)])\s*", text)
                                        and block.get("bold_ratio", 0) >= 0.45
                                        and median_size and (block.get("font_size") or 0) >= median_size * 1.05)
            if is_common or is_numbered or is_reference_heading:
                front_matter_open = False
                in_abstract = False
                in_references = False
                number = heading.group(1) if heading else None
                heading_text = heading.group(2) if heading else text.rstrip(":：")
                level = number.count(".") + 1 if number else common_level or 1
                heading_block_ids = list(block.get("_heading_block_ids", [block_id]))
                if number is None:
                    heading_text, appendix_ids = extend_unbalanced_appendix_heading(page, block)
                    if len(appendix_ids) > 1:
                        heading_block_ids = appendix_ids
                        split_heading_titles.update(appendix_ids[1:])
                section = {"section_id": f"s{len(document['sections']) + 1}", "level": level,
                           "number": number, "title": heading_text, "page": page["page"],
                           "block_id": block_id, "block_ids": heading_block_ids}
                for heading_id in heading_block_ids:
                    by_id[heading_id]["element_type"] = "heading"
                append_section(section)
                in_keywords = section["title"].casefold() == "keywords"
                if in_keywords:
                    keyword_parts.append(text)
                previous_body = None
                continue
            if section:
                section["block_ids"].append(block_id)
                block["section_id"] = section["section_id"]
            if in_abstract:
                if re.match(r"^(?:key\s*words?|keywords?|关键词)\b", text, re.I):
                    in_abstract = False
                    in_keywords = True
                    keyword_parts.append(text)
                else:
                    abstract_parts.append(block["text"].strip())
            elif re.match(r"^(?:key\s*words?|keywords?|关键词)\b", text, re.I):
                in_keywords = True
                keyword_parts.append(text)
            elif in_keywords and text not in keyword_parts:
                keyword_parts.append(text)
            if in_references and CAPTION_RE.match(text):
                in_references = False
            if in_references:
                block["element_type"] = "reference"
                ref_match = re.match(r"^(?:\[(\d{1,3})\]|(\d{1,3})[.)])\s*(.*)$", text, re.S)
                part = {"page": page["page"], "block_id": block_id, "bbox": block["bbox"],
                        "text": block["text"], "source_tool": block["source_tool"]}
                if ref_match:
                    reference_numbered_mode = True
                    index = int(ref_match.group(1) or ref_match.group(2))
                    document["references"].append({"index": index, "text": block["text"],
                        "page": page["page"], "block_id": block_id, "bbox": block["bbox"],
                        "source_tool": block["source_tool"], "block_ids": [block_id], "parts": [part]})
                elif reference_numbered_mode and document["references"] and document["references"][-1].get("index") is not None:
                    reference = document["references"][-1]
                    reference["text"] += "\n" + block["text"]
                    reference["block_ids"].append(block_id)
                    reference["parts"].append(part)
                    reference["continued"] = True
                    reference["assembly_note"] = "Continuation blocks are joined with a newline; parts preserve each original block and locator."
                else:
                    hanging_continuation = False
                    style = "unnumbered"
                    if block.get("bbox"):
                        x0 = block["bbox"][0]
                        center = (block["bbox"][0] + block["bbox"][2]) / 2
                        column = str(block.get("column_path") or "")
                        if not column:
                            column = "left" if center < page["width"] * 0.45 else "right" if center > page["width"] * 0.55 else "center"
                        origin = reference_column_origins.get(column)
                        if origin is None or x0 < origin:
                            reference_column_origins[column] = x0
                            origin = x0
                        hanging_continuation = bool(document["references"] and x0 > origin + 5)
                        style = "author-year/hanging-indent"
                    if hanging_continuation:
                        reference = document["references"][-1]
                        reference["text"] += "\n" + block["text"]
                        reference["block_ids"].append(block_id)
                        reference["parts"].append(part)
                        reference["continued"] = True
                        reference["assembly_note"] = "Hanging-indent continuation blocks are joined with a newline; parts preserve each original block and locator."
                    else:
                        document["references"].append({"index": None, "text": block["text"],
                            "page": page["page"], "block_id": block_id, "bbox": block["bbox"],
                            "source_tool": block["source_tool"], "block_ids": [block_id], "parts": [part],
                            "style": style,
                            "note": "Unnumbered entry start inferred from the reference column's left edge; hanging-indent blocks are continuations."})
            if CAPTION_RE.match(text) and (not re.match(r"^(?:table|表)\s*[A-Za-z]?\d+", text, re.I) or is_table_caption_text(text)):
                block["element_type"] = "caption"
            elif block.get("bbox"):
                for image in (item for item in page["blocks"] if item.get("kind") == "image" and item.get("bbox")):
                    a = block["bbox"]; b = image["bbox"]
                    overlap = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
                    if 0 <= b[1] - a[3] <= 25 and overlap >= 0.5 * max(1.0, a[2] - a[0]):
                        block["element_type"] = "figure_label"
                        break
            formula = formula_clusters.get(block_id)
            if formula is None and block_id not in formula_fragments:
                formula = formula_record(block)
            if formula:
                document["formulas"].append(formula)
                block["element_type"] = "formula_candidate"
            if page["page"] == 1 and front_matter_open and not in_references and block_id not in title_block_ids:
                roles = author_role_parts(block)
                if roles and title_block and block["bbox"] and title_block["bbox"] and block["bbox"][1] >= title_block["bbox"][3] - 2 and block["bbox"][1] < page["height"] * 0.45:
                    if roles["name_text"]:
                        document["authors"].append({"text": roles["name_text"], "name": roles["name"],
                                                    "page": 1, "block_id": block_id,
                                                    "contains_affiliation": bool(roles["affiliations"]),
                                                    "note": "Leading name line separated from affiliation/email lines; author-list membership still requires review."})
                    if roles["affiliations"]:
                        document["affiliations"].append({"text": "\n".join(roles["affiliations"]), "page": 1,
                                                         "block_id": block_id})
                    for email in roles["emails"]:
                        document["emails"].append({"text": email, "page": 1, "block_id": block_id})
            if block.get("element_type") in {"caption", "figure_label", "formula_candidate", "reference"}:
                continue
            if previous_body and page["page"] == previous_body["page"] + 1:
                left = normalized(previous_body["text"]); right = text
                excluded = {"caption", "formula_candidate", "reference"}
                if (left and right and not re.search(r"[.!?。！？:：;；]$", left)
                        and previous_body.get("element_type") not in excluded
                        and block.get("element_type") not in excluded and not in_references):
                    continuation = {"from": previous_body["block_id"], "to": block_id,
                                    "from_page": previous_body["page"], "to_page": page["page"],
                                    "from_column_path": previous_body.get("column_path"),
                                    "to_column_path": block.get("column_path"),
                                    "relation": "candidate_only", "reason": "adjacent document reading order across a page boundary and no terminal punctuation; right-to-left column transition is allowed; not auto-merged"}
                    document["continuations"].append(continuation)
            previous_body = block
        document["tables"].extend(t for t in page["tables"] if t["table_id"] not in {x["table_id"] for x in document["tables"]})
    figure_text_ids = {block_id for figure in document["figures"] for block_id in figure.get("text_block_ids", [])}
    document["footnotes"] = [item for item in document["footnotes"] if item.get("block_id") not in figure_text_ids]
    document["margin_notes"] = [item for item in document["margin_notes"] if item.get("block_id") not in figure_text_ids]
    first_page_blocks = {block["block_id"]: block for block in pages[0]["blocks"]} if pages else {}
    document["authors"].sort(key=lambda item: (
        first_page_blocks.get(item["block_id"], {}).get("original_block_index", 0),
        first_page_blocks.get(item["block_id"], {}).get("bbox", [0, 0])[1],
        first_page_blocks.get(item["block_id"], {}).get("bbox", [0, 0])[0]))
    document["abstract"] = "\n\n".join(abstract_parts)
    document["keywords"] = "\n".join(keyword_parts)
    document["formulas"] = consolidate_formula_numbers(document["formulas"])
    sections_by_id = {item["section_id"]: item for item in document["sections"]}
    def section_node(item: dict[str, Any]) -> dict[str, Any]:
        node = dict(item)
        node["children"] = [section_node(sections_by_id[child_id]) for child_id in item.get("children", []) if child_id in sections_by_id]
        return node
    document["section_tree"] = [section_node(item) for item in document["sections"] if item.get("parent_section_id") is None]
    link_cross_page_tables(document)
    return document


def document_diagnostics(document: dict[str, Any]) -> dict[str, Any]:
    source_order = []
    for page in document["pages"]:
        source_order.extend(b["block_id"] for b in sorted(
            (b for b in page["blocks"] if b["kind"] == TEXT and "original_block_index" in b),
            key=lambda b: b["original_block_index"]))
    extracted_order = [b["block_id"] for page in document["pages"]
                       for b in sorted((b for b in page["blocks"] if b["kind"] == TEXT and b.get("reading_order") is not None
                                       and "original_block_index" in b), key=lambda b: b["reading_order"])]
    source_rank = {block_id: index for index, block_id in enumerate(source_order)}
    comparable = [block_id for block_id in extracted_order if block_id in source_rank]
    moved = [block_id for index, block_id in enumerate(comparable) if source_rank[block_id] != index]
    blocks = [b for p in document["pages"] for b in p["blocks"] if b["kind"] in {TEXT, "table"}]
    located = [b for b in blocks if b.get("page") and b.get("bbox") and b.get("source_tool")]
    return {
        "source_order_text_blocks": len(source_order),
        "reordered_text_blocks": len(moved),
        "reordered_block_ids": moved[:100],
        "running_matter_blocks_separated": len(document["headers_footers"]),
        "footnotes_separated": len(document["footnotes"]),
        "logical_figures": len(document["figures"]),
        "figure_components": sum(figure.get("component_count", 1) for figure in document["figures"]),
        "figure_text_blocks_separated": sum(len(figure.get("text_block_ids", [])) for figure in document["figures"]),
        "table_cells": sum(len(t["cells"]) for t in document["tables"]),
        "formula_candidates": len(document["formulas"]),
        "evidence_locator_coverage": round(len(located) / max(1, len(blocks)), 4),
        "note": "These are measured pipeline diagnostics, not accuracy or benchmark scores."
    }


def write_document_artifacts(document: dict[str, Any], prefix: Path) -> None:
    write_json(artifact_file(prefix, ".json"), document)
    evidence_path = prefix.with_name(prefix.name + "_evidence.jsonl")
    markdown_path = prefix.with_name(prefix.name + ".md")
    with evidence_path.open("w", encoding="utf-8", newline="\n") as evidence:
        for page in document["pages"]:
            for block in page["blocks"]:
                if block["kind"] == "table":
                    continue
                record = {key: block.get(key) for key in ("page", "block_id", "kind", "bbox", "text", "source_tool", "reading_order", "column_path")}
                record["artifact"] = artifact_file(prefix, ".json").name
                evidence.write(json.dumps(record, ensure_ascii=False) + "\n")
            for table in page["tables"]:
                evidence.write(json.dumps({"page": page["page"], "block_id": table["table_id"], "kind": "table",
                                           "bbox": table["bbox"], "source_tool": table["source_tool"],
                                           "artifact": artifact_file(prefix, ".json").name}, ensure_ascii=False) + "\n")
    with markdown_path.open("w", encoding="utf-8", newline="\n") as output:
        output.write("# Evidence-preserving extraction\n\n")
        output.write("Each block identifier links to the JSON evidence index. Line breaks inside blocks are retained.\n\n")
        for page in document["pages"]:
            output.write(f"\n<!-- page {page['page']} -->\n\n## Page {page['page']}\n\n")
            by_id = {b["block_id"]: b for b in page["blocks"]}
            for block_id in page.get("ordered_block_ids", []):
                block = by_id[block_id]
                if block["kind"] == TEXT:
                    output.write(f"<!-- {block_id}; bbox={block['bbox']} -->\n{block['text']}\n\n")
                elif block["kind"] == "table":
                    table = next(t for t in page["tables"] if t["table_id"] == block_id)
                    output.write(f"<!-- {block_id}; bbox={block['bbox']} -->\n{table['markdown']}\n\n")
                elif block["kind"] == "image":
                    output.write(f"<!-- {block_id}; image; bbox={block['bbox']} -->\n[IMAGE REGION: {block_id}]\n\n")
                elif block["kind"] == "formula_number":
                    output.write(f"<!-- {block_id}; attached_to={block.get('attached_to')} -->\n{block['text']}\n\n")


def write_review_packet(document: dict[str, Any], prefix: Path, result: dict[str, Any]) -> None:
    """Write a compact agent-facing review view without duplicating all text spans."""
    packet = {key: document.get(key) for key in (
        "title", "title_evidence", "title_block_ids", "authors", "affiliations", "emails", "abstract", "keywords",
        "hierarchy_warnings", "figures", "table_groups", "formulas", "headers_footers", "footnotes",
        "margin_notes", "continuations", "diagnostics", "rendered_previews", "selected_pages",
        "source_page_count", "page_count", "scanned_pages")}
    packet["sections"] = [{key: value for key, value in section.items() if key != "block_ids"} | {
        "content_block_count": max(0, len(section.get("block_ids", [])) - 1)} for section in document["sections"]]
    def section_review(section: dict[str, Any]) -> dict[str, Any]:
        return {key: section.get(key) for key in (
            "section_id", "level", "number", "title", "page", "parent_section_id")} | {
            "children": [section_review(child) for child in section.get("children", [])]}
    packet["section_tree"] = [section_review(section) for section in document["section_tree"]]
    table_keys = ("table_id", "page", "bbox", "caption", "caption_block_id", "caption_relation", "source_tool",
                  "n_rows", "n_cols", "matrix", "spans", "header_rows", "numeric_row_gaps",
                  "numeric_multi_value_cells", "note", "warnings")
    packet["tables"] = [{key: table[key] for key in table_keys if key in table} for table in document["tables"]]
    packet["references"] = []
    for reference in document["references"]:
        summary = {key: reference[key] for key in (
            "index", "page", "block_id", "source_tool", "style", "continued") if key in reference}
        summary["text_preview"] = normalized(reference.get("text", ""))[:160]
        summary["text_characters"] = len(reference.get("text", ""))
        summary["parts"] = [{key: part[key] for key in ("page", "block_id") if key in part}
                            for part in reference.get("parts", [])]
        packet["references"].append(summary)
    formula_keys = ("formula_id", "page", "block_id", "bbox", "text", "number", "number_block_id",
                    "fragment_block_ids", "source_tool", "note")
    packet["formulas"] = [{key: formula[key] for key in formula_keys if key in formula}
                          for formula in document["formulas"]]
    packet["table_groups"] = [{key: group[key] for key in (
        "logical_table_id", "part_table_ids", "pages", "parts", "header_rows_removed_from_continuations", "note")
        if key in group} for group in document["table_groups"]]
    packet["continuations"] = [{key: item.get(key) for key in (
        "from", "to", "from_page", "to_page", "from_column_path", "to_column_path", "relation")}
        for item in document["continuations"]]
    diagnostic_notes = [item for item in result.get("uncertainty", [])
                        if "rejected table" in item.get("why", "").casefold()]
    actionable = [item for item in result.get("uncertainty", []) if item not in diagnostic_notes]
    packet.update({
        "schema_version": "pdf-evidence-review/v2",
        "full_document": artifact_file(prefix, ".json").name,
        "evidence_index": prefix.name + "_evidence.jsonl",
        "review_scope": "Review fields required by the current contract and actionable uncertainties. Consult full-document cells, formula spans, ordered IDs or exact reference text only for a specific check or correction; benign rejected-candidate diagnostics do not require exhaustive visual review.",
        "field_notes": result.get("field_notes", {}),
        "uncertainty": actionable,
        "diagnostic_notes": diagnostic_notes,
        "pages": [{"page": page["page"], "width": page["width"], "height": page["height"],
                   "ordered_block_count": len(page.get("ordered_block_ids", [])),
                   "first_block_id": page.get("ordered_block_ids", [None])[0] if page.get("ordered_block_ids") else None,
                   "last_block_id": page.get("ordered_block_ids", [None])[-1] if page.get("ordered_block_ids") else None,
                   "ordering_warnings": page.get("ordering_warnings", []),
                   "table_warning_count": len(page.get("table_warnings", []))} for page in document["pages"]],
    })
    packet_path = artifact_file(prefix, ".review.json")
    write_json(packet_path, packet)
    lines = ["# Targeted review checklist", "",
             "Use this packet first; consult the full document only for blocks that require correction.", "",
             f"- Title candidate: {document.get('title')!r}",
             f"- Authors: {len(document['authors'])}; affiliations: {len(document['affiliations'])}; emails: {len(document['emails'])}",
             f"- Abstract characters: {len(document['abstract'])}; sections: {len(document['sections'])}",
             f"- Tables: {len(document['tables'])}; formulas: {len(document['formulas'])}; references: {len(document['references'])}",
             f"- Running matter: {len(document['headers_footers'])}; footnotes: {len(document['footnotes'])}; margin notes: {len(document['margin_notes'])}",
             f"- Pages selected: {document.get('selected_pages')}; previews already rendered: {len(document.get('rendered_previews', []))}", "",
             "## Required checks", "",
             "- Confirm title, author-name membership, abstract boundaries, and section hierarchy against page 1 and relevant numbered headings.",
             "- Confirm each requested table matrix against its rendered page; do not infer a semantic header from Markdown formatting.",
             "- Confirm figure grouping and captions; figure-internal text must remain located but must not enter narrative order or section content.",
             "- Confirm equation-number links and formula fragments against rendered pages; leave LaTeX null unless independently verified.",
             "- Confirm that headers, footers, footnotes, and vertical margin notes are absent from body prose but retained in their categories.",
             "- Confirm every empty requested category against the selected-page scope and retain its field note.",
             "- Resolve or retain each actionable uncertainty; rejected-candidate diagnostics do not require exhaustive whole-document visual review.", ""]
    for table in document["tables"]:
        lines.append(f"- Table {table['table_id']} on page {table['page']}: inspect shape {table['n_rows']}x{table['n_cols']} and all spans.")
    for item in actionable:
        lines.append(f"- Resolve or retain: {item.get('what')} — {item.get('why')}")
    artifact_file(prefix, ".review.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def render_page(pdf_path: Path, page_number: int, target: Path, dpi: int = 180,
                timeout: float | None = None) -> tuple[bool, str]:
    target.parent.mkdir(parents=True, exist_ok=True)
    if fitz is not None:
        try:
            doc = fitz.open(pdf_path)
            page = doc[page_number - 1]
            page.get_pixmap(dpi=dpi, alpha=False).save(target)
            doc.close()
            return True, "pymupdf"
        except Exception:
            pass
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = target.with_suffix("")
        proc = subprocess.run([pdftoppm, "-f", str(page_number), "-l", str(page_number), "-r", str(dpi),
                               "-png", "-singlefile", str(pdf_path), str(prefix)], capture_output=True, text=True,
                              timeout=timeout or 120)
        if proc.returncode == 0 and target.exists():
            return True, "pdftoppm"
    return False, "no renderer succeeded"


def render_review_previews(pdf_path: Path, document: dict[str, Any], output: Path,
                           stem: str, deadline: float | None) -> tuple[list[dict[str, Any]], list[int]]:
    """Render review pages in one PyMuPDF session and reuse current OCR renders."""
    page_numbers = [page["page"] for page in document["pages"]]
    if len(page_numbers) <= 24:
        selected = set(page_numbers)
    else:
        selected = set(page_numbers[:1] + page_numbers[-1:])
        for category in ("tables", "formulas", "figures", "references", "footnotes"):
            selected.update(item["page"] for item in document[category])
    previews = []
    failed = []
    pending = []
    for page_number in sorted(selected):
        ocr_render = output / "rendered" / stem / f"page_{page_number:04d}.png"
        if ocr_render.is_file():
            previews.append({"page": page_number, "path": str(ocr_render), "renderer": "reused current OCR render"})
        else:
            pending.append(page_number)
    if fitz is not None and pending:
        try:
            with fitz.open(pdf_path) as source:
                for page_number in pending:
                    check_deadline(deadline)
                    preview = output / "previews" / stem / f"page_{page_number:04d}.png"
                    preview.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        source[page_number - 1].get_pixmap(dpi=130, alpha=False).save(preview)
                        previews.append({"page": page_number, "path": str(preview), "renderer": "pymupdf"})
                    except Exception:
                        failed.append(page_number)
        except Exception:
            failed.extend(pending)
            pending = []
        pending = []
    elif pending:
        for page_number in pending:
            check_deadline(deadline)
            preview = output / "previews" / stem / f"page_{page_number:04d}.png"
            rendered, renderer = render_page(pdf_path, page_number, preview, dpi=130,
                                              timeout=remaining_seconds(deadline, 120))
            if rendered:
                previews.append({"page": page_number, "path": str(preview), "renderer": renderer})
            else:
                failed.append(page_number)
    return sorted(previews, key=lambda item: item["page"]), sorted(set(failed))


def tesseract_language(command: str) -> str:
    try:
        proc = subprocess.run([command, "--list-langs"], capture_output=True, text=True, timeout=20)
        languages = set((proc.stdout or "").splitlines())
        selected = [lang for lang in ("eng", "chi_sim") if lang in languages]
        return "+".join(selected) or "eng"
    except Exception:
        return "eng"


def run_tesseract(image: Path, command: str, language: str, timeout: float = 150) -> list[dict[str, Any]]:
    proc = subprocess.run([command, str(image), "stdout", "-l", language, "--dpi", "180", "tsv"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(normalized(proc.stderr) or "tesseract failed")
    import csv
    rows = csv.DictReader(proc.stdout.splitlines(), delimiter="\t")
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        key = (row.get("page_num", "1"), row.get("block_num", "0"), row.get("par_num", "0"), row.get("line_num", "0"))
        groups[key].append(row)
    blocks = []
    for index, (_, words) in enumerate(sorted(groups.items()), 1):
        boxes = [[float(w["left"]), float(w["top"]), float(w["left"]) + float(w["width"]), float(w["top"]) + float(w["height"])] for w in words]
        confidences = [float(w["conf"]) for w in words if float(w["conf"]) >= 0]
        blocks.append({"text": " ".join(w["text"] for w in words), "bbox": union_bbox(boxes),
                       "confidence": round(sum(confidences) / len(confidences), 2) if confidences else None,
                       "lines": [" ".join(w["text"] for w in words)]})
    return blocks


def external_ocr_blocks(ocr_dir: Path | None, stem: str, page_number: int,
                        allow_flat: bool = True) -> list[dict[str, Any]] | None:
    if not ocr_dir:
        return None
    candidates = [ocr_dir / stem / f"page_{page_number:04d}.json"]
    if allow_flat:
        candidates.append(ocr_dir / f"page_{page_number:04d}.json")
    path = next((p for p in candidates if p.exists()), None)
    if not path:
        return None
    payload = load_json(path)
    raw_blocks = payload.get("blocks", []) if isinstance(payload, dict) else payload
    if not isinstance(raw_blocks, list):
        raise ValueError(f"OCR file must contain a blocks array: {path}")
    blocks = []
    for item in raw_blocks:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            raise ValueError(f"Each OCR block needs text and optional bbox/confidence: {path}")
        blocks.append({"text": item["text"], "bbox": clean_bbox(item.get("bbox")),
                       "confidence": item.get("confidence"), "lines": item["text"].splitlines()})
    return blocks


def png_dimensions(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
        if header[:8] == b"\x89PNG\r\n\x1a\n":
            import struct
            return struct.unpack(">II", header[16:24])
    except OSError:
        pass
    return None


def add_ocr_blocks(page: dict[str, Any], blocks: list[dict[str, Any]], source: str, image: Path) -> None:
    start = sum(1 for b in page["blocks"] if b["kind"] == TEXT) + 1
    dimensions = png_dimensions(image)
    for offset, item in enumerate(blocks):
        pixel_bbox = item.get("bbox")
        pdf_bbox = None
        if pixel_bbox and dimensions:
            sx = page["width"] / dimensions[0]; sy = page["height"] / dimensions[1]
            pdf_bbox = clean_bbox([pixel_bbox[0] * sx, pixel_bbox[1] * sy,
                                   pixel_bbox[2] * sx, pixel_bbox[3] * sy])
        page["blocks"].append({"kind": TEXT, "page": page["page"],
            "block_id": f"p{page['page']}_ocr{start + offset:03d}", "bbox": pdf_bbox,
            "bbox_pixels": pixel_bbox, "coordinate_system": "PDF points; origin top-left",
            "text": item["text"], "lines": item.get("lines", item["text"].splitlines()),
            "font_size": None, "bold_ratio": 0, "fonts": [], "spans": [],
            "confidence": item.get("confidence"), "source_tool": source, "column_path": ""})


def poppler_page_count(pdf_path: Path, deadline: float | None = None) -> int | None:
    command = shutil.which("pdfinfo")
    if not command:
        if fitz is not None:
            try:
                with fitz.open(pdf_path) as document:
                    return len(document)
            except Exception:
                pass
        return None
    try:
        proc = subprocess.run([command, str(pdf_path)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=remaining_seconds(deadline, 60))
        match = re.search(r"^Pages:\s+(\d+)\s*$", proc.stdout, re.M) if proc.returncode == 0 else None
        return int(match.group(1)) if match else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def extract_pdftotext(pdf_path: Path, deadline: float | None = None,
                      selected_pages: list[int] | None = None) -> list[dict[str, Any]]:
    command = shutil.which("pdftotext")
    if not command:
        raise RuntimeError("Neither PyMuPDF nor pdftotext is available.")
    arguments = [command, "-bbox-layout"]
    page_offset = 0
    if selected_pages:
        first, last = min(selected_pages), max(selected_pages)
        arguments.extend(["-f", str(first), "-l", str(last)])
        page_offset = first - 1
    arguments.extend([str(pdf_path), "-"])
    proc = subprocess.run(arguments, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=remaining_seconds(deadline, 240))
    if proc.returncode != 0:
        raise RuntimeError(normalized(proc.stderr) or "pdftotext -bbox-layout failed")
    root = ET.fromstring(proc.stdout)
    pages = []
    for page_number, element in enumerate((e for e in root.iter() if e.tag.split("}")[-1] == "page"), page_offset + 1):
        width = float(element.attrib.get("width", 0)); height = float(element.attrib.get("height", 0))
        blocks = []
        lines = [e for e in element.iter() if e.tag.split("}")[-1] == "line"]
        for index, line in enumerate(lines, 1):
            words = [e for e in line.iter() if e.tag.split("}")[-1] == "word"]
            value = " ".join("".join(word.itertext()) for word in words)
            if not value.strip():
                continue
            bbox = [float(line.attrib.get("xMin", 0)), float(line.attrib.get("yMin", 0)),
                    float(line.attrib.get("xMax", 0)), float(line.attrib.get("yMax", 0))]
            blocks.append({"kind": TEXT, "page": page_number, "block_id": f"p{page_number}_b{index:03d}",
                           "bbox": clean_bbox(bbox), "text": value, "lines": [value], "font_size": None,
                           "bold_ratio": 0, "fonts": [], "spans": [], "source_tool": "pdftotext-bbox",
                           "column_path": ""})
        if selected_pages is None or page_number in selected_pages:
            pages.append({"page": page_number, "width": width, "height": height, "blocks": blocks,
                          "tables": [], "table_warnings": ["Table structure extraction requires PyMuPDF or agent review."],
                          "footnote_separators": [], "source_tool": "pdftotext-bbox"})
    return pages


def process_pdf(pdf_path: Path, output: Path, work: Path, ocr_dir: Path | None,
                result: dict[str, Any], result_path: Path, deadline: float | None,
                stem_override: str | None = None, allow_flat_ocr: bool = True,
                selected_pages: list[int] | None = None) -> tuple[dict[str, Any], Path]:
    check_deadline(deadline)
    stem = stem_override or safe_pdf_stem(pdf_path)
    prefix = output / f"document_{stem}"
    encrypted = False
    source_page_count: int | None = None
    base_processed = int(result["input"].get("processed_pages", 0))
    if fitz is not None:
        try:
            doc = fitz.open(pdf_path)
            encrypted = bool(doc.needs_pass)
            if encrypted:
                doc.close()
                raise PermissionError("PDF is encrypted and requires a password; no password was supplied.")
            pages = []
            source_page_count = len(doc)
            page_numbers = selected_pages or list(range(1, source_page_count + 1))
            missing_pages = [number for number in page_numbers if number > source_page_count]
            if missing_pages:
                add_uncertainty(result, f"Requested pages unavailable in {pdf_path.name}",
                                f"Source has {source_page_count} pages; skipped {missing_pages}.")
            page_numbers = [number for number in page_numbers if number <= source_page_count]
            try:
                for page_number in page_numbers:
                    check_deadline(deadline)
                    pages.append(extract_fitz_page(doc[page_number - 1], page_number, deadline))
                    result["input"]["processed_pages"] = base_processed + len(pages)
                    result["input"]["current_pdf"] = str(pdf_path)
                    result["document"] = {"status": "extracting", "source_pdf": str(pdf_path),
                                          "page_count": len(pages), "pages": pages}
                    partial_path = output / f"document_{stem}.partial.json"
                    write_json(partial_path, result["document"])
                    if str(partial_path) not in result.setdefault("partial_artifacts", []):
                        result["partial_artifacts"].append(str(partial_path))
                    result["status"] = "partial"
                    result["status_reason"] = f"Extracting {pdf_path.name}: {len(pages)} pages checkpointed; review remains required."
                    write_json(result_path, result)
            finally:
                doc.close()
        except DeadlineExceeded:
            raise
        except PermissionError:
            raise
        except Exception as exc:
            check_deadline(deadline)
            add_uncertainty(result, pdf_path.name, f"PyMuPDF failed; trying pdftotext: {type(exc).__name__}: {exc}")
            pages = extract_pdftotext(pdf_path, deadline, selected_pages)
    else:
        pages = extract_pdftotext(pdf_path, deadline, selected_pages)
    if source_page_count is None:
        source_page_count = poppler_page_count(pdf_path, deadline)
        if source_page_count is not None and selected_pages:
            missing_pages = [number for number in selected_pages if number > source_page_count]
            if missing_pages:
                add_uncertainty(result, f"Requested pages unavailable in {pdf_path.name}",
                                f"Source has {source_page_count} pages; skipped {missing_pages}.")
    check_deadline(deadline)
    order_pages(pages)
    preliminary = classify_document(pages)
    preliminary.update({"source_pdf": str(pdf_path), "page_count": len(pages),
                        "source_page_count": source_page_count, "selected_pages": [p["page"] for p in pages],
                        "status": "text_extracted_ocr_pending"})
    write_document_artifacts(preliminary, prefix)
    result["document"] = preliminary
    result["status"] = "partial"
    result["status_reason"] = f"Text extraction checkpoint for {pdf_path.name}; OCR and final structure review remain."
    add_change(result, "text_checkpoint", f"Wrote preliminary structure and evidence for {pdf_path.name} before OCR.")
    write_json(result_path, result)
    tesseract = shutil.which("tesseract")
    language = tesseract_language(tesseract) if tesseract else "eng"
    ocr_pages = []
    for page in pages:
        check_deadline(deadline)
        char_count = sum(len(normalized(b.get("text", ""))) for b in page["blocks"]
                         if b["kind"] not in {"table", "image"})
        image_blocks = [b for b in page["blocks"] if b["kind"] == "image" and b.get("bbox")]
        image_area = sum(max(0, b["bbox"][2] - b["bbox"][0]) * max(0, b["bbox"][3] - b["bbox"][1])
                         for b in image_blocks)
        image_dominant = image_area >= page["width"] * page["height"] * 0.35
        # A scan can carry a header/footer text layer while the body is an image.
        needs_ocr = char_count < 20 or (image_dominant and char_count < 160)
        if not needs_ocr:
            continue
        if not image_blocks and page["source_tool"] == "pymupdf":
            if char_count == 0:
                add_uncertainty(result, f"Page {page['page']} has no text", "No text or image content was detected; the page may be blank.", page=page["page"])
            continue
        image_path = output / "rendered" / stem / f"page_{page['page']:04d}.png"
        rendered, renderer = render_page(pdf_path, page["page"], image_path,
                                         timeout=remaining_seconds(deadline, 120))
        if not rendered:
            add_uncertainty(result, f"Page {page['page']} OCR", "No text layer and page rendering failed.", page=page["page"])
            continue
        try:
            blocks = external_ocr_blocks(ocr_dir, stem, page["page"], allow_flat=allow_flat_ocr)
            source = "external-ocr"
            if blocks is None and tesseract:
                blocks = run_tesseract(image_path, tesseract, language, timeout=remaining_seconds(deadline, 150))
                source = f"tesseract:{language}"
            if blocks is None:
                ocr_pages.append(page["page"])
                add_uncertainty(result, f"Page {page['page']} requires OCR", f"Rendered with {renderer}; no external OCR JSON or tesseract is available.", page=page["page"], image=str(image_path))
                continue
            add_ocr_blocks(page, blocks, source, image_path)
            ocr_pages.append(page["page"])
            result["document"] = {"status": "ocr_in_progress", "source_pdf": str(pdf_path),
                                  "page_count": len(pages), "pages": pages}
            ocr_checkpoint = output / f"document_{stem}.ocr.partial.json"
            write_json(ocr_checkpoint, result["document"])
            if str(ocr_checkpoint) not in result.setdefault("partial_artifacts", []):
                result["partial_artifacts"].append(str(ocr_checkpoint))
            add_change(result, "ocr_fallback", f"Page {page['page']} of {pdf_path.name}: {len(blocks)} OCR blocks from {source}.")
            if char_count > 0:
                add_uncertainty(result, f"Page {page['page']} mixed text and image",
                                f"OCR supplemented an existing {char_count}-character text layer; compare OCR and text-layer blocks for duplicate running matter.",
                                page=page["page"], image=str(image_path))
            for block in page["blocks"]:
                if block.get("source_tool") == source and block.get("confidence") is not None and block["confidence"] < 70:
                    add_uncertainty(result, f"OCR block {block['block_id']}", f"Mean OCR confidence is {block['confidence']}; verify against rendered page.", page=page["page"], block_id=block["block_id"])
            write_json(result_path, result)
        except Exception as exc:
            add_uncertainty(result, f"Page {page['page']} OCR failed", f"{type(exc).__name__}: {exc}", page=page["page"], image=str(image_path))
            write_json(result_path, result)
    order_pages(pages)
    for page in pages:
        for warning in page.get("ordering_warnings", []):
            add_uncertainty(result, f"Page {page['page']} reading order", warning, page=page["page"])
    document = classify_document(pages)
    document["rendered_previews"], preview_failures = render_review_previews(pdf_path, document, output, stem, deadline)
    for page_number in preview_failures:
        add_uncertainty(result, f"Page {page_number} preview", "Rendering failed; inspect the PDF with the declared pdf-render tool.", page=page_number)
    document["diagnostics"] = document_diagnostics(document)
    document.update({"source_pdf": str(pdf_path), "page_count": len(pages),
                     "source_page_count": source_page_count, "selected_pages": [p["page"] for p in pages],
                     "has_text_layer": any(any(b["kind"] == TEXT and b.get("source_tool") in {"pymupdf", "pdftotext-bbox"} for b in p["blocks"]) for p in pages),
                     "encrypted": encrypted, "scanned_pages": ocr_pages,
                     "created_at": utc_now()})
    unreadable = [b["block_id"] for p in pages for b in p["blocks"] if b["kind"] == TEXT and UNREADABLE_RE.search(b.get("text", ""))]
    if unreadable:
        add_uncertainty(result, "Unreadable or misencoded characters", f"Blocks containing replacement/control/cid markers: {', '.join(unreadable[:30])}")
    for page in pages:
        for warning in page.get("table_warnings", []):
            add_uncertainty(result, f"Table analysis on page {page['page']}", warning, page=page["page"])
    if not document["title"]:
        add_uncertainty(result, "Document title", "No reliable title candidate was detected.")
    if document["formulas"]:
        document["formula_representation"] = "Raw Unicode, span geometry and equation-number links; LaTeX is null unless independently verified. This is a representation choice, not an unresolved extraction error."
    write_document_artifacts(document, prefix)
    write_review_packet(document, prefix, result)
    return document, prefix


def add_parse_sources(result: dict[str, Any], document: dict[str, Any], prefix: Path) -> None:
    """Attach field-level locators so the agent need not rebuild routine evidence links."""
    blocks = {block["block_id"]: (page["page"], block) for page in document["pages"] for block in page["blocks"]}
    existing = {(item.get("claim"), item.get("artifact"), item.get("block_id")) for item in result.get("sources", [])}
    artifact = artifact_file(prefix, ".json").name
    def add(claim: str, page: int | None, block_id: str | None, bbox: Any,
            source_tool: str, quote: str) -> None:
        key = (claim, artifact, block_id)
        if key in existing or not page or not block_id:
            return
        result["sources"].append({"claim": claim, "page": page, "block_id": block_id, "bbox": bbox,
                                  "source_tool": source_tool, "quote": quote, "artifact": artifact})
        existing.add(key)
    for title_id in document.get("title_block_ids", []) or ([document["title_evidence"]] if document.get("title_evidence") else []):
        title_part = blocks.get(title_id)
        if title_part:
            add("title", title_part[0], title_id, title_part[1]["bbox"],
                title_part[1]["source_tool"], title_part[1]["text"])
    for category in ("authors", "affiliations", "emails", "references", "footnotes"):
        for item in document[category]:
            if category == "references" and item.get("parts"):
                for part in item["parts"]:
                    add(category, part.get("page"), part.get("block_id"), part.get("bbox"),
                        part.get("source_tool", item.get("source_tool", "unknown")), part.get("text", ""))
                continue
            block = blocks.get(item.get("block_id"))
            if block:
                add(category, item.get("page", block[0]), item["block_id"], block[1]["bbox"],
                    block[1]["source_tool"], item.get("text", ""))
    abstract_section = next((section for section in document["sections"] if section["title"] == "Abstract"), None)
    if abstract_section:
        for position, block_id in enumerate(abstract_section["block_ids"]):
            block = blocks.get(block_id)
            if not block:
                continue
            inline = ABSTRACT_RE.match(normalized(block[1]["text"]))
            if position == 0 and not (inline and inline.group(1)):
                continue
            add("abstract", block[0], block_id, block[1]["bbox"], block[1]["source_tool"], block[1]["text"])
    for section in document["sections"]:
        block = blocks.get(section["block_id"])
        if block:
            add("sections", section["page"], section["block_id"], block[1]["bbox"], block[1]["source_tool"],
                " ".join(value for value in (section.get("number"), section["title"]) if value))
    for table in document["tables"]:
        add("tables", table["page"], table["table_id"], table["bbox"], table["source_tool"], table["markdown"])
    for formula in document["formulas"]:
        add("formulas", formula["page"], formula["block_id"], formula["bbox"], formula["source_tool"], formula["text"])
    for figure in document["figures"]:
        add("figures", figure["page"], figure["block_id"], figure["bbox"], figure["source_tool"], figure.get("caption") or "Image region")
    for category, key in (("headers_footers", "headers_footers"), ("margin_notes", "margin_notes")):
        for item in document[key]:
            block = blocks.get(item.get("block_id"))
            if block:
                add(category, item["page"], item["block_id"], block[1]["bbox"], block[1]["source_tool"], item["text"])


def auto_populate_parse_contract(case: dict[str, Any], result: dict[str, Any],
                                 documents: list[dict[str, Any]], prefixes: list[Path]) -> list[str]:
    """Fill only unambiguous document-parsing fields, never answers or translations."""
    for parsed_document, prefix in zip(documents, prefixes):
        add_parse_sources(result, parsed_document, prefix)
    if len(documents) != 1 or len(prefixes) != 1:
        return []
    document = documents[0]
    ordered_blocks = []
    for page in document["pages"]:
        by_id = {block["block_id"]: block for block in page["blocks"]}
        ordered_blocks.extend(by_id[block_id] for block_id in page.get("ordered_block_ids", []))
    values: dict[str, Any] = {
        "title": document["title"], "documenttitle": document["title"], "papertitle": document["title"],
        "abstract": document["abstract"], "abstracttext": document["abstract"], "keywords": document["keywords"],
        "pagecount": document["page_count"], "sourcepagecount": document["source_page_count"],
        "authors": document["authors"], "authorlist": document["authors"],
        "affiliations": document["affiliations"], "affiliationlist": document["affiliations"],
        "emails": document["emails"], "emailaddresses": document["emails"],
        "sections": document["sections"], "sectiontree": document["section_tree"],
        "sectionhierarchy": document["section_tree"],
        "tables": document["tables"], "tablelist": document["tables"], "tabledata": document["tables"],
        "tablegroups": document["table_groups"], "continuedtables": document["table_groups"],
        "formulas": document["formulas"], "formulalist": document["formulas"],
        "equations": document["formulas"], "equationlist": document["formulas"],
        "references": document["references"], "referencelist": document["references"],
        "bibliography": document["references"], "figures": document["figures"],
        "figurelist": document["figures"], "headersfooters": document["headers_footers"],
        "runningmatter": document["headers_footers"], "footnotes": document["footnotes"],
        "marginnotes": document["margin_notes"], "continuations": document["continuations"],
        "blocks": ordered_blocks, "contentblocks": ordered_blocks, "orderedblocks": ordered_blocks,
        "readingorder": [{"page": page["page"], "ordered_block_ids": page.get("ordered_block_ids", [])}
                         for page in document["pages"]],
        "blockorder": [{"page": page["page"], "ordered_block_ids": page.get("ordered_block_ids", [])}
                       for page in document["pages"]],
        "markdown": artifact_file(prefixes[0], ".md").read_text(encoding="utf-8"),
    }
    filled = []
    notes = result.setdefault("field_notes", {})
    root_schema = contract_document(case)
    for name, spec in contract_specs(case).items():
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        effective = effective_field_schema(spec, root_schema)
        kind = effective.get("type")
        kinds = kind if isinstance(kind, list) else [kind]
        if key == "pages":
            value = document["pages"] if "array" in kinds else document["page_count"]
        elif key in values:
            value = values[key]
        else:
            notes.setdefault(name, "No deterministic parser mapping exists for this contract field; complete it from the current task and located evidence.")
            continue
        item_spec = effective_field_schema(effective.get("items"), root_schema)
        if "array" in kinds and isinstance(value, list) and item_spec.get("type") == "string":
            if key in {"authors", "authorlist", "affiliations", "affiliationlist", "emails", "emailaddresses", "references", "referencelist", "bibliography"}:
                value = [item.get("text", "") if isinstance(item, dict) else str(item) for item in value]
        if "string" in kinds and value is None and key in {"title", "documenttitle", "papertitle", "abstract", "keywords", "markdown"}:
            value = ""
        schema_errors = value_spec_errors(name, value, spec, contract_document(case))
        if schema_errors:
            notes[name] = "Automatic value did not match the field schema; agent completion is required: " + "; ".join(schema_errors[:3])
            continue
        result[name] = value
        filled.append(name)
        if value in (None, "", [], {}):
            notes[name] = "The deterministic parser detected no value in the selected pages; verify before treating this as a true absence."
    if filled:
        add_change(result, "contract_auto_fill", "Populated explicitly named parsing fields: " + ", ".join(filled))
    return filled


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--ocr-dir", type=Path)
    parser.add_argument("--pages", help="One-based page selection, for example 1-3,5; overrides an explicit case page range.")
    parser.add_argument("--budget-seconds", type=float, default=480.0,
                        help="Internal extraction budget; defaults to 480 s to reserve 420 s for agent review and contract completion.")
    args = parser.parse_args()
    started = time.monotonic()
    deadline = started + max(0.001, args.budget_seconds)
    output = Path(args.output); work = Path(args.work)
    output.mkdir(parents=True, exist_ok=True); work.mkdir(parents=True, exist_ok=True)
    case = load_json(args.case)
    result = initial_result(case)
    result_path = output / "result.json"
    write_json(result_path, result)
    manifest: dict[str, Any] = {"schema_version": "pdf-evidence-run/v1", "started_at": utc_now(),
                                "environment": environment_info(), "status": "running", "documents": []}
    write_json(output / "run_manifest.json", manifest)
    try:
        pdfs = discover_pdfs(case, Path(args.input_root))
        selected_pages = requested_pages(case, args.pages)
        result["input"] = {"pdf_paths": [str(path) for path in pdfs], "case_path": str(args.case),
                           "task_path": str(args.task), "requested_pages": selected_pages,
                           "pages": 0, "processed_pages": 0,
                           "has_text_layer": False, "encrypted": False, "scanned": False}
        result["partial_artifacts"] = []
        add_change(result, "environment_probe", "Recorded actual Python, PDF and OCR tool availability in run_manifest.json.")
        if not pdfs:
            result["status"] = "cannot_determine"
            result["status_reason"] = "No PDF was found in case references or under the input root."
            add_uncertainty(result, "Input material", "No readable PDF input was located.")
        documents = []
        prefixes = []
        stems = unique_pdf_stems(pdfs)
        deadline_hit = False
        for pdf in pdfs:
            document_started = time.monotonic()
            try:
                document, prefix = process_pdf(pdf, output, work, args.ocr_dir, result,
                                               result_path, deadline, stems[pdf], allow_flat_ocr=len(pdfs) == 1,
                                               selected_pages=selected_pages)
                documents.append(document)
                prefixes.append(prefix)
                manifest["documents"].append({"pdf": str(pdf), "artifact": artifact_file(prefix, ".json").name,
                                              "pages": document["page_count"], "status": "extracted",
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_change(result, "pdf_extraction", f"Extracted {document['page_count']} pages from {pdf.name} into {artifact_file(prefix, '.json').name}.")
                for page in document["pages"]:
                    body = [b for b in page["blocks"] if b["kind"] in {TEXT, "table"}]
                    located = body[0] if body else None
                    result["sources"].append({"artifact": artifact_file(prefix, ".json").name, "source_path": str(pdf),
                        "page": page["page"], "block_id": located["block_id"] if located else None,
                        "bbox": located["bbox"] if located and located.get("bbox") else [0, 0, page["width"], page["height"]],
                        "source_tool": located["source_tool"] if located else page["source_tool"]})
            except (DeadlineExceeded, subprocess.TimeoutExpired) as exc:
                deadline_hit = True
                manifest["documents"].append({"pdf": str(pdf), "status": "partial", "reason": str(exc),
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_uncertainty(result, f"Time budget while processing {pdf.name}", str(exc))
                add_change(result, "deadline_checkpoint", f"Preserved the latest page checkpoint for {pdf.name}; no complete document was claimed.")
                write_json(result_path, result)
                break
            except PermissionError as exc:
                result["input"]["encrypted"] = True
                manifest["documents"].append({"pdf": str(pdf), "status": "refused", "reason": str(exc),
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_uncertainty(result, pdf.name, str(exc))
                add_change(result, "encrypted_pdf", f"Refused password-protected input {pdf.name}; no password was available.")
            except Exception as exc:
                manifest["documents"].append({"pdf": str(pdf), "status": "failed", "reason": f"{type(exc).__name__}: {exc}",
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_uncertainty(result, pdf.name, f"Extraction failed: {type(exc).__name__}: {exc}")
                add_change(result, "extraction_failure", f"{pdf.name}: {type(exc).__name__}: {exc}")
        if documents:
            result["document"] = documents[0] if len(documents) == 1 else {"documents": documents}
            result["input"].update({"pages": sum(d["page_count"] for d in documents),
                "has_text_layer": any(d["has_text_layer"] for d in documents),
                "scanned": any(d["scanned_pages"] for d in documents)})
            auto_filled = auto_populate_parse_contract(case, result, documents, prefixes)
            for document, prefix in zip(documents, prefixes):
                write_review_packet(document, prefix, result)
            result["status"] = "partial"
            result["status_reason"] = ("Time budget exhausted after at least one complete document; review partial checkpoints and task-specific fields."
                                       if deadline_hit else
                                       "Deterministic extraction is complete; auto-filled parsing fields: " + ", ".join(auto_filled) +
                                       ". Agent review and any non-parsing contract fields remain.")
        elif deadline_hit:
            result["status"] = "partial"
            result["status_reason"] = ("Time budget exhausted before a complete document was produced; use the preserved page checkpoints."
                                       if result["input"].get("processed_pages", 0) else
                                       "Time budget exhausted before any page could be extracted; no document is claimed.")
        elif pdfs:
            result["status"] = "refused" if result["input"]["encrypted"] else "cannot_determine"
            result["status_reason"] = "No document could be extracted; inspect uncertainty and run_manifest.json."
        result["metrics"] = {"pages": sum(d["page_count"] for d in documents),
            "processed_pages": result["input"].get("processed_pages", 0),
            "characters": sum(len(b.get("text", "")) for d in documents for p in d["pages"] for b in p["blocks"]),
            "blocks": sum(len(p["blocks"]) for d in documents for p in d["pages"]),
            "tables": sum(len(d["tables"]) for d in documents), "formulas": sum(len(d["formulas"]) for d in documents),
            "ocr_pages": sum(len(d["scanned_pages"]) for d in documents),
            "reordered_text_blocks": sum(d["diagnostics"]["reordered_text_blocks"] for d in documents),
            "evidence_locator_coverage": round(sum(d["diagnostics"]["evidence_locator_coverage"] for d in documents) / len(documents), 4) if documents else 0.0,
            "elapsed_s": round(time.monotonic() - started, 3)}
        if documents:
            add_change(result, "extraction_complete", "Wrote structured JSON, readable Markdown, evidence JSONL, and an updated partial result.")
        else:
            add_change(result, "extraction_incomplete", "No complete structured document was generated; retained only actual partial artifacts and diagnostics.")
        manifest["status"] = ("deadline_partial" if deadline_hit else
                              "completed_with_partial_result" if documents else "no_document_extracted")
        write_json(result_path, result)
        manifest["finished_at"] = utc_now(); manifest["elapsed_s"] = round(time.monotonic() - started, 3)
        write_json(output / "run_manifest.json", manifest)
        print(json.dumps({"status": result["status"], "documents": len(documents), "output": str(output),
                          "metrics": result["metrics"]}, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        result["status"] = "partial"
        result["status_reason"] = f"Extraction interrupted: {type(exc).__name__}: {exc}"
        add_uncertainty(result, "Extraction interrupted", f"{type(exc).__name__}: {exc}")
        add_change(result, "fatal_interruption", f"Preserved partial outputs after {type(exc).__name__}.")
        write_json(result_path, result)
        manifest["status"] = "failed"; manifest["error"] = f"{type(exc).__name__}: {exc}"
        write_json(output / "run_manifest.json", manifest)
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
