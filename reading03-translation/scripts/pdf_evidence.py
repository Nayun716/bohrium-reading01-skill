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

from case_io import add_change, add_uncertainty, initial_result, load_json, utc_now, write_json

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


def portable_tool_path(command: str | None) -> str | None:
    """Retain a useful tool identifier without exposing machine-specific directories."""
    if not command:
        return None
    name = Path(command).name
    stem = Path(name).stem
    return f"<{stem}>/{name}"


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
        "pdftotext": {"path": portable_tool_path(shutil.which("pdftotext")), "version": command_version(shutil.which("pdftotext"), ["-v"])},
        "pdftoppm": {"path": portable_tool_path(shutil.which("pdftoppm")), "version": command_version(shutil.which("pdftoppm"), ["-v"])},
        "tesseract": {"path": portable_tool_path(shutil.which("tesseract")), "version": command_version(shutil.which("tesseract"))},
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


def safe_pdf_stem(pdf_path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", pdf_path.stem) or "document"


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


def extract_tables(page: Any, page_number: int, deadline: float | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    strategies = [({"strategy": "lines"}, "pymupdf-lines")]
    # Text-only alignment can mistake ordinary multi-column prose for a table.
    # Attempt it only where the page itself contains an explicit table caption.
    page_text = page.get_text("text", sort=False)
    caption_count = len(re.findall(r"(?:^|\n)\s*(?:table|表)\s*[A-Za-z]?\d+", page_text, re.I))
    if caption_count:
        strategies.append(({"strategy": "text", "min_words_vertical": 3, "min_words_horizontal": 2}, "pymupdf-text-candidate"))
    found: list[tuple[Any, str]] = []
    for kwargs, source in strategies:
        check_deadline(deadline)
        # One ruled table plus one caption does not justify a noisy second pass;
        # multiple captions may indicate a separate borderless table.
        if source.endswith("candidate") and found and caption_count < 2:
            continue
        try:
            candidates = list(page.find_tables(**kwargs).tables)
            for table in candidates:
                bbox = table.bbox
                duplicate = False
                for previous, _ in found:
                    old = previous.bbox
                    intersection = max(0, min(bbox[2], old[2]) - max(bbox[0], old[0])) * max(0, min(bbox[3], old[3]) - max(bbox[1], old[1]))
                    old_area = max(1, (old[2] - old[0]) * (old[3] - old[1]))
                    new_area = max(1, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                    if intersection / min(old_area, new_area) > 0.8:
                        duplicate = True
                        break
                if not duplicate:
                    found.append((table, source))
            if source.endswith("candidate") and candidates:
                warnings.append("Borderless table candidate inferred from text alignment; verify grid and headers visually.")
        except Exception as exc:
            warnings.append(f"Table strategy {source} failed: {type(exc).__name__}: {exc}")
    tables = []
    for index, (table, source) in enumerate(found, 1):
        check_deadline(deadline)
        try:
            raw = table.extract()
            matrix = [[cell or "" for cell in row] for row in raw]
            cells, spans = infer_spans(table.rows, matrix)
            tables.append({
                "table_id": f"p{page_number}_t{index:02d}", "page": page_number,
                "bbox": clean_bbox(table.bbox), "n_rows": int(table.row_count),
                "n_cols": int(table.col_count), "header_rows": None,
                "markdown": markdown_table(matrix), "html": html_table(matrix),
                "matrix": matrix, "cells": cells, "spans": spans,
                "source_tool": source, "evidence": {"page": page_number, "bbox": clean_bbox(table.bbox)},
                "note": "Markdown uses the first row for presentation only; semantic header rows and spans require verification."
            })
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
            for span in line_spans:
                value = span.get("text", "")
                flags = int(span.get("flags", 0))
                spans_out.append({"text": value, "font": span.get("font"),
                                  "size": round(float(span.get("size", 0)), 3), "flags": flags,
                                  "script": "superscript" if flags & 1 else "baseline",
                                  "bbox": clean_bbox(span.get("bbox"))})
                weight = max(len(value), 1)
                sizes.extend([float(span.get("size", 0))] * min(weight, 100))
                total_chars += len(value)
                if flags & 16 or "bold" in str(span.get("font", "")).lower():
                    bold_chars += len(value)
                if span.get("font"):
                    fonts.add(str(span["font"]))
            line_records.append({"text": line_text, "bbox": clean_bbox(line.get("bbox")),
                                 "spans": spans_out[line_span_start:]})
        value = "\n".join(lines)
        if not value.strip():
            continue
        text_index += 1
        text_block = {
            "kind": TEXT, "page": page_number, "block_id": f"p{page_number}_b{text_index:03d}",
            "original_block_index": original_index, "bbox": bbox, "text": value,
            "lines": lines, "line_records": line_records,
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
            if region:
                key = running_key(block["text"])
                occurrences[key].add(page["page"])
                candidates.append((block, region, key))
    threshold = max(2, math.ceil(len(pages) * 0.5))
    for block, region, key in candidates:
        page_number_only = bool(re.fullmatch(r"(?:page\s*)?[-–—]?\s*\d+\s*[-–—]?", normalized(block["text"]), re.I))
        if len(occurrences[key]) >= threshold or page_number_only:
            block["kind"] = region
            block["detection"] = "repeated margin text" if len(occurrences[key]) >= threshold else "page number in margin"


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
            small = median_size and block.get("font_size") and block["font_size"] < median_size * 0.88
            marker = bool(re.match(r"^(?:\d+|[*†‡§]|\[\d+\])", text))
            above_separator = any(0 <= block["bbox"][1] - y <= 120 for y in page.get("footnote_separators", []))
            explicit = bool(re.match(r"^(?:[*†‡§]|received\b|corresponding author\b)", text, re.I))
            if small and block["bbox"][1] > page["height"] * 0.55 and (above_separator and marker or explicit):
                block["kind"] = "footnote"
                block["detection"] = "small bottom text with separator or explicit footnote marker"
        attach_formula_numbers(page)
        body = [b for b in page["blocks"] if b["kind"] in {TEXT, "table", "image"}]
        located = [b for b in body if b.get("bbox")]
        unlocated = [b for b in body if not b.get("bbox")]
        ordered = order_xy(located)
        ordered += sorted(unlocated, key=lambda b: b.get("original_block_index", 0))
        page["ordering_warnings"] = []
        for block in unlocated:
            block["order_warning"] = "Missing bbox; appended in source order rather than placed at a fabricated coordinate."
            page["ordering_warnings"].append(f"{block['block_id']} has no bbox and was appended in source order.")
        attached = defaultdict(list)
        for block in page["blocks"]:
            if block["kind"] == "formula_number" and block.get("attached_to"):
                attached[block["attached_to"]].append(block)
        expanded = []
        for block in ordered:
            expanded.append(block)
            expanded.extend(attached.get(block["block_id"], []))
        ordered = expanded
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
    equation_like = math_chars >= 1 or math_font or bool(re.search(r"[=≈≤≥<>±×÷∑∫√]", text))
    if not number:
        if not equation_like or len(text) > 300:
            return None
    if number and not number_only and not equation_like:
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


def consolidate_formula_numbers(formulas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach a spatially adjacent number-only block without changing raw text."""
    result = list(formulas)
    for candidate in list(result):
        if not FORMULA_NO_RE.fullmatch(normalized(candidate["text"])) or not candidate.get("bbox"):
            continue
        best = None
        for target in result:
            if target is candidate or target.get("number") or not target.get("bbox") or target["page"] != candidate["page"]:
                continue
            a = candidate["bbox"]; b = target["bbox"]
            if a[0] < b[2] - 2:
                continue
            # The candidate is a number-only block that was not attached during
            # page ordering; retain the same conservative right-side rule.
            overlap = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            if overlap < min(a[3] - a[1], b[3] - b[1]) * 0.45:
                continue
            distance = max(0, a[0] - b[2], b[0] - a[2])
            if distance > 180:
                continue
            if best is None or distance < best[0]:
                best = (distance, target)
        if best:
            best[1]["number"] = candidate["number"]
            best[1]["number_block_id"] = candidate["block_id"]
            best[1]["note"] += " Equation number linked from adjacent number-only block; verify visually."
            result.remove(candidate)
    return result


def classify_document(pages: list[dict[str, Any]]) -> dict[str, Any]:
    all_sizes = [b["font_size"] for p in pages for b in p["blocks"] if b["kind"] == TEXT and b.get("font_size")]
    median_size = statistics.median(all_sizes) if all_sizes else 0
    title_candidates = []
    for block in pages[0]["blocks"] if pages else []:
        if block["kind"] == TEXT and block.get("bbox") and block["bbox"][1] < pages[0]["height"] * 0.42:
            if 3 <= len(normalized(block["text"])) <= 400:
                title_candidates.append(block)
    title_block = max(title_candidates, key=lambda b: (b.get("font_size") or 0, -(b["bbox"][1])), default=None)
    document: dict[str, Any] = {"title": title_block["text"] if title_block else None,
                                "title_evidence": title_block["block_id"] if title_block else None,
                                "authors": [], "affiliations": [], "abstract": "", "keywords": "",
                                "sections": [], "figures": [], "tables": [], "formulas": [],
                                "references": [], "headers_footers": [], "footnotes": [],
                                "continuations": [], "pages": pages}
    section = None
    in_abstract = False
    in_references = False
    in_keywords = False
    for page in pages:
        for block in page["blocks"]:
            if block["kind"] in {"header", "footer"}:
                document["headers_footers"].append({"page": page["page"], "region": block["kind"],
                    "block_id": block["block_id"], "text": block["text"], "bbox": block["bbox"],
                    "detection": block.get("detection")})
    abstract_parts = []
    keyword_parts = []
    previous_body = None
    for page in pages:
        by_id = {b["block_id"]: b for b in page["blocks"]}
        for block_id in page.get("ordered_block_ids", []):
            block = by_id[block_id]
            kind = block["kind"]
            if kind in {"header", "footer"}:
                document["headers_footers"].append({"page": page["page"], "region": kind,
                    "block_id": block_id, "text": block["text"], "bbox": block["bbox"],
                    "detection": block.get("detection")})
                continue
            if kind == "footnote":
                document["footnotes"].append({"page": page["page"], "block_id": block_id,
                    "text": block["text"], "bbox": block["bbox"], "detection": block.get("detection")})
                continue
            if kind == "table":
                table = next(t for t in page["tables"] if t["table_id"] == block_id)
                document["tables"].append(table)
                previous_body = None
                continue
            if kind == "image":
                caption = nearest_caption(page["blocks"], block)
                document["figures"].append({"figure_id": f"figure_{block_id}", "page": page["page"],
                    "block_id": block_id, "bbox": block["bbox"], "caption": caption["text"] if caption else None,
                    "caption_block_id": caption["block_id"] if caption else None,
                    "caption_verification": "required" if caption else None,
                    "source_tool": block["source_tool"]})
                previous_body = None
                continue
            if kind != TEXT:
                continue
            text = normalized(block["text"])
            if not text:
                continue
            abstract_match = ABSTRACT_RE.match(text)
            if abstract_match:
                in_abstract = True
                in_references = False
                in_keywords = False
                if abstract_match.group(1):
                    abstract_parts.append(abstract_match.group(1))
                section = {"section_id": f"s{len(document['sections']) + 1}", "level": 1,
                           "number": None, "title": "Abstract", "page": page["page"],
                           "block_id": block_id, "block_ids": [block_id]}
                document["sections"].append(section)
                previous_body = block
                continue
            if REFERENCES_RE.match(text):
                in_references = True
                in_abstract = False
                in_keywords = False
                section = {"section_id": f"s{len(document['sections']) + 1}", "level": 1,
                           "number": None, "title": text, "page": page["page"],
                           "block_id": block_id, "block_ids": [block_id]}
                document["sections"].append(section)
                previous_body = None
                continue
            heading = HEADING_RE.match(text)
            common_level = COMMON_HEADINGS.get(text.casefold().rstrip(":："))
            is_common = common_level is not None and len(block.get("lines", [])) <= 2
            is_numbered = bool(heading and len(text) < 140 and len(block.get("lines", [])) <= 2 and
                               (block.get("bold_ratio", 0) >= 0.45 or
                                (median_size and (block.get("font_size") or 0) >= median_size * 1.05) or
                                (len(block.get("lines", [])) == 1 and len(text) < 90 and not text.endswith("."))))
            if is_common or is_numbered:
                in_abstract = False
                in_references = False
                number = heading.group(1) if heading else None
                heading_text = heading.group(2) if heading else text.rstrip(":：")
                level = number.count(".") + 1 if number else common_level or 1
                section = {"section_id": f"s{len(document['sections']) + 1}", "level": level,
                           "number": number, "title": heading_text, "page": page["page"],
                           "block_id": block_id, "block_ids": [block_id]}
                document["sections"].append(section)
                in_keywords = section["title"].casefold() == "keywords"
                if in_keywords:
                    keyword_parts.append(text)
                previous_body = block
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
                    abstract_parts.append(text)
            elif re.match(r"^(?:key\s*words?|keywords?|关键词)\b", text, re.I):
                in_keywords = True
                keyword_parts.append(text)
            elif in_keywords and text not in keyword_parts:
                keyword_parts.append(text)
            if in_references:
                ref_match = re.match(r"^(?:\[(\d+)\]|(\d+)[.)])\s*(.*)$", text, re.S)
                document["references"].append({"index": int(ref_match.group(1) or ref_match.group(2)) if ref_match else None,
                    "text": block["text"], "page": page["page"], "block_id": block_id,
                    "bbox": block["bbox"], "source_tool": block["source_tool"]})
            if CAPTION_RE.match(text):
                block["element_type"] = "caption"
            formula = formula_record(block)
            if formula:
                document["formulas"].append(formula)
                block["element_type"] = "formula_candidate"
            if page["page"] == 1 and not in_abstract and not in_references and block is not title_block:
                if re.search(r"university|institute|department|laboratory|college|academy|大学|学院|研究所|实验室", text, re.I):
                    document["affiliations"].append({"text": block["text"], "page": 1, "block_id": block_id})
                elif title_block and block["bbox"] and title_block["bbox"] and block["bbox"][1] >= title_block["bbox"][3] - 2 and block["bbox"][1] < page["height"] * 0.45:
                    document["authors"].append({"text": block["text"], "page": 1, "block_id": block_id,
                                                "note": "Geometric candidate; verify author/affiliation roles."})
            if previous_body and previous_body["page"] != page["page"]:
                left = normalized(previous_body["text"]); right = text
                same_column = previous_body.get("column_path") == block.get("column_path")
                if same_column and left and right and not re.search(r"[.!?。！？:：;；]$", left) and not heading:
                    continuation = {"from": previous_body["block_id"], "to": block_id,
                                    "from_page": previous_body["page"], "to_page": page["page"],
                                    "relation": "candidate_only", "reason": "same column and no terminal punctuation; not auto-merged"}
                    document["continuations"].append(continuation)
            previous_body = block
        document["tables"].extend(t for t in page["tables"] if t["table_id"] not in {x["table_id"] for x in document["tables"]})
    document["abstract"] = "\n\n".join(abstract_parts)
    document["keywords"] = "\n".join(keyword_parts)
    document["formulas"] = consolidate_formula_numbers(document["formulas"])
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
        "table_cells": sum(len(t["cells"]) for t in document["tables"]),
        "formula_candidates": len(document["formulas"]),
        "evidence_locator_coverage": round(len(located) / max(1, len(blocks)), 4),
        "note": "These are measured pipeline diagnostics, not accuracy or benchmark scores."
    }


def write_document_artifacts(document: dict[str, Any], prefix: Path) -> None:
    write_json(prefix.with_suffix(".json"), document)
    evidence_path = prefix.with_name(prefix.name + "_evidence.jsonl")
    markdown_path = prefix.with_name(prefix.name + ".md")
    with evidence_path.open("w", encoding="utf-8", newline="\n") as evidence:
        for page in document["pages"]:
            for block in page["blocks"]:
                if block["kind"] == "table":
                    continue
                record = {key: block.get(key) for key in ("page", "block_id", "kind", "bbox", "text", "source_tool", "reading_order", "column_path")}
                record["artifact"] = prefix.with_suffix(".json").name
                evidence.write(json.dumps(record, ensure_ascii=False) + "\n")
            for table in page["tables"]:
                evidence.write(json.dumps({"page": page["page"], "block_id": table["table_id"], "kind": "table",
                                           "bbox": table["bbox"], "source_tool": table["source_tool"],
                                           "artifact": prefix.with_suffix(".json").name}, ensure_ascii=False) + "\n")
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


def extract_pdftotext(pdf_path: Path, deadline: float | None = None) -> list[dict[str, Any]]:
    command = shutil.which("pdftotext")
    if not command:
        raise RuntimeError("Neither PyMuPDF nor pdftotext is available.")
    proc = subprocess.run([command, "-bbox-layout", str(pdf_path), "-"], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=remaining_seconds(deadline, 240))
    if proc.returncode != 0:
        raise RuntimeError(normalized(proc.stderr) or "pdftotext -bbox-layout failed")
    root = ET.fromstring(proc.stdout)
    pages = []
    for page_number, element in enumerate((e for e in root.iter() if e.tag.split("}")[-1] == "page"), 1):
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
        pages.append({"page": page_number, "width": width, "height": height, "blocks": blocks,
                      "tables": [], "table_warnings": ["Table structure extraction requires PyMuPDF or agent review."],
                      "footnote_separators": [], "source_tool": "pdftotext-bbox"})
    return pages


def process_pdf(pdf_path: Path, output: Path, work: Path, ocr_dir: Path | None,
                result: dict[str, Any], result_path: Path, deadline: float | None,
                stem_override: str | None = None, allow_flat_ocr: bool = True) -> tuple[dict[str, Any], Path]:
    check_deadline(deadline)
    stem = stem_override or safe_pdf_stem(pdf_path)
    prefix = output / f"document_{stem}"
    encrypted = False
    base_processed = int(result["input"].get("processed_pages", 0))
    if fitz is not None:
        try:
            doc = fitz.open(pdf_path)
            encrypted = bool(doc.needs_pass)
            if encrypted:
                doc.close()
                raise PermissionError("PDF is encrypted and requires a password; no password was supplied.")
            pages = []
            try:
                for index in range(len(doc)):
                    check_deadline(deadline)
                    pages.append(extract_fitz_page(doc[index], index + 1, deadline))
                    result["input"]["processed_pages"] = base_processed + len(pages)
                    result["input"]["current_pdf"] = pdf_path.name
                    result["document"] = {"status": "extracting", "source_pdf": pdf_path.name,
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
            pages = extract_pdftotext(pdf_path, deadline)
    else:
        pages = extract_pdftotext(pdf_path, deadline)
    check_deadline(deadline)
    order_pages(pages)
    preliminary = classify_document(pages)
    preliminary.update({"source_pdf": pdf_path.name, "page_count": len(pages),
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
        char_count = sum(len(normalized(b.get("text", ""))) for b in page["blocks"] if b["kind"] == TEXT)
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
            result["document"] = {"status": "ocr_in_progress", "source_pdf": pdf_path.name,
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
    document["rendered_previews"] = []
    preview_pages = sorted({1} | {table["page"] for table in document["tables"]})
    for page_number in preview_pages:
        check_deadline(deadline)
        preview = output / "previews" / stem / f"page_{page_number:04d}.png"
        rendered, renderer = render_page(pdf_path, page_number, preview, dpi=130,
                                         timeout=remaining_seconds(deadline, 120))
        if rendered:
            document["rendered_previews"].append({"page": page_number, "path": preview.name, "renderer": renderer})
        else:
            add_uncertainty(result, f"Page {page_number} preview", "Rendering failed; inspect the PDF with the declared pdf-render tool.", page=page_number)
    document["diagnostics"] = document_diagnostics(document)
    document.update({"source_pdf": pdf_path.name, "page_count": len(pages),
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
        add_uncertainty(result, "Formula representation", "Formula candidates retain raw text and span geometry; LaTeX was intentionally not inferred.")
    write_document_artifacts(document, prefix)
    return document, prefix


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--ocr-dir", type=Path)
    parser.add_argument("--budget-seconds", type=float, default=840.0,
                        help="Internal extraction budget; defaults to 840 s to reserve 60 s of the 900 s runtime contract.")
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
        result["input"] = {"pdf_paths": [path.name for path in pdfs], "case_path": Path(args.case).name,
                           "task_path": Path(args.task).name, "pages": 0, "processed_pages": 0,
                           "has_text_layer": False, "encrypted": False, "scanned": False}
        result["partial_artifacts"] = []
        add_change(result, "environment_probe", "Recorded actual Python, PDF and OCR tool availability in run_manifest.json.")
        if not pdfs:
            result["status"] = "cannot_determine"
            result["status_reason"] = "No PDF was found in case references or under the input root."
            add_uncertainty(result, "Input material", "No readable PDF input was located.")
        documents = []
        stems = unique_pdf_stems(pdfs)
        deadline_hit = False
        for pdf in pdfs:
            document_started = time.monotonic()
            try:
                document, prefix = process_pdf(pdf, output, work, args.ocr_dir, result,
                                               result_path, deadline, stems[pdf], allow_flat_ocr=len(pdfs) == 1)
                documents.append(document)
                manifest["documents"].append({"pdf": pdf.name, "artifact": prefix.with_suffix(".json").name,
                                              "pages": document["page_count"], "status": "extracted",
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_change(result, "pdf_extraction", f"Extracted {document['page_count']} pages from {pdf.name} into {prefix.with_suffix('.json').name}.")
                for page in document["pages"]:
                    body = [b for b in page["blocks"] if b["kind"] in {TEXT, "table"}]
                    located = body[0] if body else None
                    result["sources"].append({"artifact": prefix.with_suffix(".json").name, "source_path": pdf.name,
                        "page": page["page"], "block_id": located["block_id"] if located else None,
                        "bbox": located["bbox"] if located and located.get("bbox") else [0, 0, page["width"], page["height"]],
                        "source_tool": located["source_tool"] if located else page["source_tool"]})
            except (DeadlineExceeded, subprocess.TimeoutExpired) as exc:
                deadline_hit = True
                manifest["documents"].append({"pdf": pdf.name, "status": "partial", "reason": str(exc),
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_uncertainty(result, f"Time budget while processing {pdf.name}", str(exc))
                add_change(result, "deadline_checkpoint", f"Preserved the latest page checkpoint for {pdf.name}; no complete document was claimed.")
                write_json(result_path, result)
                break
            except PermissionError as exc:
                result["input"]["encrypted"] = True
                manifest["documents"].append({"pdf": pdf.name, "status": "refused", "reason": str(exc),
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_uncertainty(result, pdf.name, str(exc))
                add_change(result, "encrypted_pdf", f"Refused password-protected input {pdf.name}; no password was available.")
            except Exception as exc:
                manifest["documents"].append({"pdf": pdf.name, "status": "failed", "reason": f"{type(exc).__name__}: {exc}",
                                              "elapsed_s": round(time.monotonic() - document_started, 3)})
                add_uncertainty(result, pdf.name, f"Extraction failed: {type(exc).__name__}: {exc}")
                add_change(result, "extraction_failure", f"{pdf.name}: {type(exc).__name__}: {exc}")
        if documents:
            result["document"] = documents[0] if len(documents) == 1 else {"documents": documents}
            result["input"].update({"pages": sum(d["page_count"] for d in documents),
                "has_text_layer": any(d["has_text_layer"] for d in documents),
                "scanned": any(d["scanned_pages"] for d in documents)})
            result["status"] = "partial"
            result["status_reason"] = ("Time budget exhausted after at least one complete document; review partial checkpoints and task-specific fields."
                                       if deadline_hit else
                                       "Deterministic extraction is complete; task-specific output_contract fields and flagged evidence still require agent review.")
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
