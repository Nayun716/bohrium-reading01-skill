#!/usr/bin/env python3
"""Deterministic preparation, batching, merging, and verification for translation."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from case_io import (
    add_change,
    add_uncertainty,
    case_identifier,
    initial_result,
    load_json,
    utc_now,
    validate_result,
    write_json,
)

RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "rules.json"
RULES = load_json(RULES_PATH)
PLACEHOLDER_RE = re.compile(r"\{\{P\d{6}\}\}")
ANY_PLACEHOLDER_RE = re.compile(r"\{\{[^{}]+\}\}")
NUMBER_RE = re.compile(RULES["number_pattern"])
UNIT_RE = re.compile(RULES["number_pattern"] + r"\s*" + RULES["unit_pattern"] + r"(?![A-Za-z0-9])", re.I)
DATE_RE = re.compile(RULES["date_pattern"], re.I)
CITATION_RE = re.compile(RULES["citation_pattern"])
FIGURE_TABLE_RE = re.compile(RULES["figure_table_pattern"], re.I)
FORMULA_NUMBER_RE = re.compile(RULES["formula_number_pattern"])


def normalize_source(text: str) -> str:
    text = re.sub(r"(?<=[A-Za-z])[-\u00ad]\s*\n\s*(?=[a-z])", "", text)
    text = re.sub(r"\s*\n\s*", " ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def parse_pages(spec: str | None) -> set[int] | None:
    if not spec or str(spec).strip().lower() in {"all", "*"}:
        return None
    pages: set[int] = set()
    for part in re.split(r"[,，]", str(spec)):
        part = part.strip()
        match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
        if match:
            start, end = map(int, match.groups())
            if start > end:
                raise ValueError(f"Invalid page range: {part}")
            pages.update(range(start, end + 1))
        elif part.isdigit():
            pages.add(int(part))
        elif part:
            raise ValueError(f"Invalid page selector: {part}")
    return pages


def case_pages(case: dict[str, Any], override: str | None) -> set[int] | None:
    if override:
        return parse_pages(override)
    translation = case.get("translation", {})
    if isinstance(translation, dict):
        return parse_pages(translation.get("pages"))
    return parse_pages(case.get("pages"))


def include_references(case: dict[str, Any]) -> bool:
    translation = case.get("translation", {})
    return bool(translation.get("include_references", False)) if isinstance(translation, dict) else False


def load_documents(directory: Path) -> list[tuple[Path, dict[str, Any]]]:
    paths = [p for p in sorted(directory.glob("document_*.json")) if not p.name.endswith(".partial.json")]
    if not paths:
        raise FileNotFoundError(f"No final document_*.json found in {directory}; run pdf_evidence.py first.")
    return [(path, load_json(path)) for path in paths]


def section_lookup(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for section in document.get("sections", []):
        for block_id in section.get("block_ids", []):
            lookup[block_id] = section
    return lookup


def locator_ids(items: Iterable[Any]) -> set[str]:
    result: set[str] = set()
    for item in items:
        if isinstance(item, dict):
            value = item.get("block_id") or item.get("id")
            if value:
                result.add(str(value))
    return result


def split_long_text(text: str, limit: int = 3200) -> list[str]:
    if len(text) <= limit:
        return [text]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", text)
    parts: list[str] = []
    current = ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > limit:
            parts.append(current)
            current = sentence
        else:
            current = (current + " " + sentence).strip()
        while len(current) > limit:
            cut = current.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            parts.append(current[:cut].strip())
            current = current[cut:].strip()
    if current:
        parts.append(current)
    return parts


def stable_seg_id(page: int, block_id: str, part: int, parts: int) -> str:
    match = re.match(r"p\d+_(.+)", block_id)
    suffix = match.group(1) if match else re.sub(r"[^A-Za-z0-9_-]+", "_", block_id)
    base = f"p{page:03d}_{suffix}"
    return base if parts == 1 else f"{base}_x{part:02d}"


def make_segments(documents: list[tuple[Path, dict[str, Any]]], pages: set[int] | None,
                  keep_references: bool) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    extras: dict[str, Any] = {"tables": [], "formulas": [], "references": [], "continuations": [], "documents": []}
    for source_path, document in documents:
        sections = section_lookup(document)
        running = locator_ids(document.get("headers_footers", []))
        reference_blocks = locator_ids(document.get("references", []))
        extras["documents"].append({"artifact": source_path.name, "source_pdf": document.get("source_pdf"),
                                    "page_count": document.get("page_count")})
        for page in document.get("pages", []):
            page_number = int(page.get("page", 0))
            if pages is not None and page_number not in pages:
                continue
            blocks = {block.get("block_id"): block for block in page.get("blocks", [])}
            order = page.get("ordered_block_ids") or list(blocks)
            for block_id in order:
                block = blocks.get(block_id)
                if not block or block_id in running:
                    continue
                raw = str(block.get("text", "")).strip()
                if not raw:
                    continue
                section = sections.get(block_id, {})
                section_title = str(section.get("title", ""))
                element_type = str(block.get("element_type") or block.get("kind") or "text")
                is_reference = (block_id in reference_blocks or "reference" in element_type.lower()
                                or section_title.strip().lower() in {"references", "bibliography"})
                if is_reference and not keep_references:
                    continue
                normalized = normalize_source(raw)
                parts = split_long_text(normalized)
                for index, source_text in enumerate(parts, 1):
                    seg_id = stable_seg_id(page_number, str(block_id), index, len(parts))
                    segments.append({
                        "seg_id": seg_id,
                        "page": page_number,
                        "block_id": block_id,
                        "bbox": block.get("bbox"),
                        "section_id": section.get("section_id"),
                        "section_title": section_title or None,
                        "element_type": element_type,
                        "raw_source_text": raw if len(parts) == 1 else source_text,
                        "source_text": source_text,
                        "protected_text": "",
                        "translation": "",
                        "sentence_alignment": [],
                        "alignment_status": "pending",
                        "term_ids": [],
                        "placeholders": [],
                        "notes": "Awaiting glossary review and translation.",
                        "flags": [],
                        "split_from": block_id if len(parts) > 1 else None,
                        "source_tool": block.get("source_tool") or page.get("source_tool"),
                        "source_artifact": source_path.name,
                    })
        for key in ("tables", "formulas", "references"):
            for item in document.get(key, []):
                page_number = item.get("page")
                if pages is None or page_number in pages:
                    extras[key].append(deepcopy(item))
        for item in document.get("continuations", []):
            if pages is None or item.get("from_page") in pages or item.get("to_page") in pages:
                extras["continuations"].append(deepcopy(item))
    ids = [segment["seg_id"] for segment in segments]
    duplicates = [key for key, count in Counter(ids).items() if count > 1]
    if duplicates:
        raise ValueError(f"Duplicate source segment IDs: {duplicates[:5]}")
    return segments, extras


def term_pattern(source: str) -> re.Pattern[str]:
    escaped = re.escape(source.strip()).replace(r"\ ", r"\s+")
    return re.compile(r"(?<![A-Za-z0-9_])" + escaped + r"(?![A-Za-z0-9_])", re.I)


def locked_glossary(case: dict[str, Any]) -> list[dict[str, Any]]:
    supplied = case.get("locked_glossary") or case.get("glossary") or []
    glossary: list[dict[str, Any]] = []
    if not isinstance(supplied, list):
        return glossary
    for index, item in enumerate(supplied, 1):
        if not isinstance(item, dict) or not item.get("source") or not item.get("target"):
            continue
        glossary.append({"term_id": item.get("term_id") or f"t{index:03d}",
                         "source": str(item["source"]), "target": str(item["target"]),
                         "first_seen": item.get("first_seen"), "occurrences": 0,
                         "locked": True, "verified": bool(item.get("verified", True))})
    return glossary


def glossary_candidates(segments: list[dict[str, Any]], supplied: list[dict[str, Any]]) -> list[dict[str, Any]]:
    glossary = deepcopy(supplied)
    known = {item["source"].lower() for item in glossary}
    counts: Counter[str] = Counter()
    first: dict[str, dict[str, Any]] = {}
    stopwords = set(RULES["candidate_stopwords"])
    patterns = [
        re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+(?:\s+[A-Za-z][A-Za-z0-9-]+){0,3}\b"),
        re.compile(r"\b[A-Z][A-Za-z0-9-]*(?:\s+[A-Z][A-Za-z0-9-]*){0,3}\b"),
        re.compile(r"\b[a-z][a-z-]{3,}(?:\s+[a-z][a-z-]{3,}){1,2}\b"),
    ]
    for segment in segments:
        text = segment["source_text"]
        for pattern in patterns:
            for match in pattern.finditer(text):
                candidate = match.group(0).strip()
                words = candidate.lower().split()
                if candidate.lower() in known or len(candidate) > 90 or words[0] in stopwords:
                    continue
                if candidate.lower() in {"abstract", "introduction", "references"}:
                    continue
                key = candidate.lower()
                counts[key] += 1
                first.setdefault(key, {"page": segment["page"], "seg_id": segment["seg_id"]})
                first[key]["source"] = candidate
    ranked = sorted(counts, key=lambda key: (-counts[key], first[key]["page"], key))
    next_id = len(glossary) + 1
    for key in ranked:
        if counts[key] < 2 and not any(ch.isupper() for ch in first[key]["source"][1:]):
            continue
        if len(glossary) >= 80:
            break
        glossary.append({"term_id": f"t{next_id:03d}", "source": first[key]["source"], "target": "",
                         "first_seen": {"page": first[key]["page"], "seg_id": first[key]["seg_id"]},
                         "occurrences": counts[key], "locked": False, "verified": False})
        next_id += 1
    for item in glossary:
        pattern = term_pattern(item["source"])
        occurrences = 0
        if not item.get("first_seen"):
            for segment in segments:
                hits = list(pattern.finditer(segment["source_text"]))
                occurrences += len(hits)
                if hits and not item.get("first_seen"):
                    item["first_seen"] = {"page": segment["page"], "seg_id": segment["seg_id"]}
            item["occurrences"] = occurrences
    return glossary


def source_records(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"page": s["page"], "block_id": s["block_id"], "seg_id": s["seg_id"], "bbox": s.get("bbox"),
             "source_tool": s.get("source_tool"), "artifact": s.get("source_artifact"),
             "quote": s.get("raw_source_text", s["source_text"])} for s in segments]


def result_from_segments(case: dict[str, Any], segments: list[dict[str, Any]], glossary: list[dict[str, Any]],
                         extras: dict[str, Any], pages: set[int] | None, started: float) -> dict[str, Any]:
    result = initial_result(case)
    translation = case.get("translation", {}) if isinstance(case.get("translation"), dict) else {}
    result.update({
        "translation_scope": {"source_lang": translation.get("source_lang", "en"),
                              "target_lang": translation.get("target_lang", "zh"),
                              "pages": sorted(pages) if pages is not None else "all",
                              "include_captions": bool(translation.get("include_captions", True)),
                              "include_references": include_references(case)},
        "segments": segments,
        "glossary": glossary,
        "captions": [],
        "tables": extras["tables"],
        "formulas": extras["formulas"],
        "references": [{**item, "translated": False,
                        "reason": "按任务要求保留原文" if not include_references(case) else "待翻译"} for item in extras["references"]],
        "verification": {"segment_count_match": False, "prepared_segments": len(segments)},
        "manual_review_list": [],
        "sources": source_records(segments),
        "document": {"documents": extras["documents"], "continuation_candidates": extras["continuations"]},
        "metrics": {"segments": len(segments), "chars_source": sum(len(s["source_text"]) for s in segments),
                    "chars_target": 0, "model_requests": model_requests(Path("/nonexistent")),
                    "prepare_elapsed_s": round(time.monotonic() - started, 3)},
        "status": "partial",
        "status_reason": f"Prepared {len(segments)} located source segments; glossary review and translation are pending.",
    })
    for item in extras["continuations"]:
        add_uncertainty(result, f"Cross-page continuation {item.get('from')} -> {item.get('to')}",
                        "Candidate retained without automatic merging; verify paragraph continuity.",
                        page=item.get("to_page"), block_id=item.get("to"))
    add_change(result, "prepare_translation", f"Prepared {len(segments)} source segments and {len(glossary)} glossary entries.")
    return result


def model_requests(work: Path) -> int | None:
    path = work / "model_usage.json"
    if not path.is_file():
        return None
    try:
        value = load_json(path).get("model_requests")
        return int(value) if value is not None else None
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def collect_matches(text: str, glossary: list[dict[str, Any]]) -> list[tuple[int, int, str, str, str, int, str | None]]:
    matches: list[tuple[int, int, str, str, str, int, str | None]] = []
    for term in glossary:
        if not term.get("locked") or not term.get("source") or not term.get("target"):
            continue
        for match in term_pattern(term["source"]).finditer(text):
            matches.append((match.start(), match.end(), "term", match.group(0), term["target"], 0, term["term_id"]))
    patterns = [
        ("date", DATE_RE, 1, None),
        ("formula", re.compile(r"\$[^$\n]+\$|\\\([^)\n]+\\\)|\\\[[^\]\n]+\\\]"), 2, None),
        ("url_email", re.compile(RULES["url_email_pattern"]), 2, None),
        ("citation", CITATION_RE, 3, None),
        ("figure_table", FIGURE_TABLE_RE, 4, None),
        ("number_unit", UNIT_RE, 5, None),
        ("formula_number", FORMULA_NUMBER_RE, 6, None),
        ("number", NUMBER_RE, 7, None),
    ]
    for kind, pattern, priority, term_id in patterns:
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end(), kind, match.group(0), match.group(0), priority, term_id))
    return sorted(matches, key=lambda item: (item[0], item[1] * 0 + item[5], -(item[1] - item[0])))


def protect_text(text: str, glossary: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]], list[str]]:
    accepted: list[tuple[int, int, str, str, str, int, str | None]] = []
    cursor = -1
    for match in collect_matches(text, glossary):
        if match[0] >= cursor:
            accepted.append(match)
            cursor = match[1]
    pieces: list[str] = []
    mappings: list[dict[str, Any]] = []
    term_ids: list[str] = []
    cursor = 0
    for index, (start, end, kind, source_value, restore_value, _, term_id) in enumerate(accepted, 1):
        token = f"{{{{P{index:06d}}}}}"
        pieces.append(text[cursor:start])
        pieces.append(token)
        mappings.append({"id": token, "kind": kind, "source_value": source_value, "restore_value": restore_value,
                         "term_id": term_id})
        if term_id and term_id not in term_ids:
            term_ids.append(term_id)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces), mappings, term_ids


def restore_placeholders(text: str, mappings: list[dict[str, Any]], source: bool = False) -> str:
    restored = text
    for item in mappings:
        value = item["source_value"] if source else item["restore_value"]
        restored = restored.replace(item["id"], value)
    return restored


def placeholder_errors(text: str, mappings: list[dict[str, Any]]) -> list[str]:
    expected = Counter(item["id"] for item in mappings)
    observed = Counter(PLACEHOLDER_RE.findall(text))
    errors = [f"Placeholder mismatch: expected {dict(expected)}, observed {dict(observed)}"] if expected != observed else []
    unknown = set(ANY_PLACEHOLDER_RE.findall(text)) - set(expected)
    if unknown:
        errors.append(f"Unknown placeholders: {sorted(unknown)}")
    return errors


def plan_batches(segments: list[dict[str, Any]], glossary: list[dict[str, Any]], batch_size: int,
                 max_chars: int) -> list[dict[str, Any]]:
    batches: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0
    for index, segment in enumerate(segments):
        size = len(segment["protected_text"])
        if current and (len(current) >= batch_size or current_chars + size > max_chars):
            batches.append(current)
            current, current_chars = [], 0
        current.append(segment)
        current_chars += size
    if current:
        batches.append(current)
    result = []
    for batch_index, batch_segments in enumerate(batches, 1):
        first = segments.index(batch_segments[0])
        last = segments.index(batch_segments[-1])
        result.append({
            "batch_id": f"batch_{batch_index:03d}",
            "instructions": ("Translate every segment into the requested target language. Return JSON only with batch_id and "
                             "translations:[{seg_id,translation,sentence_alignment:[{src,tgt}],notes,flags}]. Preserve every "
                             "{{P......}} token exactly once in translation and in each corresponding src/tgt alignment. Use src "
                             "sentences from protected_text without reordering or omission. Do not translate references unless asked. "
                             "Mark unresolved wording [NEEDS_REVIEW]; never invent missing content."),
            "glossary": [item for item in glossary if item.get("locked") and item.get("target")],
            "context_before": segments[first - 1]["source_text"][-600:] if first > 0 else "",
            "context_after": segments[last + 1]["source_text"][:600] if last + 1 < len(segments) else "",
            "segments": [{"seg_id": item["seg_id"], "protected_text": item["protected_text"]} for item in batch_segments],
        })
    return result


def collect_translations(directory: Path) -> dict[str, dict[str, Any]]:
    if not directory.is_dir():
        raise FileNotFoundError(f"Translation directory not found: {directory}")
    translations: dict[str, dict[str, Any]] = {}
    batch_ids: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        payload = load_json(path)
        batch_id = payload.get("batch_id")
        if not batch_id or batch_id in batch_ids:
            raise ValueError(f"Missing or duplicate batch_id in {path.name}: {batch_id}")
        batch_ids.add(batch_id)
        items = payload.get("translations")
        if not isinstance(items, list):
            raise ValueError(f"translations must be an array in {path.name}")
        for item in items:
            seg_id = item.get("seg_id")
            if not seg_id or seg_id in translations:
                raise ValueError(f"Missing or duplicate seg_id {seg_id} in {path.name}")
            translations[seg_id] = {**item, "batch_id": batch_id, "translation_file": path.name}
    return translations


def counter_preserved(source: str, target: str, pattern: re.Pattern[str]) -> tuple[int, int, bool]:
    expected = Counter(pattern.findall(source))
    observed = Counter(pattern.findall(target))
    checked = sum(expected.values())
    preserved = sum(min(count, observed.get(value, 0)) for value, count in expected.items())
    return checked, preserved, expected == observed


def verify_segments(segments: list[dict[str, Any]], glossary: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    verification: dict[str, Any] = {
        "source_segments": len(segments),
        "translated_segments": sum(bool(s.get("translation")) and not s["translation"].startswith("[UNTRANSLATED:") for s in segments),
        "unique_segment_ids": len({s["seg_id"] for s in segments}),
        "segment_count_match": len(segments) == len({s["seg_id"] for s in segments}),
        "placeholder": {"checked": 0, "preserved": 0, "violations": []},
        "term_consistency": {"checked": 0, "consistent": 0, "violations": []},
        "numbers_units": {"checked": 0, "preserved": 0, "suspicious": []},
        "formula_ids": {"checked": 0, "preserved": 0, "violations": []},
        "dates": {"checked": 0, "preserved": 0, "violations": []},
        "figure_table_ids": {"checked": 0, "preserved": 0, "violations": []},
        "citation_marks": {"checked": 0, "preserved": 0, "violations": []},
        "negation_qualifiers": {"checked": 0, "rule_preserved": 0, "flagged_for_review": []},
        "sentence_alignment": {"checked": 0, "source_coverage_verified": 0, "flagged_for_review": []},
    }
    review: list[dict[str, Any]] = []
    locked = [item for item in glossary if item.get("locked") and item.get("target")]
    for segment in segments:
        seg_id = segment["seg_id"]
        source = segment.get("source_text", "")
        target = segment.get("translation", "")
        mappings = segment.get("placeholders", [])
        verification["placeholder"]["checked"] += len(mappings)
        errors = placeholder_errors(segment.get("protected_translation", ""), mappings) if segment.get("protected_translation") else []
        if segment.get("placeholder_errors"):
            errors.extend(segment["placeholder_errors"])
        if not errors:
            verification["placeholder"]["preserved"] += len(mappings)
        else:
            verification["placeholder"]["violations"].append({"seg_id": seg_id, "errors": errors})
        for term in locked:
            if term_pattern(term["source"]).search(source):
                verification["term_consistency"]["checked"] += 1
                if term["target"] in target:
                    verification["term_consistency"]["consistent"] += 1
                else:
                    verification["term_consistency"]["violations"].append({"seg_id": seg_id, "term_id": term["term_id"],
                                                                              "expected": term["target"]})
        for key, pattern in (("numbers_units", UNIT_RE), ("formula_ids", FORMULA_NUMBER_RE),
                             ("dates", DATE_RE), ("figure_table_ids", FIGURE_TABLE_RE), ("citation_marks", CITATION_RE)):
            checked, preserved, equal = counter_preserved(source, target, pattern)
            verification[key]["checked"] += checked
            verification[key]["preserved"] += preserved
            if not equal:
                item = {"seg_id": seg_id, "page": segment.get("page"), "reason": f"{key} differs from source"}
                verification[key]["suspicious" if key == "numbers_units" else "violations"].append(item)
                review.append(item)
        # A separate all-number check catches numbers not covered by a unit expression.
        checked, preserved, equal = counter_preserved(source, target, NUMBER_RE)
        verification["numbers_units"]["checked"] += checked
        verification["numbers_units"]["preserved"] += preserved
        if not equal:
            item = {"seg_id": seg_id, "page": segment.get("page"), "reason": "Standalone number multiset differs from source"}
            verification["numbers_units"]["suspicious"].append(item)
            review.append(item)
        for rule in RULES["negation_qualifiers"]:
            if re.search(rule["pattern"], source, re.I):
                verification["negation_qualifiers"]["checked"] += 1
                if any(clue in target for clue in rule["target_clues"]):
                    verification["negation_qualifiers"]["rule_preserved"] += 1
                else:
                    item = {"seg_id": seg_id, "page": segment.get("page"), "rule_id": rule["id"],
                            "reason": f"No rule-based target clue for {rule['id']}; semantic review required"}
                    verification["negation_qualifiers"]["flagged_for_review"].append(item)
                    review.append(item)
        verification["sentence_alignment"]["checked"] += 1
        if segment.get("alignment_status") == "source_coverage_verified":
            verification["sentence_alignment"]["source_coverage_verified"] += 1
        else:
            item = {"seg_id": seg_id, "page": segment.get("page"),
                    "reason": "Sentence alignment does not have verified source coverage; segment-level alignment retained"}
            verification["sentence_alignment"]["flagged_for_review"].append(seg_id)
            review.append(item)
        if any("NEEDS_REVIEW" in str(flag) for flag in segment.get("flags", [])):
            review.append({"seg_id": seg_id, "page": segment.get("page"), "reason": "Translator or verifier requested review"})
        if target.startswith("[UNTRANSLATED:"):
            review.append({"seg_id": seg_id, "page": segment.get("page"), "reason": target})
    verification["segment_count_match"] = (verification["source_segments"] == verification["unique_segment_ids"]
                                              and verification["translated_segments"] == verification["source_segments"])
    # Deduplicate review entries while preserving order.
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in review:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            unique.append(item)
            seen.add(key)
    return verification, unique


def measured_translation_metrics(segments: list[dict[str, Any]], verification: dict[str, Any],
                                 review: list[dict[str, Any]], elapsed_s: float) -> dict[str, Any]:
    """Return measured runtime counts without altering status or verification semantics."""
    untranslated_reasons: Counter[str] = Counter()
    for segment in segments:
        translation = str(segment.get("translation", ""))
        if translation.startswith("[UNTRANSLATED:"):
            reason = translation.removeprefix("[UNTRANSLATED:").removesuffix("]").strip()
            untranslated_reasons[reason or "unspecified"] += 1
    return {
        "segments_total": len(segments),
        "segments_translated": verification["translated_segments"],
        "segments_untranslated": len(segments) - verification["translated_segments"],
        "untranslated_reasons": dict(sorted(untranslated_reasons.items())),
        "term_occurrences_checked": verification["term_consistency"]["checked"],
        "term_consistency_violations": len(verification["term_consistency"]["violations"]),
        "numbers_checked": verification["numbers_units"]["checked"],
        "numbers_preserved": verification["numbers_units"]["preserved"],
        "citations_checked": verification["citation_marks"]["checked"],
        "citations_preserved": verification["citation_marks"]["preserved"],
        "review_items": len(review),
        "elapsed_s": round(elapsed_s, 3),
    }


def critical_failures(verification: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    if not verification.get("segment_count_match"):
        failures.append("Not all source segments have uniquely identified translations.")
    for key in ("placeholder", "term_consistency", "formula_ids", "dates", "figure_table_ids", "citation_marks"):
        if verification.get(key, {}).get("violations"):
            failures.append(f"{key} has violations.")
    if verification.get("numbers_units", {}).get("suspicious"):
        failures.append("numbers_units has suspicious segments.")
    return failures


def captions_from_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    captions = []
    for segment in segments:
        if "caption" in segment.get("element_type", "").lower() or re.match(r"^(?:Fig(?:ure)?|Table)\s*\d+", segment["source_text"], re.I):
            captions.append({"page": segment["page"], "block_id": segment["block_id"], "seg_id": segment["seg_id"],
                             "source_text": segment["source_text"], "translation": segment["translation"]})
    return captions


def write_bilingual(output: Path, result: dict[str, Any]) -> None:
    lines = ["# 双语对照", "", f"Case ID: `{result.get('case_id')}`", "",
             "每节按稳定段号对应原文；页码与块号指向抽取证据。", ""]
    for segment in result.get("segments", []):
        lines.extend([f"## {segment['seg_id']}", "",
                      f"定位：p.{segment.get('page')}；block `{segment.get('block_id')}`；section `{segment.get('section_id') or 'unassigned'}`", "",
                      "**原文**", "", segment.get("source_text", ""), "", "**译文**", "",
                      segment.get("translation", ""), "", f"译法与核验：{segment.get('notes', '')}", ""])
        if segment.get("sentence_alignment"):
            lines.extend(["| 原句 | 译句 |", "|---|---|"])
            for pair in segment["sentence_alignment"]:
                src = str(pair.get("src", "")).replace("|", "\\|").replace("\n", " ")
                tgt = str(pair.get("tgt", "")).replace("|", "\\|").replace("\n", " ")
                lines.append(f"| {src} | {tgt} |")
            lines.append("")
    (output / "bilingual.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def write_manual_review(output: Path, result: dict[str, Any]) -> None:
    lines = ["# 人工复核清单", ""]
    items = result.get("manual_review_list", [])
    lines.append(f"本轮共 {len(items)} 项规则触发的人工复核；数量是实际核验结果，不是省略记录。风险导向语义抽检见开发文档（若随包提供）。")
    lines.append("")
    if not items:
        lines.append("无规则触发的人工复核项；这不等于已证明译文语义完全正确。")
    for item in items:
        lines.append(f"- `{item.get('seg_id', 'unlocated')}`（p.{item.get('page', '?')}）：{item.get('reason', item)}")
    (output / "manual_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def command_prepare(args: argparse.Namespace) -> int:
    started = time.monotonic()
    case = load_json(args.case)
    output, work = Path(args.output), Path(args.work)
    translation_work = work / "translation"
    output.mkdir(parents=True, exist_ok=True)
    # Materialize a contract-valid partial before reading the larger extraction.
    write_json(output / "result.json", initial_result(case))
    documents = load_documents(Path(args.extracted_dir))
    manifest_path = Path(args.extracted_dir) / "run_manifest.json"
    run_started_at = load_json(manifest_path).get("started_at", utc_now()) if manifest_path.is_file() else utc_now()
    segments, extras = make_segments(documents, case_pages(case, args.pages), include_references(case))
    if not segments:
        raise ValueError("No in-scope translatable text blocks were found; inspect extraction and page scope.")
    glossary = glossary_candidates(segments, locked_glossary(case))
    result = result_from_segments(case, segments, glossary, extras, case_pages(case, args.pages), started)
    result["metrics"]["model_requests"] = model_requests(work)
    initial_for_planning = [{**segment, "protected_text": segment["source_text"]} for segment in segments]
    initial_batches = plan_batches(initial_for_planning, glossary, 21, 8000)
    projected_initial = elapsed_since(run_started_at) + len(initial_batches) * 133.6
    initial_budget = {"segments": len(segments), "estimated_batches": len(initial_batches),
                      "elapsed_before_translation_s": round(elapsed_since(run_started_at), 3),
                      "observed_development_rate_s_per_batch": 133.6,
                      "projected_total_s": round(projected_initial, 3),
                      "projection_formula": "elapsed_before_translation_s + seconds_per_batch * estimated_batches",
                      "budget_seconds": 840.0, "projection_is_heuristic": True,
                      "projected_over_budget": projected_initial > 840.0}
    result["metrics"]["initial_budget_projection"] = initial_budget
    write_json(translation_work / "budget_initial.json", initial_budget)
    write_json(translation_work / "segments.json", {"segments": segments, "extras": extras, "run_started_at": run_started_at})
    write_json(translation_work / "glossary_candidates.json", {"glossary": glossary})
    write_json(output / "result.json", result)
    write_bilingual(output, result)
    print(json.dumps({"status": "prepared", "segments": len(segments), "glossary_candidates": len(glossary),
                      "initial_budget_projection": initial_budget,
                      "next": "Inspect budget_initial.json; review glossary_candidates.json, save glossary_locked.json, then run plan."}, ensure_ascii=False))
    return 0


def elapsed_since(timestamp: str | None) -> float:
    if not timestamp:
        return 0.0
    try:
        started = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - started).total_seconds())
    except ValueError:
        return 0.0


def content_priority(segment: dict[str, Any]) -> int:
    text = (str(segment.get("element_type", "")) + " " + str(segment.get("section_title", ""))).lower()
    if "reference" in text or "bibliography" in text:
        return 4
    if "table" in text:
        return 3
    if "caption" in text or "figure" in text:
        return 2
    if "abstract" in text or "conclusion" in text or "title" in text:
        return 0
    return 1  # Body prose precedes captions, tables, and references.


def select_with_budget(all_segments: list[dict[str, Any]], glossary: list[dict[str, Any]], args: argparse.Namespace,
                       elapsed_s: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    selected = list(all_segments)
    excluded: list[dict[str, Any]] = []
    batches: list[dict[str, Any]] = []
    projected = elapsed_s
    while selected:
        batches = plan_batches(selected, glossary, args.batch_size, args.max_batch_chars)
        projected = elapsed_s + len(batches) * args.seconds_per_batch
        if projected <= args.budget_seconds and len(batches) <= args.max_batches:
            break
        highest = max(content_priority(segment) for segment in selected)
        # Remove low-priority classes first, from the end, retaining title/abstract/conclusion and an early body prefix.
        index = max(index for index, segment in enumerate(selected) if content_priority(segment) == highest)
        excluded.append(selected.pop(index))
    if not selected:
        batches = []
        projected = elapsed_s
    order = {segment["seg_id"]: index for index, segment in enumerate(all_segments)}
    excluded.sort(key=lambda segment: order[segment["seg_id"]])
    pages = sorted({segment["page"] for segment in selected})
    plan = {
        "schema_version": "translation-budget/v2",
        "run_started_at": getattr(args, "run_started_at", None),
        "elapsed_before_translation_s": round(elapsed_s, 3),
        "observed_development_rate_s_per_batch": args.seconds_per_batch,
        "observed_rate_source": "(449.504 s session - 48.676 s before translation) / 3 development batches = 133.609 s/batch",
        "projection_formula": "elapsed_before_translation_s + seconds_per_batch * planned_batches",
        "projection_is_heuristic": True,
        "budget_seconds": args.budget_seconds,
        "projected_total_s": round(projected, 3),
        "requested_segments": len(all_segments),
        "selected_segments": len(selected),
        "excluded_segments": len(excluded),
        "batches": len(batches),
        "max_batches": args.max_batches,
        "max_batch_chars": args.max_batch_chars,
        "covered_pages": pages,
        "excluded_page_ranges": sorted({segment["page"] for segment in excluded}),
        "excluded_seg_ids": [segment["seg_id"] for segment in excluded],
        "priority_order": "title/abstract/conclusion > body > captions > tables > references",
    }
    return selected, excluded, batches, plan


def command_plan(args: argparse.Namespace) -> int:
    work = Path(args.work)
    translation_work = work / "translation"
    prepared = load_json(translation_work / "segments.json")
    glossary_payload = load_json(Path(args.glossary))
    glossary = glossary_payload.get("glossary", glossary_payload) if isinstance(glossary_payload, dict) else glossary_payload
    if not isinstance(glossary, list):
        raise ValueError("Glossary must be a list or an object containing a glossary list.")
    all_segments = prepared["segments"]
    for segment in all_segments:
        protected, mappings, term_ids = protect_text(segment["source_text"], glossary)
        segment["protected_text"] = protected
        segment["placeholders"] = mappings
        segment["term_ids"] = term_ids
    args.run_started_at = prepared.get("run_started_at")
    selected, excluded, batches, budget = select_with_budget(
        all_segments, glossary, args, elapsed_since(args.run_started_at))
    for segment in excluded:
        segment["translation"] = "[UNTRANSLATED: 900 秒运行预算不足，按已记录优先级收缩范围]"
        segment["flags"] = ["UNTRANSLATED", "NEEDS_REVIEW"]
        segment["notes"] = "该源段未被静默删除；因预算投影被排除，需人工接管或增加运行时间。"
        segment["alignment_status"] = "untranslated_budget_scope"
    batch_dir = translation_work / "batches"
    write_json(translation_work / "protected_segments.json", {
        "segments": selected, "all_segments": all_segments, "excluded_segments": excluded,
        "extras": prepared.get("extras", {}), "glossary": glossary, "budget": budget,
        "run_started_at": prepared.get("run_started_at")})
    write_json(translation_work / "budget_plan.json", budget)
    for batch in batches:
        write_json(batch_dir / f"{batch['batch_id']}.json", batch)
    output = Path(args.output)
    result_path = output / "result.json"
    if result_path.is_file():
        result = load_json(result_path)
        result["segments"] = all_segments
        scope = result.setdefault("translation_scope", {})
        scope["requested_pages"] = scope.get("pages")
        scope["pages"] = budget["covered_pages"]
        scope["budget_constrained"] = bool(excluded)
        result["status"] = "partial"
        result["status_reason"] = (f"Budget plan: {len(selected)}/{len(all_segments)} segments, pages {budget['covered_pages']}; "
                                   f"projected {budget['projected_total_s']:.1f}s within {args.budget_seconds}s internal budget. "
                                   f"Excluded {len(excluded)} segments remain explicitly untranslated.")
        if excluded:
            add_uncertainty(result, "Budget-excluded source segments",
                            f"{len(excluded)} segments on pages {budget['excluded_page_ranges']} were not translated; see budget_plan.json.",
                            pages=budget["excluded_page_ranges"])
        add_change(result, "budget_plan", result["status_reason"])
        write_json(result_path, result)
        write_bilingual(output, result)
    print(json.dumps({"status": "planned", "requested_segments": len(all_segments), "selected_segments": len(selected),
                      "excluded_segments": len(excluded), "batches": len(batches),
                      "projected_total_s": budget["projected_total_s"], "budget_seconds": args.budget_seconds,
                      "batch_dir": str(batch_dir), "translations_dir": str(translation_work / "translations"),
                      "max_model_requests_for_translation": len(batches)}, ensure_ascii=False))
    return 0


def merge_segment(segment: dict[str, Any], item: dict[str, Any] | None) -> dict[str, Any]:
    merged = deepcopy(segment)
    if item is None:
        merged["translation"] = "[UNTRANSLATED: 未收到对应批次译文]"
        merged["flags"] = ["UNTRANSLATED", "NEEDS_REVIEW"]
        merged["notes"] = "对应批次缺失；保留原文定位，等待人工接管。"
        merged["alignment_status"] = "untranslated"
        return merged
    protected_translation = str(item.get("translation", "")).strip()
    merged["protected_translation"] = protected_translation
    errors = placeholder_errors(protected_translation, merged.get("placeholders", [])) if protected_translation else ["Empty translation"]
    if errors:
        merged["translation"] = "[UNTRANSLATED: 占位符核验失败]"
        merged["unverified_translation"] = protected_translation
        merged["placeholder_errors"] = errors
        merged["flags"] = ["UNTRANSLATED", "NEEDS_REVIEW"]
        merged["alignment_status"] = "failed_placeholder_verification"
        merged["notes"] = "模型原文保留在 unverified_translation；未将未通过核验的译文作为有效结果。"
        return merged
    merged["translation"] = restore_placeholders(protected_translation, merged.get("placeholders", []))
    flags = [str(flag) for flag in item.get("flags", [])]
    if any("NEEDS_REVIEW" in flag for flag in flags) and not merged["translation"].startswith("[NEEDS_REVIEW]"):
        merged["translation"] = "[NEEDS_REVIEW] " + merged["translation"]
    merged["flags"] = flags
    raw_alignments = [pair for pair in (item.get("sentence_alignment", []) if isinstance(item.get("sentence_alignment", []), list) else [])
                      if isinstance(pair, dict)]
    mappings = merged.get("placeholders", [])
    alignment_errors = placeholder_errors("".join(str(pair.get("src", "")) for pair in raw_alignments), mappings) if raw_alignments else []
    alignment_errors += placeholder_errors("".join(str(pair.get("tgt", "")) for pair in raw_alignments), mappings) if raw_alignments else []
    for pair in raw_alignments:
        src_tokens = Counter(PLACEHOLDER_RE.findall(str(pair.get("src", ""))))
        tgt_tokens = Counter(PLACEHOLDER_RE.findall(str(pair.get("tgt", ""))))
        if src_tokens != tgt_tokens:
            alignment_errors.append(f"Sentence pair placeholder mismatch: {pair.get('src', '')[:80]}")
    alignments = [{"src": restore_placeholders(str(pair.get("src", "")), mappings, source=True),
                   "tgt": restore_placeholders(str(pair.get("tgt", "")), mappings)} for pair in raw_alignments]
    merged["sentence_alignment"] = alignments
    if alignment_errors:
        merged["alignment_errors"] = alignment_errors
    source_coverage = compact("".join(pair["src"] for pair in alignments)) == compact(merged["source_text"])
    merged["alignment_status"] = "source_coverage_verified" if alignments and source_coverage and not alignment_errors else "segment_only_fallback"
    if not alignments:
        merged["sentence_alignment"] = [{"src": merged["source_text"], "tgt": merged["translation"],
                                           "alignment": "segment_fallback"}]
        if "NEEDS_REVIEW" not in flags:
            merged["flags"].append("NEEDS_REVIEW")
    elif not source_coverage:
        merged["flags"].append("NEEDS_REVIEW")
    term_note = f"锁定术语 {', '.join(merged.get('term_ids', []))} 由占位符回填" if merged.get("term_ids") else "无锁定术语命中"
    supplied_note = str(item.get("notes", "")).strip()
    merged["notes"] = f"译法依据：{term_note}；数字、公式、图表编号与引用按占位符原样回填。" + (f" 译者说明：{supplied_note}" if supplied_note else "")
    return merged


def command_merge(args: argparse.Namespace) -> int:
    started = time.monotonic()
    case = load_json(args.case)
    output, work = Path(args.output), Path(args.work)
    prepared = load_json(work / "translation" / "protected_segments.json")
    translations_dir = Path(args.translations_dir) if args.translations_dir else work / "translation" / "translations"
    translations = collect_translations(translations_dir)
    expected_batch_ids = {path.stem for path in (work / "translation" / "batches").glob("batch_*.json")}
    received_batch_ids = {item["batch_id"] for item in translations.values()}
    unexpected_batches = sorted(received_batch_ids - expected_batch_ids)
    if unexpected_batches:
        raise ValueError(f"Translations contain unexpected batch IDs: {unexpected_batches}")
    planned_segments = prepared["segments"]
    expected_ids = {segment["seg_id"] for segment in planned_segments}
    unexpected = sorted(set(translations) - expected_ids)
    if unexpected:
        raise ValueError(f"Translations contain out-of-scope segment IDs: {unexpected[:5]}")
    translated_segments = [merge_segment(segment, translations.get(segment["seg_id"])) for segment in planned_segments]
    excluded = deepcopy(prepared.get("excluded_segments", []))
    all_segments = prepared.get("all_segments", planned_segments)
    merged_by_id = {segment["seg_id"]: segment for segment in translated_segments + excluded}
    segments = [merged_by_id[segment["seg_id"]] for segment in all_segments]
    glossary = prepared.get("glossary", [])
    verification, review = verify_segments(segments, glossary)
    result = load_json(output / "result.json") if (output / "result.json").is_file() else initial_result(case)
    result.update({"case_id": case_identifier(case), "segments": segments, "glossary": glossary,
                   "captions": captions_from_segments(segments), "verification": verification,
                   "manual_review_list": review, "sources": source_records(segments)})
    result["metrics"] = {**result.get("metrics", {}), "segments": len(segments),
                         "chars_source": sum(len(s["source_text"]) for s in segments),
                         "chars_target": sum(len(s["translation"]) for s in segments),
                         "placeholders_checked": verification["placeholder"]["checked"],
                         "model_requests": model_requests(work),
                         "merge_elapsed_s": round(time.monotonic() - started, 3),
                         **measured_translation_metrics(segments, verification, review,
                                                        elapsed_since(prepared.get("run_started_at")))}
    failures = critical_failures(verification)
    budget = prepared.get("budget", {})
    budget_limited = bool(prepared.get("excluded_segments"))
    result["status"] = "partial" if failures or budget_limited else "success"
    result["status_reason"] = ("; ".join(failures) if failures else
                               f"All {len(segments)} segments passed mechanical ID/placeholder/term/number/citation checks; "
                               f"{len(review)} semantic or alignment review items remain explicitly listed.")
    if budget_limited:
        result["status_reason"] = (f"900-second budget constraint: translated {len(planned_segments)}/{len(all_segments)} segments; "
                                   f"covered pages {budget.get('covered_pages')}; excluded pages {budget.get('excluded_page_ranges')}. "
                                   + result["status_reason"])
    for segment in segments:
        if segment["translation"].startswith("[UNTRANSLATED:"):
            add_uncertainty(result, segment["seg_id"], segment["translation"], page=segment["page"], block_id=segment["block_id"])
    add_change(result, "merge_translation", f"Received {len(translations)}/{len(segments)} translated segments; verification status={result['status']}.")
    errors, warnings = validate_result(case, result)
    verification["contract_errors"] = errors
    verification["contract_warnings"] = warnings
    if errors:
        result["status"] = "partial"
        result["status_reason"] += " Contract validation failed: " + " | ".join(errors)
    write_json(output / "result.json", result)
    write_json(output / "glossary.json", {"glossary": glossary})
    write_json(output / "verification.json", verification)
    write_bilingual(output, result)
    write_manual_review(output, result)
    print(json.dumps({"status": result["status"], "segments": len(segments), "received": len(translations),
                      "review_items": len(review), "contract_errors": errors,
                      "critical_failures": failures}, ensure_ascii=False))
    return 0


def command_verify(args: argparse.Namespace) -> int:
    case, output, work = load_json(args.case), Path(args.output), Path(args.work)
    result = load_json(output / "result.json")
    verification, review = verify_segments(result.get("segments", []), result.get("glossary", []))
    result["verification"] = verification
    result["manual_review_list"] = review
    failures = critical_failures(verification)
    if failures:
        result["status"] = "partial"
        result["status_reason"] = "; ".join(failures)
    if result.get("translation_scope", {}).get("budget_constrained"):
        result["status"] = "partial"
        result["status_reason"] = "900-second budget constrained the translated scope; excluded segments remain untranslated. " + result.get("status_reason", "")
    add_change(result, "verify_translation", f"Re-ran deterministic verification; critical failures={len(failures)}.")
    errors, warnings = validate_result(case, result)
    verification["contract_errors"] = errors
    verification["contract_warnings"] = warnings
    write_json(output / "result.json", result)
    write_json(output / "verification.json", verification)
    write_bilingual(output, result)
    write_manual_review(output, result)
    print(json.dumps({"valid": not failures and not errors, "critical_failures": failures,
                      "contract_errors": errors, "review_items": len(review)}, ensure_ascii=False))
    return 0 if not failures and not errors else 1


def command_render(args: argparse.Namespace) -> int:
    output = Path(args.output)
    result = load_json(output / "result.json")
    write_bilingual(output, result)
    write_manual_review(output, result)
    print(json.dumps({"status": "rendered", "bilingual": str(output / "bilingual.md"),
                      "manual_review": str(output / "manual_review.md")}, ensure_ascii=False))
    return 0


def common_paths(parser: argparse.ArgumentParser, case: bool = True) -> None:
    if case:
        parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", required=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare", help="Build located source segments and glossary candidates.")
    common_paths(prepare)
    prepare.add_argument("--task")
    prepare.add_argument("--extracted-dir", required=True)
    prepare.add_argument("--pages")
    prepare.set_defaults(func=command_prepare)
    plan = subparsers.add_parser("plan", help="Protect terms/markers and create bounded model batches.")
    plan.add_argument("--work", required=True)
    plan.add_argument("--output", required=True)
    plan.add_argument("--glossary")
    plan.add_argument("--batch-size", type=int, default=21)
    plan.add_argument("--max-batch-chars", type=int, default=8000)
    plan.add_argument("--max-batches", type=int, default=55)
    plan.add_argument("--budget-seconds", type=float, default=840.0,
                      help="Internal wall-time projection limit; reserves 60 s of the 900 s contract.")
    plan.add_argument("--seconds-per-batch", type=float, default=133.6,
                      help="Development-observed batch rate: (449.504-48.676)/3 s; override with measured local rates.")
    plan.set_defaults(func=command_plan)
    merge = subparsers.add_parser("merge", help="Validate, restore, merge, and render translations.")
    common_paths(merge)
    merge.add_argument("--translations-dir")
    merge.set_defaults(func=command_merge)
    verify = subparsers.add_parser("verify", help="Re-run deterministic checks on result.json.")
    common_paths(verify)
    verify.set_defaults(func=command_verify)
    render = subparsers.add_parser("render", help="Regenerate editable Markdown presentations.")
    render.add_argument("--output", required=True)
    render.set_defaults(func=command_render)
    args = parser.parse_args()
    if args.command == "plan":
        if (args.batch_size < 1 or args.max_batch_chars < 100 or args.max_batches < 1
                or args.budget_seconds <= 0 or args.seconds_per_batch <= 0):
            parser.error("Batch/count/time parameters must be positive and max-batch-chars >= 100.")
        if not args.glossary:
            args.glossary = str(Path(args.work) / "translation" / "glossary_locked.json")
    try:
        return int(args.func(args))
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
