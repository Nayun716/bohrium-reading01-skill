#!/usr/bin/env python3
"""Deterministic section alignment, budgeted batches, merging, and note verification.

The script never writes scientific conclusions. Agents write batch responses and the
paper card; this program checks them against the original extracted evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable

from case_io import (
    add_change, add_uncertainty, initial_result, is_empty, load_json,
    utc_now, validate_result, write_json,
)

RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "rules.json"
RULES = load_json(RULES_PATH)
NUMBER_RE = re.compile(RULES["number_pattern"])
CHINESE_NUMBER_RE = re.compile(RULES["chinese_number_pattern"])
UNIT_RE = re.compile(RULES["number_pattern"] + r"\s*" + RULES["unit_pattern"] + r"(?![A-Za-z0-9])", re.I)
CITATION_RE = re.compile(RULES["citation_pattern"])
FIGURE_TABLE_RE = re.compile(RULES["figure_table_pattern"], re.I)
FORMULA_NUMBER_RE = re.compile(RULES["formula_number_pattern"])
LEVEL_RANK = {"L3": 1, "L2": 2, "L1": 3}
CARD_FIELDS = ("research_question", "data", "method", "findings", "limitations", "preconditions")
PRECONDITION_TYPES = {"scope", "sample", "condition", "assumption", "control"}
STOP_NEW_BATCHES_S = 600.0
MERGE_DEADLINE_S = 660.0
DEFAULT_MAX_BATCHES = 30
RESPONSE_TOKENS_PER_SOURCE_CHAR = 1.25
EXPERIMENT_TITLE_RE = re.compile(r"\b(?:experiments?|results?|evaluation|ablation(?:\s+studies)?)\b", re.I)
METHOD_TITLE_RE = re.compile(r"\b(?:methods?|methodology|model|architecture|pre-training|fine-tuning)\b|^bert$", re.I)


def compact(text: Any) -> str:
    return re.sub(r"\s+", "", str(text or "")).casefold()


def normalized_term(text: Any) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).casefold().strip()
    text = re.sub(r"[\s_\-–—]+", "", text)
    return re.sub(r"[^\w]+", "", text, flags=re.UNICODE)


def load_documents(directory: Path) -> list[tuple[Path, dict[str, Any]]]:
    paths = [p for p in sorted(directory.glob("document_*.json"))
             if not p.name.endswith(".partial.json")]
    if not paths:
        raise FileNotFoundError(f"No final document_*.json found in {directory}; run pdf_evidence.py first.")
    return [(path, load_json(path)) for path in paths]


def block_suffix(block_id: str) -> str:
    match = re.search(r"(?:^|_)(b\d+(?:_h\d+)?)$", str(block_id))
    return match.group(1) if match else re.sub(r"[^A-Za-z0-9_-]+", "_", str(block_id))


def make_anchor(artifact: str, section_id: str, page: int, block: dict[str, Any],
                quote: str | None = None) -> dict[str, Any]:
    anchor = {
        "anchor_id": f"p{page}_{section_id}_{block_suffix(str(block.get('block_id')))}",
        "level": "L1", "artifact": artifact, "page": page,
        "section_id": section_id, "block_id": block.get("block_id"),
        "bbox": block.get("bbox"), "quote": block.get("text", "") if quote is None else quote,
        "source_tool": block.get("source_tool"),
    }
    if block.get("kind") == "table":
        anchor["table_id"] = block.get("block_id")
    return anchor


def table_blocks(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item.get("table_id"): item for item in document.get("tables", [])}


def ordered_blocks(document: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    ordered = []
    tables = table_blocks(document)
    for page in document.get("pages", []):
        by_id = {block.get("block_id"): block for block in page.get("blocks", [])}
        for block_id in page.get("ordered_block_ids", []):
            block = by_id.get(block_id)
            if not block or block.get("kind") in {"header", "footer", "margin_note", "footnote"}:
                continue
            block = deepcopy(block)
            if block.get("kind") == "table":
                table = tables.get(block_id, {})
                block["text"] = table.get("markdown") or block.get("text") or ""
            ordered.append((int(page["page"]), block))
    return ordered


def build_sections(artifact: str, document: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    ordered = ordered_blocks(document)
    block_map = {block.get("block_id"): (page, block) for page, block in ordered}
    source_sections = document.get("sections", [])
    sections: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []
    warnings: list[str] = []
    assigned: dict[str, str] = {}
    duplicates: list[str] = []
    for section in source_sections:
        section_id = str(section.get("section_id") or f"s{len(sections) + 1}")
        entry = {key: deepcopy(section.get(key)) for key in ("section_id", "level", "number", "title", "page", "block_id")}
        entry.update({"section_id": section_id, "artifact": artifact, "detected": True, "blocks": []})
        for block_id in section.get("block_ids", []):
            if block_id not in block_map:
                continue
            if block_id in assigned and assigned[block_id] != section_id:
                duplicates.append(block_id)
                continue
            page, block = block_map[block_id]
            anchor = make_anchor(artifact, section_id, page, block)
            entry["blocks"].append({"page": page, "block_id": block_id, "kind": block.get("kind"),
                                    "text": block.get("text", ""), "anchor": anchor})
            anchors.append(anchor)
            assigned[block_id] = section_id
        sections.append(entry)
    if duplicates:
        warnings.append("Duplicate section assignments were resolved to the first source section: " + ", ".join(duplicates[:10]))
    # Blocks before the first recognized heading are metadata/front matter, not a
    # fabricated paper section. They remain available as evidence but are not
    # inserted into the paper's section sequence.
    if not sections and ordered:
        warnings.append("No source sections were detected; section notes cannot be claimed as source-aligned.")
    return sections, anchors, warnings


SENTENCE_ABBREVIATIONS = {"al", "cf", "dr", "e.g", "eq", "eqs", "et al", "etc", "fig", "figs", "i.e",
                          "mr", "mrs", "ms", "no", "nos", "prof", "sec", "secs", "st", "vs"}


def flatten_wrapped_text(text: str) -> tuple[str, list[int]]:
    """Join PDF hard line wraps while keeping a map back to original character offsets."""
    chars: list[str] = []
    mapping: list[int] = []
    position = 0
    for match in re.finditer(r"\s+", text):
        segment = text[position:match.start()]
        for offset, char in enumerate(segment):
            chars.append(char)
            mapping.append(position + offset)
        if chars and match.end() < len(text):
            chars.append(" ")
            mapping.append(match.start())
        position = match.end()
    for offset, char in enumerate(text[position:]):
        chars.append(char)
        mapping.append(position + offset)
    return "".join(chars), mapping


def sentence_spans(text: str) -> Iterable[str]:
    """Yield complete sentences as exact substrings of the source block.

    Hard-wrapped PDF lines belong to one sentence, decimal points and common
    abbreviations do not terminate it. Returned quotes keep the original line
    breaks so L1 verbatim-substring verification remains valid.
    """
    text = str(text or "")
    if not text.strip():
        return
    flattened, mapping = flatten_wrapped_text(text)
    start = 0
    for match in re.finditer(r"[.!?。！？]+", flattened):
        end = match.end()
        previous = flattened[match.start() - 1] if match.start() else ""
        following = flattened[end] if end < len(flattened) else ""
        if match.group(0) == "." and previous.isdigit() and following.isdigit():
            continue  # decimal or section number such as 0.5 or 3.2.1
        prefix = flattened[start:match.start()]
        word = re.search(r"([A-Za-z]+(?:\s+[A-Za-z]+)?)$", prefix)
        if match.group(0) == "." and word and word.group(1).casefold() in SENTENCE_ABBREVIATIONS:
            continue
        if following and not following.isspace() and following not in ")]}\"'”’":
            continue  # punctuation inside a token, URL or bracketed expression
        left, right = start, end
        while left < right and flattened[left].isspace():
            left += 1
        if left < right:
            original_start = mapping[left]
            original_end = mapping[right - 1] + 1
            sentence = text[original_start:original_end].strip()
            if sentence and sentence in text:
                yield sentence
        start = end
    left = start
    while left < len(flattened) and flattened[left].isspace():
        left += 1
    if left < len(flattened):
        sentence = text[mapping[left]:].strip()
        if sentence and sentence in text:
            yield sentence


def precondition_type(text: str) -> str:
    lowered = text.casefold()
    if re.search(r"\b(?:n\s*=|samples?|participants?|datasets?|training set|test set|cohort)\b|样本|数据集|队列", lowered):
        return "sample"
    if re.search(r"\b(?:control|baseline|placebo|sham)\b|对照|基线|安慰剂", lowered):
        return "control"
    if re.search(r"\b(?:assume|assuming|assumption|suppose)\b|假设|假定", lowered):
        return "assumption"
    if re.search(r"\b(?:if|when|unless|provided|given|under|with|without|at|using)\b|当|若|在.+下|采用|使用", lowered):
        return "condition"
    return "scope"


def extract_preconditions(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = []
    rules = RULES.get("negation_qualifiers", []) + RULES.get("scope_condition_qualifiers", [])
    for section in sections:
        for block in section["blocks"]:
            if block.get("kind") != "text":
                continue
            text = block.get("text", "")
            for sentence in sentence_spans(text):
                matched = [rule["id"] for rule in rules
                           if re.search(rule["pattern"], sentence, re.I)]
                scope_rule = re.search(
                    r"\b(?:only|solely|limited to|restricted to|in this (?:study|work|paper)|we (?:evaluate|test|use)|"
                    r"under|assuming|provided that|depending on|respectively|between|from \d|n\s*=)\b|"
                    r"仅|限于|本文|本研究|在.+条件下|假设|样本量", sentence, re.I)
                if not matched and not scope_rule:
                    continue
                anchor = deepcopy(block["anchor"])
                anchor["quote"] = sentence
                candidates.append({
                    "candidate_id": f"pc{len(candidates) + 1:04d}",
                    "text": sentence, "type": precondition_type(sentence),
                    "section_id": section["section_id"], "rule_ids": matched,
                    "applies_to": "", "review_status": "candidate_not_yet_verified",
                    "anchors": [anchor],
                })
    return candidates


def dehyphenate_wrapped_text(text: str) -> str:
    text = re.sub(r"(?<=[A-Za-z])-\s*\r?\n\s*(?=[a-z])", "", str(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def trim_acronym_full_name(raw: str, abbr: str) -> str | None:
    """Select the suffix whose initials exactly define the abbreviation.

    This removes capture-prefix noise such as "on the" or "The" and repairs
    line-wrap hyphenation without changing the exact source quote.
    """
    cleaned = dehyphenate_wrapped_text(raw)
    words = re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", cleaned)
    for start in range(len(words)):
        phrase = words[start:]
        initials = "".join(part[0] for word in phrase for part in re.findall(r"[A-Za-z0-9]+", word))
        if initials.upper() == abbr.upper():
            return " ".join(phrase)
    return None


def extract_knowledge_candidates(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = []
    seen = set()
    abbr_pattern = r"[A-Za-z][A-Za-z0-9-]{1,14}"
    patterns = [
        re.compile(r"(?P<full>(?:[A-Za-z][A-Za-z0-9-]*\s+){1,7}[A-Za-z][A-Za-z0-9-]*)\s*\((?P<abbr>" + abbr_pattern + r")\)"),
        re.compile(r"(?P<abbr>" + abbr_pattern + r")\s*\((?P<full>[A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){1,7})\)"),
    ]
    for section in sections:
        for block in section["blocks"]:
            text = block.get("text", "")
            if block.get("kind") != "text":
                continue
            for pattern in patterns:
                for match in pattern.finditer(text):
                    abbr = match.group("abbr").strip()
                    if sum(char.isupper() for char in abbr) < 2:
                        continue
                    full = trim_acronym_full_name(match.group("full"), abbr)
                    if not full:
                        continue
                    key = (normalized_term(full), normalized_term(abbr))
                    if key in seen:
                        continue
                    seen.add(key)
                    anchor = deepcopy(block["anchor"])
                    anchor["quote"] = match.group(0)
                    candidates.append({"candidate_id": f"kc{len(candidates) + 1:04d}",
                                       "term": full, "aliases": [abbr], "type": "concept",
                                       "definition": "", "review_status": "candidate_not_yet_verified",
                                       "anchors": [anchor]})
    return candidates


def classify_section(title: str, blocks: list[dict[str, Any]]) -> str:
    lowered = (title or "").casefold()
    if re.search(r"abstract|摘要|conclusion|concluding|discussion|结论|讨论", lowered):
        return "priority"
    if re.search(r"references|bibliography|参考文献", lowered):
        return "references"
    kinds = {block.get("kind") for block in blocks}
    if kinds and kinds <= {"table"}:
        return "tables"
    if all(block.get("kind") == "caption" or block.get("element_type") == "caption" for block in blocks):
        return "captions"
    return "body"


def split_section_chunks(section: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    units = []
    for block in section["blocks"]:
        text = str(block.get("text", ""))
        if not text.strip():
            continue
        units.append((block, text))
    chunks = []
    current = []
    current_len = 0
    def flush():
        nonlocal current, current_len
        if not current:
            return
        chunks.append({
            "chunk_id": f"{section['section_id']}_chunk_{len(chunks) + 1:03d}",
            "section_id": section["section_id"], "artifact": section["artifact"],
            "title": section.get("title") or "", "number": section.get("number"),
            "level": section.get("level") or 1, "detected": section.get("detected", True),
            "source_text": "\n\n".join(text for _, text in current),
            "block_ids": [item["block_id"] for item, _ in current],
            "anchors": [item["anchor"] for item, _ in current],
            "pages": sorted({item["page"] for item, _ in current}),
            "category": section.get("category") or classify_section(section.get("title") or "", section["blocks"]),
        })
        current = []
        current_len = 0
    for block, text in units:
        while len(text) > limit:
            if current:
                flush()
            cut = text.rfind(" ", 0, limit)
            if cut < limit // 2:
                cut = limit
            piece = text[:cut].strip()
            text = text[cut:].strip()
            partial = deepcopy(block)
            partial["text"] = piece
            current = [(partial, piece)]
            flush()
        if current and current_len + len(text) + 2 > limit:
            flush()
        if text:
            current.append((block, text))
            current_len += len(text) + 2
    flush()
    if not chunks:
        chunks.append({"chunk_id": f"{section['section_id']}_chunk_001", "section_id": section["section_id"],
                       "artifact": section["artifact"], "title": section.get("title") or "",
                       "number": section.get("number"), "level": section.get("level") or 1,
                       "detected": section.get("detected", True), "source_text": "", "block_ids": [],
                       "anchors": [], "pages": [section.get("page")] if section.get("page") else [],
                       "category": section.get("category") or classify_section(section.get("title") or "", section["blocks"])})
    return chunks


def assign_section_categories(sections: list[dict[str, Any]]) -> None:
    """Prioritize methods and main experimental findings before generic body text.

    Subsections inherit their top-level category. References disable inheritance,
    preventing appendix words such as "results" from displacing main experiments.
    """
    inherited: tuple[str, int] | None = None
    in_references = False
    for section in sections:
        title = section.get("title") or ""
        level = int(section.get("level") or 1)
        base = classify_section(title, section.get("blocks", []))
        if base == "references":
            in_references = True
            inherited = None
        elif level == 1:
            inherited = None
            if not in_references and EXPERIMENT_TITLE_RE.search(title):
                inherited = ("findings", level)
            elif not in_references and METHOD_TITLE_RE.search(title):
                inherited = ("method", level)
        elif inherited and level <= inherited[1]:
            inherited = None
        if in_references:
            category = "references"
        elif base == "priority":
            category = "priority"
        elif not in_references and level == 1 and EXPERIMENT_TITLE_RE.search(title):
            category = "findings"
        elif not in_references and level == 1 and METHOD_TITLE_RE.search(title):
            category = "method"
        elif inherited and not in_references:
            category = inherited[0]
        else:
            category = base
        section["category"] = category


def plan_batches(sections: list[dict[str, Any]], max_chars: int, max_response_tokens: int,
                 template_tokens: int) -> tuple[list[dict[str, Any]], int]:
    char_limit = min(max_chars, int((max_response_tokens - template_tokens) / RESPONSE_TOKENS_PER_SOURCE_CHAR))
    if char_limit < 500:
        raise ValueError("Response-token reserve leaves too little source text per batch.")
    chunks = [chunk for section in sections for chunk in split_section_chunks(section, char_limit)]
    # First chunk each section and preserve source order within a section. A batch
    # contains at most three sections and never exceeds the deterministic limit.
    batches = []
    current = []
    current_chars = 0
    for chunk in chunks:
        section_ids = {item["section_id"] for item in current}
        prospective_ids = section_ids | {chunk["section_id"]}
        size = len(chunk["source_text"])
        if current and (current_chars + size > char_limit or len(prospective_ids) > 3):
            batches.append(current)
            current = []
            current_chars = 0
        current.append(chunk)
        current_chars += size
    if current:
        batches.append(current)
    records = []
    for chunks_in_batch in batches:
        source_chars = sum(len(item["source_text"]) for item in chunks_in_batch)
        records.append({
            "batch_id": f"batch_{len(records) + 1:03d}",
            "source_chars": source_chars,
            "section_ids": list(dict.fromkeys(item["section_id"] for item in chunks_in_batch)),
            "pages": sorted({page for item in chunks_in_batch for page in item["pages"]}),
            "categories": list(dict.fromkeys(item["category"] for item in chunks_in_batch)),
            "estimated_response_tokens": int(math.ceil(source_chars * RESPONSE_TOKENS_PER_SOURCE_CHAR + template_tokens)),
            "chunks": chunks_in_batch,
            "response_schema": {
                "batch_id": "repeat this batch id",
                "section_notes": [{"section_id": "source section id", "title": "exact original title",
                                   "title_zh": "Chinese translation", "purpose": "", "method": "",
                                   "result": "", "conclusion": "", "transition": "relation to next source section",
                                   "anchors": [{"anchor_id": "copied anchor id", "artifact": "copied artifact",
                                                "level": "L1", "quote": "exact source substring for numeric claims"}]}],
            },
        })
    return records, char_limit


def page_ranges(pages: Iterable[int]) -> list[list[int]]:
    values = sorted({int(page) for page in pages if isinstance(page, int) or str(page).isdigit()})
    if not values:
        return []
    ranges = []
    start = previous = values[0]
    for page in values[1:]:
        if page == previous + 1:
            previous = page
            continue
        ranges.append([start, previous])
        start = previous = page
    ranges.append([start, previous])
    return ranges


def priority_key(batch: dict[str, Any]) -> tuple[int, int]:
    ranks = {"priority": 0, "method": 1, "findings": 2, "body": 3,
             "captions": 4, "tables": 5, "references": 6}
    rank = min(ranks.get(category, 1) for category in batch["categories"])
    return rank, int(batch["batch_id"].split("_")[-1])


def affordable_batch_prefix(batch: dict[str, Any], projected_s: float, budget_s: float,
                            observed_rate_s_per_section: float, template_tokens: int) -> dict[str, Any] | None:
    """Keep the longest affordable prefix of whole sections in a high-value batch."""
    if priority_key(batch)[0] > 2:
        return None
    selected_ids = []
    selected_chunks = []
    for section_id in batch.get("section_ids", []):
        candidate_ids = selected_ids + [section_id]
        estimate = max(5.0, observed_rate_s_per_section * len(candidate_ids))
        if projected_s + estimate > budget_s:
            break
        selected_ids = candidate_ids
        selected_chunks.extend(chunk for chunk in batch["chunks"] if chunk["section_id"] == section_id)
    if not selected_ids or len(selected_ids) == len(batch.get("section_ids", [])):
        return None
    trimmed = deepcopy(batch)
    source_chars = sum(len(chunk["source_text"]) for chunk in selected_chunks)
    trimmed.update({
        "source_chars": source_chars,
        "section_ids": selected_ids,
        "pages": sorted({page for chunk in selected_chunks for page in chunk["pages"]}),
        "categories": list(dict.fromkeys(chunk["category"] for chunk in selected_chunks)),
        "estimated_response_tokens": int(math.ceil(source_chars * RESPONSE_TOKENS_PER_SOURCE_CHAR + template_tokens)),
        "chunks": selected_chunks,
        "trimmed_from_original_section_ids": list(batch["section_ids"]),
        "selection_note": "Only a whole-section prefix fit the remaining budget; omitted sections remain explicitly excluded.",
    })
    return trimmed


def deadline_status(elapsed_s: float, completed_section_occurrences: int = 0,
                    remaining_section_occurrences: int = 0,
                    elapsed_before_notes_s: float = 0.0) -> dict[str, Any]:
    elapsed = max(0.0, float(elapsed_s))
    merge_now = elapsed >= MERGE_DEADLINE_S
    stop_new = elapsed >= STOP_NEW_BATCHES_S
    report = {
        "elapsed_s": round(elapsed, 3),
        "stop_new_batches_after_s": STOP_NEW_BATCHES_S,
        "merge_deadline_s": MERGE_DEADLINE_S,
        "stop_new_batches": stop_new,
        "merge_now": merge_now,
        "completed_section_occurrences": completed_section_occurrences,
        "remaining_section_occurrences": remaining_section_occurrences,
        "replan_recommended": False,
        "action": "merge_now" if merge_now else "stop_and_merge" if stop_new else "continue_or_replan",
    }
    if completed_section_occurrences >= 2 and remaining_section_occurrences > 0 and not stop_new:
        notes_elapsed = max(0.0, elapsed - elapsed_before_notes_s)
        rate = notes_elapsed / completed_section_occurrences
        projected_finish = elapsed + rate * remaining_section_occurrences
        replan = projected_finish > STOP_NEW_BATCHES_S
        report.update({
            "observed_rate_s_per_section_occurrence": round(rate, 3),
            "projected_finish_s": round(projected_finish, 3),
            "replan_recommended": replan,
            "replan_command": f"prepare --observed-rate-s-per-section {rate:.3f} --observed-rate-supplied",
        })
        if replan:
            report["action"] = "replan_now"
    return report


def checkpoint_report(output: Path, work: Path, supplied_elapsed_s: float | None) -> dict[str, Any]:
    state_path = output / "notes_run.json"
    state = load_json(state_path) if state_path.exists() else None
    if state:
        elapsed = time.monotonic() - float(state["started_monotonic_s"]) + float(state.get("elapsed_before_notes_s", 0.0))
        elapsed_before = float(state.get("elapsed_before_notes_s", 0.0))
        source = "prepare_monotonic_clock_plus_elapsed_before_notes"
    elif supplied_elapsed_s is not None:
        elapsed = supplied_elapsed_s
        elapsed_before = 0.0
        source = "legacy_supplied_elapsed_without_notes_run_state"
    else:
        raise ValueError("No notes_run.json clock state; supply --elapsed-s only for a legacy run.")
    completed_occurrences = 0
    remaining_occurrences = 0
    completed_batches = []
    plan_path = output / "budget_plan.json"
    if plan_path.exists():
        plan = load_json(plan_path)
        # A section split across several chunks/batches is written once, so completion is
        # measured over the union of selected section IDs rather than per-batch occurrences.
        expected_by_batch = {}
        for batch_id in plan.get("selected_batch_ids", []):
            batch_path = work / "notes" / "batches" / f"{batch_id}.json"
            if not batch_path.exists():
                continue
            expected_by_batch[batch_id] = {section_id for section_id in load_json(batch_path).get("section_ids", [])
                                           if section_id}
        completed_ids: set[str] = set()
        for batch_id, expected_ids in expected_by_batch.items():
            response_path = work / "notes" / "responses" / f"{batch_id}.json"
            if not response_path.exists():
                continue
            response = load_json(response_path)
            completed_ids.update(note.get("section_id") for note in items_value(response.get("section_notes", []))
                                 if note.get("section_id"))
        all_expected = set().union(*expected_by_batch.values()) if expected_by_batch else set()
        completed_occurrences = len(all_expected & completed_ids)
        remaining_occurrences = len(all_expected - completed_ids)
        completed_batches = [batch_id for batch_id, expected_ids in expected_by_batch.items()
                             if expected_ids and expected_ids <= (completed_ids & all_expected)]
    report = deadline_status(elapsed, completed_occurrences, remaining_occurrences, elapsed_before)
    report.update({"elapsed_source": source, "completed_batch_ids": completed_batches,
                   "completion_unit": "unique_section_ids_over_selected_batches",
                   "supplied_elapsed_ignored": bool(state and supplied_elapsed_s is not None)})
    write_json(output / "deadline_status.json", report)
    with (output / "checkpoints.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, ensure_ascii=False) + "\n")
    return report


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    output = Path(args.output); work = Path(args.work)
    output.mkdir(parents=True, exist_ok=True)
    run_state_path = output / "notes_run.json"
    if not run_state_path.exists():
        write_json(run_state_path, {"schema_version": "notes-run-clock/v1",
                                    "started_at_utc": utc_now(), "started_monotonic_s": time.monotonic(),
                                    "elapsed_before_notes_s": args.elapsed_before_notes_s,
                                    "note": "Checkpoint computes elapsed from this clock; Agent-supplied estimates are not authoritative."})
    notes_work = work / "notes"
    batch_dir = notes_work / "batches"
    response_dir = notes_work / "responses"
    batch_dir.mkdir(parents=True, exist_ok=True)
    response_dir.mkdir(parents=True, exist_ok=True)
    existing_plan_path = notes_work / "budget_plan.json"
    if args.observed_rate_supplied and existing_plan_path.exists():
        initial_plan_path = notes_work / "budget_plan_initial.json"
        if not initial_plan_path.exists():
            initial_plan = load_json(existing_plan_path)
            write_json(initial_plan_path, initial_plan)
            write_json(output / "budget_plan_initial.json", initial_plan)
    case = load_json(args.case)
    result_path = output / "result.json"
    result = load_json(result_path) if result_path.exists() else initial_result(case)
    write_json(result_path, result)
    documents = load_documents(output)
    all_sections = []
    all_anchors = []
    all_warnings = []
    document_info = []
    all_pages = []
    for path, document in documents:
        sections, anchors, warnings = build_sections(path.name, document)
        all_sections.extend(sections); all_anchors.extend(anchors); all_warnings.extend(warnings)
        pages = [int(page["page"]) for page in document.get("pages", [])]
        all_pages.extend(pages)
        title_anchor = None
        if document.get("title_evidence"):
            for page, block in ordered_blocks(document):
                if block.get("block_id") == document["title_evidence"]:
                    title_anchor = make_anchor(path.name, "front", page, block)
                    all_anchors.append(title_anchor)
                    break
        document_info.append({"artifact": path.name, "title": document.get("title"),
                              "title_anchor": title_anchor, "source_pdf": document.get("source_pdf"),
                              "page_count": document.get("page_count"), "selected_pages": pages})
    if not all_sections:
        raise ValueError("No source sections detected; use manual section review before note generation.")
    assign_section_categories(all_sections)
    batches, char_limit = plan_batches(all_sections, args.max_batch_chars,
                                       args.max_response_tokens, args.template_tokens)
    observed_rate = args.observed_rate_s_per_section
    projected_by_batch = {batch["batch_id"]: max(5.0, observed_rate * len(batch["section_ids"])) for batch in batches}
    selected = []
    projected = args.elapsed_before_notes_s
    for batch in sorted(batches, key=priority_key):
        if len(selected) >= args.max_batches:
            break
        estimate = projected_by_batch[batch["batch_id"]]
        if projected + estimate > args.budget_seconds:
            trimmed = affordable_batch_prefix(batch, projected, args.budget_seconds,
                                              observed_rate, args.template_tokens)
            if trimmed:
                selected.append(trimmed)
                projected += max(5.0, observed_rate * len(trimmed["section_ids"]))
            break
        selected.append(batch)
        projected += estimate
    selected_ids = {batch["batch_id"] for batch in selected}
    for batch in selected:
        write_json(batch_dir / f"{batch['batch_id']}.json", batch)
    selected_chunks = [chunk for batch in selected for chunk in batch["chunks"]]
    requested_chunks = [chunk for batch in batches for chunk in batch["chunks"]]
    selected_section_ids = {chunk["section_id"] for chunk in selected_chunks}
    requested_section_ids = {chunk["section_id"] for chunk in requested_chunks}
    fully_excluded_sections = sorted(requested_section_ids - selected_section_ids)
    partially_excluded_sections = sorted({chunk["section_id"] for chunk in requested_chunks
                                          if chunk not in selected_chunks} & selected_section_ids)
    covered_pages = sorted({page for chunk in selected_chunks for page in chunk["pages"]})
    uncovered_pages = sorted(set(all_pages) - set(covered_pages))
    plan = {
        "schema_version": "notes-budget/v1", "created_at": utc_now(),
        "elapsed_before_notes_s": round(args.elapsed_before_notes_s, 3),
        "observed_rate_s_per_section": observed_rate,
        "projection_is_heuristic": not args.observed_rate_supplied,
        "budget_seconds": args.budget_seconds, "projected_total_s": round(projected, 3),
        "stop_new_batches_after_s": STOP_NEW_BATCHES_S,
        "merge_deadline_s": MERGE_DEADLINE_S,
        "adaptive_replan_after_completed_batches": 2,
        "checkpoint_command": "python scripts/notes_pipeline.py checkpoint --output <OUTPUT> --work <WORK>",
        "requested_sections": len(requested_section_ids), "selected_sections": len(selected_section_ids),
        "excluded_sections": len(fully_excluded_sections),
        "excluded_section_ids": fully_excluded_sections,
        "partially_excluded_section_ids": partially_excluded_sections,
        "requested_chunks": len(requested_chunks), "selected_chunks": len(selected_chunks),
        "batches": len(selected), "max_batches": args.max_batches,
        "max_batch_chars": args.max_batch_chars, "effective_batch_char_limit": char_limit,
        "max_response_tokens": args.max_response_tokens,
        "response_token_formula": f"ceil(source_characters * {RESPONSE_TOKENS_PER_SOURCE_CHAR} + field_template_tokens)",
        "response_token_planning_note": "Heuristic calibrated against R2 observed maximum outputs of 4555/5105 tokens; 13000 remains below the 16384 response limit and is not a guarantee.",
        "covered_pages": covered_pages, "excluded_page_ranges": page_ranges(uncovered_pages),
        "priority_order": "title/abstract/conclusion > methods > experiments/results > body > captions > tables > references/appendix",
        "selected_batch_ids": [batch["batch_id"] for batch in selected],
        "trimmed_batch_ids": [batch["batch_id"] for batch in selected if batch.get("trimmed_from_original_section_ids")],
        "excluded_batch_ids": [batch["batch_id"] for batch in batches if batch["batch_id"] not in selected_ids],
    }
    write_json(notes_work / "budget_plan.json", plan)
    write_json(output / "budget_plan.json", plan)
    write_json(notes_work / "section_order.json", {"sections": [
        {key: section.get(key) for key in ("section_id", "artifact", "number", "title", "level", "page")}
        for section in all_sections]})
    write_json(notes_work / "anchors.json", {"anchors": all_anchors})
    write_json(output / "anchors.json", {"anchors": all_anchors})
    precondition_candidates = extract_preconditions(all_sections)
    knowledge_candidates = extract_knowledge_candidates(all_sections)
    write_json(notes_work / "precondition_candidates.json", {"items": precondition_candidates})
    write_json(output / "precondition_candidates.json", {"items": precondition_candidates})
    write_json(notes_work / "knowledge_candidates.json", {"items": knowledge_candidates})
    write_json(output / "knowledge_candidates.json", {"items": knowledge_candidates})
    write_json(notes_work / "documents.json", {"documents": document_info})
    for warning in all_warnings:
        add_uncertainty(result, "Section segmentation", warning)
    add_change(result, "notes_prepare",
               f"Prepared {len(selected)} of {len(batches)} batches; {len(precondition_candidates)} precondition and {len(knowledge_candidates)} terminology candidates.")
    if len(selected) < len(batches):
        result["status"] = "partial"
        result["status_reason"] = (f"The 900-second contract uses a 660-second internal merge deadline; planning selected {len(selected)} of "
                                   f"{len(batches)} batches. Excluded sections and pages are listed in budget_plan.json.")
        add_uncertainty(result, "Uncovered source sections",
                        "Budget planning excluded batches: " + ", ".join(plan["excluded_batch_ids"]))
    else:
        result["status"] = "partial"
        result["status_reason"] = "Evidence and batches prepared; Agent-written notes and verification remain."
    write_json(result_path, result)
    summary = {"documents": len(documents), "sections": len(all_sections), "batches_selected": len(selected),
               "batches_total": len(batches), "precondition_candidates": len(precondition_candidates),
               "knowledge_candidates": len(knowledge_candidates), "batch_directory": str(batch_dir),
               "response_directory": str(response_dir), "elapsed_s": round(time.monotonic() - started, 3)}
    write_json(output / "notes_prepare.json", summary)
    return summary


def anchor_index(anchors: list[dict[str, Any]]) -> dict[tuple[str | None, str], list[dict[str, Any]]]:
    index = defaultdict(list)
    for anchor in anchors:
        index[(None, anchor.get("anchor_id"))].append(anchor)
        index[(anchor.get("artifact"), anchor.get("anchor_id"))].append(anchor)
        block_key = f"{anchor.get('artifact')}|{anchor.get('page')}|{anchor.get('block_id')}"
        index[("__block__", block_key)].append(anchor)
    return index


def resolve_anchor(value: Any, index: dict[tuple[str | None, str], list[dict[str, Any]]]) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(value, dict):
        return None, "Anchor must be an object."
    anchor_id = value.get("anchor_id")
    artifact = value.get("artifact")
    candidates = index.get((artifact, anchor_id), []) if anchor_id else []
    if not candidates and anchor_id and artifact:
        candidates = index.get((None, anchor_id), [])
    if not candidates and not anchor_id and value.get("block_id") is not None and value.get("page") is not None:
        block_key = f"{artifact}|{value.get('page')}|{value.get('block_id')}"
        candidates = index.get(("__block__", block_key), [])
    if len(candidates) != 1:
        return None, f"Anchor does not resolve uniquely: artifact={artifact!r}, anchor_id={anchor_id!r}."
    resolved = deepcopy(candidates[0])
    requested_level = value.get("level")
    if requested_level:
        if requested_level not in LEVEL_RANK:
            return None, f"Unknown anchor level: {requested_level}."
        resolved["level"] = requested_level
    for key in ("quote", "table_id", "row", "col", "figure_id", "formula_id"):
        if key in value:
            resolved[key] = value[key]
    return resolved, None


def card_field_items(card: dict[str, Any], field: str) -> list[dict[str, Any]]:
    """Accept equivalent summary/list baseline representations without changing content."""
    value = card.get(field) if isinstance(card, dict) else None
    if isinstance(value, dict) and isinstance(value.get("items"), list):
        return [item for item in value["items"] if isinstance(item, dict)]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict) and any(value.get(key) not in (None, "") for key in ("text", "summary", "claim", "description")):
        item = dict(value)
        if field == "research_question":
            item["text"] = value.get("text") or value.get("summary")
        elif field == "data":
            item["description"] = value.get("description") or value.get("summary")
        elif field == "method":
            item["name"] = value.get("name") or "Overall method"
            item["conditions"] = value.get("conditions") or value.get("summary")
        elif field == "findings":
            item["claim"] = value.get("claim") or value.get("summary")
            item["evidence"] = value.get("evidence") or value.get("summary")
        else:
            item["text"] = value.get("text") or value.get("summary")
        return [item]
    return []


def knowledge_term(item: dict[str, Any]) -> Any:
    return item.get("term") or item.get("topic") or item.get("name")


def knowledge_definition(item: dict[str, Any]) -> Any:
    return item.get("definition") or item.get("point") or item.get("summary")


def iter_note_items(result: dict[str, Any]) -> Iterable[tuple[str, dict[str, Any], str, bool]]:
    for index, note in enumerate(result.get("section_notes", [])):
        if isinstance(note, dict):
            text = " ".join(str(note.get(key, "")) for key in ("purpose", "method", "result", "conclusion", "transition"))
            yield f"section_notes[{index}]", note, text, False
    card = result.get("paper_card", {})
    if not isinstance(card, dict):
        return
    questions = card_field_items(card, "research_question")
    for question in questions:
        yield "paper_card.research_question", question, str(question.get("text", "")), False
    scientific_keys = {
        "data": ("name", "description", "size"),
        "method": ("name", "conditions"),
        "findings": ("claim", "evidence", "strength"),
        "limitations": ("text",),
        "preconditions": ("text", "type"),
    }
    for field in ("data", "method", "findings", "limitations", "preconditions"):
        items = card_field_items(card, field)
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            text = json.dumps({key: item[key] for key in scientific_keys[field] if key in item}, ensure_ascii=False)
            yield f"paper_card.{field}.items[{index}]", item, text, field == "findings"
    for index, item in enumerate(result.get("knowledge_points", [])):
        if isinstance(item, dict):
            yield f"knowledge_points[{index}]", item, str(knowledge_definition(item) or ""), False


def token_set(pattern: re.Pattern[str], text: str) -> set[str]:
    return {match.group(0) for match in pattern.finditer(text or "")}


def verify_loaded(result: dict[str, Any], anchors: list[dict[str, Any]], plan: dict[str, Any],
                  responses: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    index = anchor_index(anchors)
    errors = []
    warnings = []
    resolved_sources = []
    seen_sources = set()
    anchor_total = 0
    anchor_resolved = 0
    numeric_total = 0
    numeric_compliant = 0
    numeric_token_checks = 0
    numeric_token_failures = 0
    chinese_numeric_token_checks = 0
    findings_total = 0
    findings_compliant = 0
    for path, item, text, is_finding in iter_note_items(result):
        numeric = bool(NUMBER_RE.search(text) or CHINESE_NUMBER_RE.search(text)
                       or CITATION_RE.search(text) or FIGURE_TABLE_RE.search(text)
                       or FORMULA_NUMBER_RE.search(text))
        if numeric:
            numeric_total += 1
        if is_finding:
            findings_total += 1
        item_anchors = item.get("anchors", [])
        if not isinstance(item_anchors, list) or not item_anchors:
            errors.append(f"{path} has no anchors.")
            continue
        best_rank = 0
        quotes = []
        for anchor_index_in_item, raw_anchor in enumerate(item_anchors):
            anchor_total += 1
            anchor, error = resolve_anchor(raw_anchor, index)
            anchor_path = f"{path}.anchors[{anchor_index_in_item}]"
            if error:
                errors.append(anchor_path + ": " + error)
                continue
            anchor_resolved += 1
            best_rank = max(best_rank, LEVEL_RANK[anchor["level"]])
            quote = anchor.get("quote")
            source = next((entry for entry in anchors if entry.get("anchor_id") == anchor.get("anchor_id")
                           and entry.get("artifact") == anchor.get("artifact")), None)
            if anchor["level"] == "L1":
                if not anchor.get("bbox") or not isinstance(quote, str) or not quote.strip():
                    errors.append(anchor_path + ": L1 requires bbox and an exact quote.")
                elif source is not None and quote not in str(source.get("quote", "")):
                    errors.append(anchor_path + ": quote is not an exact substring of the indexed source block.")
                else:
                    quotes.append(quote or "")
            key = json.dumps(anchor, ensure_ascii=False, sort_keys=True)
            if key not in seen_sources:
                seen_sources.add(key); resolved_sources.append(anchor)
        if numeric and best_rank >= 3:
            numeric_compliant += 1
        elif numeric:
            errors.append(path + ": numeric/citation/formula-bearing claim requires an L1 anchor.")
        if is_finding and best_rank >= 2:
            findings_compliant += 1
        elif is_finding:
            errors.append(path + ": finding requires at least an L2 anchor.")
        for pattern, label in ((NUMBER_RE, "number"), (CHINESE_NUMBER_RE, "Chinese numeral"),
                               (UNIT_RE, "number+unit"), (CITATION_RE, "citation"),
                               (FORMULA_NUMBER_RE, "formula number")):
            for token in sorted(token_set(pattern, text)):
                numeric_token_checks += 1
                if label == "Chinese numeral":
                    chinese_numeric_token_checks += 1
                if not any(token in quote for quote in quotes):
                    numeric_token_failures += 1
                    if label == "Chinese numeral":
                        errors.append(f"{path}: Chinese numeral {token!r} is not exactly grounded; retain the source numeric form in the Chinese note.")
                    else:
                        errors.append(f"{path}: {label} {token!r} is absent from all L1 anchor quotes.")
    card = result.get("paper_card", {})
    field_status = {}
    for field in CARD_FIELDS:
        value = card.get(field) if isinstance(card, dict) else None
        items = card_field_items(card, field)
        anchored = bool(items) and all(isinstance(item, dict) and item.get("anchors") for item in items)
        explained_absence = bool(isinstance(card, dict) and isinstance(card.get("field_notes"), dict)
                                 and card.get("field_notes", {}).get(field))
        field_status[field] = {"items": len(items), "anchored": anchored,
                               "explained_absence": explained_absence}
        if not anchored:
            message = f"paper_card.{field} is empty or contains an unanchored item."
            if explained_absence:
                warnings.append(message + " An explicit not-reported/empty reason is present; confirm it manually.")
            else:
                errors.append(message)
    for index, item in enumerate(card_field_items(card, "preconditions")):
        if item.get("type") not in PRECONDITION_TYPES:
            errors.append(f"paper_card.preconditions.items[{index}] has an invalid type.")
        if not item.get("applies_to"):
            warnings.append(f"paper_card.preconditions.items[{index}] does not identify the finding/method to which it applies.")
    expected_batches = set(plan.get("selected_batch_ids", []))
    missing_batches = sorted(expected_batches - set(responses))
    for batch_id in missing_batches:
        errors.append(f"Missing Agent response for selected {batch_id}.")
    expected_sections = {chunk["section_id"] for batch_id in expected_batches
                         for chunk in responses.get("__batches__", {}).get(batch_id, {}).get("chunks", [])}
    observed_sections = {note.get("section_id") for note in result.get("section_notes", []) if isinstance(note, dict)}
    for section_id in sorted(expected_sections - observed_sections):
        errors.append(f"Selected source section lacks a section note: {section_id}.")
    knowledge = result.get("knowledge_points", [])
    normalized = [normalized_term(knowledge_term(item)) for item in knowledge if isinstance(item, dict) and knowledge_term(item)]
    duplicate_count = sum(count - 1 for count in Counter(normalized).values() if count > 1)
    verification = {
        "schema_version": "notes-verification/v1", "checked_at": utc_now(),
        "valid": not errors, "errors": errors, "warnings": warnings,
        "anchor_resolvability": {"resolved": anchor_resolved, "total": anchor_total,
                                 "rate": anchor_resolved / anchor_total if anchor_total else None},
        "anchor_granularity": {"numeric_claims": numeric_total, "numeric_L1_compliant": numeric_compliant,
                               "rate": numeric_compliant / numeric_total if numeric_total else None,
                               "findings": findings_total, "findings_at_least_L2": findings_compliant},
        "numeric_and_caption_tokens": {"checked": numeric_token_checks, "ungrounded": numeric_token_failures,
                                       "chinese_numeral_tokens": chinese_numeric_token_checks,
                                       "note": "Checks note-side numeric/citation/formula tokens against L1 quotes; it is not a semantic accuracy score."},
        "field_completeness": field_status,
        "source_coverage": {"selected_batches": len(expected_batches), "responses": len(expected_batches & set(responses)),
                            "missing_batches": missing_batches,
                            "selected_sections": len(expected_sections), "section_notes_for_selected": len(expected_sections & observed_sections),
                            "budget_excluded_batches": plan.get("excluded_batch_ids", [])},
        "knowledge_points": {"count": len(knowledge), "normalized_duplicate_count": duplicate_count,
                             "duplicate_rate": duplicate_count / len(knowledge) if knowledge else None},
        "conflict_candidates": len(result.get("conflicts", [])),
        "manual_review_required": ["Verify claim semantics and section-summary fidelity against the source.",
                                   "Confirm every explained empty field and every possible conflict.",
                                   "Inspect rendered pages for multi-column, table, formula, and OCR-dependent claims."],
    }
    return verification, resolved_sources


def items_value(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict) and isinstance(value.get("items"), list):
        return [item for item in value["items"] if isinstance(item, dict)]
    return []


def merge_knowledge(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    groups = defaultdict(list)
    order = []
    for item in items:
        key = normalized_term(knowledge_term(item))
        if not key:
            continue
        if key not in groups:
            order.append(key)
        groups[key].append(item)
    merged = []
    conflicts = []
    for key in order:
        group = groups[key]
        first = deepcopy(group[0])
        first["term"] = knowledge_term(first)
        aliases = []
        anchors = []
        definitions = []
        positions = []
        for item in group:
            for alias in [knowledge_term(item)] + list(item.get("aliases", [])):
                if alias and normalized_term(alias) != key and normalized_term(alias) not in {normalized_term(a) for a in aliases}:
                    aliases.append(alias)
            for anchor in item.get("anchors", []):
                signature = json.dumps(anchor, sort_keys=True, ensure_ascii=False)
                if signature not in {json.dumps(a, sort_keys=True, ensure_ascii=False) for a in anchors}:
                    anchors.append(anchor)
                positions.append(anchor)
            definition = str(knowledge_definition(item) or "").strip()
            if definition and compact(definition) not in {compact(value) for value in definitions}:
                definitions.append(definition)
        first["aliases"] = aliases
        first["anchors"] = anchors
        first["definition"] = definitions[0] if definitions else ""
        if len(definitions) > 1:
            conflict_id = f"conflict_kp_{len(conflicts) + 1:03d}"
            first["alternative_definitions"] = definitions[1:]
            first["conflict_ids"] = [conflict_id]
            conflicts.append({"id": conflict_id, "type": "possible_definition_conflict",
                              "description": f"Knowledge point {first.get('term')!r} has non-identical definitions; human review required.",
                              "definitions": definitions, "positions": positions,
                              "requires_human_review": True})
        merged.append(first)
    return merged, conflicts


def notes_markdown(result: dict[str, Any]) -> str:
    lines = ["# 文献结构化笔记", "", "> 本文件由当前案例证据与 Agent 响应生成；语义与图表仍须按 `manual_review.md` 复核。", ""]
    for note in result.get("section_notes", []):
        heading = " ".join(str(value) for value in (note.get("number"), note.get("title")) if value)
        lines.extend([f"## {heading or note.get('section_id', 'Untitled section')}", "",
                      f"- 中文标题：{note.get('title_zh', '')}", f"- 目的：{note.get('purpose', '')}",
                      f"- 方法：{note.get('method', '')}", f"- 结果：{note.get('result', '')}",
                      f"- 结论：{note.get('conclusion', '')}", f"- 与下一节的承接：{note.get('transition', '')}",
                      f"- 锚点：{', '.join(str(a.get('anchor_id')) for a in note.get('anchors', []) if isinstance(a, dict))}", ""])
    lines.extend(["## 可检索知识点", ""])
    for item in result.get("knowledge_points", []):
        lines.extend([f"### {item.get('id', '')} {item.get('term', '')}", "",
                      f"- 别名：{', '.join(item.get('aliases', []))}", f"- 类型：{item.get('type', '')}",
                      f"- 定义：{item.get('definition', '')}", ""])
    return "\n".join(lines) + "\n"


def manual_markdown(verification: dict[str, Any]) -> str:
    lines = ["# 人工复核清单", "", "本文件记录待复核项，不代表人工复核已经完成。", "",
             "1. 逐条核对论断、数值、变量和方法条件；脚本的 token 检查不等于语义正确。",
             "2. 对多栏页、表格、公式及 OCR 页打开渲染图核验。",
             "3. 确认所有空字段确有材料依据，确认 `conflicts` 中的候选冲突。",
             "4. 确认章节标题、顺序和承接关系保持原文结构。", "",
             "## 机器校验错误", ""]
    lines.extend([f"- {item}" for item in verification["errors"]] or ["- 无机器校验错误；仍需完成上述语义复核。"])
    lines.extend(["", "## 警告", ""])
    lines.extend([f"- {item}" for item in verification["warnings"]] or ["- 无。"])
    return "\n".join(lines) + "\n"


def empty_card() -> dict[str, Any]:
    return {
        "research_question": {"text": "", "anchors": []},
        "data": {"items": []}, "method": {"items": []}, "findings": {"items": []},
        "limitations": {"items": []}, "preconditions": {"items": []}, "field_notes": {},
    }


def assemble_notes(output: Path, notes_work: Path, case: dict[str, Any]) -> dict[str, Any]:
    """Assemble the notes result in memory exactly as merge does, without writing files.

    Shared by merge and precheck so that pre-merge diagnostics cannot drift from
    the errors that merge/verify would report.
    """
    result_path = output / "result.json"
    result = load_json(result_path) if result_path.exists() else initial_result(case)
    plan = load_json(notes_work / "budget_plan.json")
    anchors = load_json(notes_work / "anchors.json")["anchors"]
    batches = {}
    responses = {}
    for batch_id in plan.get("selected_batch_ids", []):
        batch_path = notes_work / "batches" / f"{batch_id}.json"
        if batch_path.exists():
            batches[batch_id] = load_json(batch_path)
        response_path = notes_work / "responses" / f"{batch_id}.json"
        if response_path.exists():
            response = load_json(response_path)
            if response.get("batch_id") != batch_id:
                raise ValueError(f"Response batch_id mismatch in {response_path}")
            responses[batch_id] = response
    responses["__batches__"] = batches
    section_by_id = {}
    for batch_id in plan.get("selected_batch_ids", []):
        for note in items_value(responses.get(batch_id, {}).get("section_notes", [])):
            section_id = note.get("section_id")
            if section_id in section_by_id:
                raise ValueError(f"Duplicate section note: {section_id}")
            section_by_id[section_id] = note
    order = load_json(notes_work / "section_order.json")["sections"]
    selected_section_ids = {chunk["section_id"] for batch in batches.values() for chunk in batch["chunks"]}
    result["section_notes"] = [section_by_id[section["section_id"]] for section in order
                               if section["section_id"] in selected_section_ids and section["section_id"] in section_by_id]
    card_path = notes_work / "paper_card.json"
    result["paper_card"] = load_json(card_path) if card_path.exists() else empty_card()
    knowledge_path = notes_work / "knowledge_points.json"
    raw_knowledge = items_value(load_json(knowledge_path)) if knowledge_path.exists() else []
    result["knowledge_points"], knowledge_conflicts = merge_knowledge(raw_knowledge)
    supplied_conflicts_path = notes_work / "conflicts.json"
    supplied_conflicts = items_value(load_json(supplied_conflicts_path)) if supplied_conflicts_path.exists() else []
    existing_conflicts = [item for item in result.get("conflicts", []) if isinstance(item, dict)
                          and not str(item.get("id", "")).startswith("conflict_kp_")]
    result["conflicts"] = existing_conflicts + supplied_conflicts + knowledge_conflicts
    return {"result": result, "plan": plan, "anchors": anchors, "responses": responses,
            "card_supplied": card_path.exists(), "knowledge_supplied": knowledge_path.exists()}


def merge(args: argparse.Namespace) -> dict[str, Any]:
    output = Path(args.output); notes_work = Path(args.work) / "notes"
    case = load_json(args.case)
    result_path = output / "result.json"
    state = assemble_notes(output, notes_work, case)
    result = state["result"]; plan = state["plan"]; anchors = state["anchors"]; responses = state["responses"]
    glossary = [{"term_id": item.get("id"), "term": item.get("term"), "aliases": item.get("aliases", []),
                 "type": item.get("type"), "anchors": item.get("anchors", [])}
                for item in result["knowledge_points"]]
    write_json(output / "glossary.json", {"items": glossary})
    verification, sources = verify_loaded(result, anchors, plan, responses)
    # Preserve actual parser sources and add each resolved note anchor once.
    combined = []
    seen = set()
    for source in result.get("sources", []) + sources:
        if not isinstance(source, dict):
            continue
        key = json.dumps(source, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key); combined.append(source)
    result["sources"] = combined
    if not state["card_supplied"]:
        add_uncertainty(result, "Paper card", "No Agent-written paper_card.json was supplied.")
    if not state["knowledge_supplied"]:
        add_uncertainty(result, "Knowledge points", "No Agent-written knowledge_points.json was supplied.")
    for error in verification["errors"]:
        if error.startswith("Missing Agent response"):
            add_uncertainty(result, "Missing batch response", error)
    if verification["errors"] or plan.get("excluded_batch_ids") or result.get("uncertainty"):
        result["status"] = "partial"
        result["status_reason"] = (f"Merged available notes with {len(verification['errors'])} verification errors, "
                                   f"{len(plan.get('excluded_batch_ids', []))} excluded batches, and "
                                   f"{len(result.get('uncertainty', []))} unresolved uncertainty entries.")
    else:
        result["status"] = "success"
        result["status_reason"] = "All selected source sections and fields passed deterministic checks; semantic/manual checks remain listed in manual_review.md."
    add_change(result, "notes_merge", f"Merged {len(result['section_notes'])} section notes and {len(result['knowledge_points'])} deduplicated knowledge points.")
    result["metrics"] = dict(result.get("metrics", {}), notes_anchor_count=verification["anchor_resolvability"]["total"],
                             notes_verification_errors=len(verification["errors"]),
                             notes_preconditions=len(result["paper_card"].get("preconditions", {}).get("items", [])))
    (output / "notes.md").write_text(notes_markdown(result), encoding="utf-8", newline="\n")
    (output / "manual_review.md").write_text(manual_markdown(verification), encoding="utf-8", newline="\n")
    write_json(output / "paper_card.json", result["paper_card"])
    write_json(output / "knowledge_points.json", {"items": result["knowledge_points"]})
    write_json(output / "verification.json", verification)
    write_json(result_path, result)
    # Propagate standard note fields only when their names are explicitly in the
    # original contract; unknown fields remain untouched for task-specific work.
    from case_io import contract_specs
    for name in contract_specs(case):
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        mapping = {"sectionnotes": result["section_notes"], "notes": result["section_notes"],
                   "papercard": result["paper_card"], "knowledgepoints": result["knowledge_points"],
                   "glossary": glossary, "verification": verification,
                   "markdown": notes_markdown(result), "notesmarkdown": notes_markdown(result)}
        if key in mapping:
            result[name] = mapping[key]
    contract_errors, contract_warnings = validate_result(case, result)
    verification["contract"] = {"valid": not contract_errors, "errors": contract_errors, "warnings": contract_warnings}
    if contract_errors:
        result["status"] = "partial"
        result["status_reason"] = "Note merge completed but the original output contract has errors; see verification.json."
        verification["valid"] = False
    write_json(result_path, result)
    write_json(output / "verification.json", verification)
    return {"status": result["status"], "verification_errors": len(verification["errors"]),
            "contract_errors": len(contract_errors), "section_notes": len(result["section_notes"]),
            "knowledge_points": len(result["knowledge_points"])}


def verify(args: argparse.Namespace) -> dict[str, Any]:
    output = Path(args.output); notes_work = Path(args.work) / "notes"
    case = load_json(args.case); result = load_json(output / "result.json")
    plan = load_json(notes_work / "budget_plan.json")
    anchors = load_json(notes_work / "anchors.json")["anchors"]
    responses = {}
    batches = {}
    for batch_id in plan.get("selected_batch_ids", []):
        response_path = notes_work / "responses" / f"{batch_id}.json"
        if response_path.exists():
            responses[batch_id] = load_json(response_path)
        batch_path = notes_work / "batches" / f"{batch_id}.json"
        if batch_path.exists():
            batches[batch_id] = load_json(batch_path)
    responses["__batches__"] = batches
    verification, _ = verify_loaded(result, anchors, plan, responses)
    errors, warnings = validate_result(case, result)
    verification["contract"] = {"valid": not errors, "errors": errors, "warnings": warnings}
    verification["valid"] = not verification["errors"] and not errors
    write_json(output / "verification.json", verification)
    (output / "manual_review.md").write_text(manual_markdown(verification), encoding="utf-8", newline="\n")
    return verification


GROUNDING_ERROR_RE = re.compile(
    r"^(?P<path>.+?): (?P<label>number\+unit|number|citation|formula number) '(?P<token>.+)' is absent from all L1 anchor quotes\.$")


def repair_hints(errors: list[str], anchors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn deterministic verification errors into source-located repair instructions."""
    hints = []
    for error in errors:
        entry: dict[str, Any] = {"error": error, "suggestions": []}
        match = GROUNDING_ERROR_RE.match(error)
        if match:
            token = match.group("token")
            number = NUMBER_RE.search(token)
            needle = number.group(0) if number else token
            for anchor in anchors:
                quote = str(anchor.get("quote", ""))
                position = quote.find(needle)
                if position < 0:
                    continue
                entry["suggestions"].append({
                    "anchor_id": anchor.get("anchor_id"), "section_id": anchor.get("section_id"),
                    "page": anchor.get("page"),
                    "matching_source_text": quote[max(0, position - 70):position + len(needle) + 70]})
                if len(entry["suggestions"]) >= 3:
                    break
            entry["action"] = ("Attach an L1 anchor whose quote literally contains the note-side token, or rewrite the note "
                               "in the source's own numeric wording and order. Never delete a real value just to silence the check.")
        elif "Chinese numeral" in error:
            entry["action"] = "Replace the Chinese count word with the exact source numeric form and attach its L1 quote."
        elif "invalid type" in error:
            entry["action"] = "Use exactly one precondition type: scope, sample, condition, assumption, control."
        elif "requires an L1 anchor" in error:
            entry["action"] = "Add an L1 anchor with bbox and a verbatim source quote for this numeric/citation/formula-bearing claim."
        else:
            entry["action"] = "Fix this deterministic error in the Agent-written response or field file, then rerun precheck."
        hints.append(entry)
    return hints


def finding_linkage_gaps(card: dict[str, Any]) -> list[str]:
    findings = card_field_items(card, "findings")
    finding_ids = [str(item.get("id")) for item in findings if item.get("id")]
    linked = set()
    for item in card_field_items(card, "preconditions"):
        applies_to = item.get("applies_to", "")
        values = applies_to if isinstance(applies_to, list) else [applies_to]
        for value in values:
            for match in re.finditer(r"finding[_\s-]?\d+", str(value), re.I):
                normalized = re.sub(r"[\s-]+", "_", match.group(0)).lower()
                linked.update(fid for fid in finding_ids if fid.lower() == normalized)
    return sorted(set(finding_ids) - linked)


def precondition_coverage_report(notes_work: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Report which source condition candidates in selected sections are still unused.

    This makes the previously development-only coverage proxy visible while the Agent
    can still act on it. Candidates remain recall aids, not verified facts.
    """
    candidates_path = notes_work / "precondition_candidates.json"
    if not candidates_path.exists():
        return {"available": False, "note": "No precondition_candidates.json was prepared."}
    candidates = items_value(load_json(candidates_path))
    batches = state["responses"].get("__batches__", {})
    selected_sections = {chunk["section_id"] for batch in batches.values() for chunk in batch.get("chunks", [])}
    index = anchor_index(state["anchors"])
    covered_blocks = set()
    for item in card_field_items(state["result"].get("paper_card", {}), "preconditions"):
        for raw in item.get("anchors", []):
            if not isinstance(raw, dict):
                continue
            resolved, error = resolve_anchor(raw, index)
            if resolved:
                covered_blocks.add((resolved.get("artifact"), resolved.get("block_id")))
    scoped = [item for item in candidates if item.get("section_id") in selected_sections]
    section_priority = {}
    for batch in batches.values():
        rank = priority_key(batch)[0]
        for chunk in batch.get("chunks", []):
            section_id = chunk.get("section_id")
            section_priority[section_id] = min(rank, section_priority.get(section_id, rank))
    uncovered = []
    covered_count = 0
    for candidate in scoped:
        blocks = {(anchor.get("artifact"), anchor.get("block_id"))
                  for anchor in candidate.get("anchors", []) if isinstance(anchor, dict)}
        if blocks & covered_blocks:
            covered_count += 1
            continue
        anchor = next((value for value in candidate.get("anchors", []) if isinstance(value, dict)), {})
        uncovered.append({"candidate_id": candidate.get("candidate_id"), "section_id": candidate.get("section_id"),
                          "type": candidate.get("type"), "block_id": anchor.get("block_id"),
                          "text": str(candidate.get("text", ""))[:220]})
    uncovered.sort(key=lambda item: (section_priority.get(item.get("section_id"), 3),
                                     str(item.get("section_id")), str(item.get("candidate_id"))))
    return {
        "available": True,
        "candidates_in_selected_sections": len(scoped), "covered_candidates": covered_count,
        "candidate_coverage_rate": covered_count / len(scoped) if scoped else None,
        "uncovered_candidate_count": len(uncovered),
        "uncovered_candidates": uncovered[:15],
        "uncovered_candidates_omitted": max(0, len(uncovered) - 15),
        "note": ("Candidate-level coverage within budget-selected sections, ordered by section priority and truncated to 15 items; "
                 "it differs from the benchmark's block-level proxy and is not semantic recall. Review the listed candidates: convert "
                 "source-supported conditions into preconditions with applies_to, or consciously leave non-conditions unused.")}


def precheck(args: argparse.Namespace) -> dict[str, Any]:
    """Run merge-equivalent verification without touching result.json or verification.json."""
    output = Path(args.output); notes_work = Path(args.work) / "notes"
    case = load_json(args.case)
    state = assemble_notes(output, notes_work, case)
    verification, _ = verify_loaded(state["result"], state["anchors"], state["plan"], state["responses"])
    errors = list(verification["errors"])
    deferred = []
    if args.stage == "responses":
        active = []
        for error in errors:
            if error.startswith(("paper_card.", "knowledge_points", "Missing Agent response",
                                 "Selected source section lacks a section note")):
                deferred.append(error)
            else:
                active.append(error)
        errors = active
    coverage = precondition_coverage_report(notes_work, state)
    linkage_gaps = finding_linkage_gaps(state["result"].get("paper_card", {})) if state["card_supplied"] else []
    report = {
        "schema_version": "notes-precheck/v1", "checked_at": utc_now(), "stage": args.stage,
        "valid": not errors, "error_count": len(errors), "errors": errors,
        "deferred_until_finalization": deferred,
        "deferred_note": ("At stage=responses these are paper-card/knowledge errors plus batches and sections not yet written; "
                          "they must be resolved by finalization and the final stage=all precheck."),
        "warnings": verification["warnings"],
        "repair_hints": repair_hints(errors, state["anchors"]),
        "precondition_coverage": coverage,
        "findings_without_precondition": linkage_gaps,
        "report_path": str(notes_work / "precheck_report.json"),
        "read_only": True,
        "note": ("Uses the same assemble_notes and verify_loaded functions as merge; result.json and verification.json are unchanged. "
                 "Fix reported errors in the Agent-written files before merging. Coverage and linkage gaps are review prompts, not failures."),
    }
    write_json(notes_work / "precheck_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prep = subparsers.add_parser("prepare")
    prep.add_argument("--case", default="/input/case.json")
    prep.add_argument("--task", default="/input/task.md")
    prep.add_argument("--output", default="/app/output")
    prep.add_argument("--work", default="/app/work")
    prep.add_argument("--budget-seconds", type=float, default=660.0)
    prep.add_argument("--elapsed-before-notes-s", type=float, default=0.0)
    prep.add_argument("--observed-rate-s-per-section", type=float, default=20.0)
    prep.add_argument("--observed-rate-supplied", action="store_true")
    prep.add_argument("--max-batch-chars", type=int, default=6000)
    prep.add_argument("--max-response-tokens", type=int, default=13000)
    prep.add_argument("--template-tokens", type=int, default=2500)
    prep.add_argument("--max-batches", type=int, default=DEFAULT_MAX_BATCHES)
    checkpoint_parser = subparsers.add_parser("checkpoint")
    checkpoint_parser.add_argument("--elapsed-s", type=float, help="Legacy fallback only; notes_run.json takes precedence.")
    checkpoint_parser.add_argument("--output", default="/app/output")
    checkpoint_parser.add_argument("--work", default="/app/work")
    for command in ("merge", "verify"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--case", default="/input/case.json")
        sub.add_argument("--output", default="/app/output")
        sub.add_argument("--work", default="/app/work")
    precheck_parser = subparsers.add_parser("precheck")
    precheck_parser.add_argument("--case", default="/input/case.json")
    precheck_parser.add_argument("--output", default="/app/output")
    precheck_parser.add_argument("--work", default="/app/work")
    precheck_parser.add_argument("--stage", choices=("responses", "all"), default="all",
                                 help="responses: defer paper-card/knowledge errors until the finalization files exist.")
    args = parser.parse_args()
    if args.command == "prepare":
        report = prepare(args)
    elif args.command == "checkpoint":
        report = checkpoint_report(Path(args.output), Path(args.work), args.elapsed_s)
    elif args.command == "merge":
        report = merge(args)
    elif args.command == "precheck":
        report = precheck(args)
    else:
        report = verify(args)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.command == "precheck":
        return 1 if report.get("error_count") else 0
    if args.command in {"merge", "verify"}:
        errors = report.get("errors", [])
        contract = report.get("contract", {})
        return 1 if errors or contract.get("errors") or report.get("verification_errors") or report.get("contract_errors") else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
