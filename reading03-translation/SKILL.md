---
name: literature-translation-skill
description: Translate real scientific papers or supplied document blocks into verifiable bilingual output with locked terminology, stable page/block/segment alignment, protected numbers, units, formulas and citations, and deterministic quality reports. Use when an Agent must translate all or an explicit range of a scholarly PDF/document while preserving evidence and output_contract fields. Do not trigger for literary translation, prose-only polishing, summarization without translation, or translation where no source-to-target alignment or verification is needed.
---

# Verifiable scientific literature translation

Deliver the requested translation, not a generic summary. Deterministic scripts handle extraction, segmentation, term enforcement, placeholder restoration, alignment checks, and reports. The model only names glossary candidates, translates bounded batches, and answers case-specific questions from located evidence.

## Non-negotiable rules

- Read the actual `/input/case.json`, supplied `task.md`, referenced source files, and `environment/resources.yaml` when present. Filenames and domain labels are not evidence.
- Preserve `case_id` and every original `output_contract` field. Also retain `status`, `status_reason`, `sources`, `uncertainty`, and `change_records`.
- Write `/app/output/result.json` before expensive work and checkpoint partial results. Never replace a located partial result with an empty response.
- Do not invent unreadable text, formula LaTeX, table cells, references, scientific content, tool versions, request counts, or benchmark results. Mark unresolved material explicitly.
- Do not use model calls for segmentation, numeric/citation checks, terminology scanning, or self-review that scripts can perform. Reserve at least seven of the 64 requests for glossary/final handling; `plan` enforces at most 55 translation batches and an 840-second internal wall-time projection.
- Execute the documented commands directly without reading script source or repeatedly inspecting generated files. Review the glossary once, translate each batch once, then merge/verify once; repeat a step only for a concrete tool or validation error.
- A fluent translation is not thereby a verified translation. Rule-based negation/qualifier checks do not prove semantic equivalence; retain the manual review list.

## 1. Establish paths and scope

Set `SKILL_DIR` to the directory containing this file (`/skills/weekly-skill` in competition), `CASE=/input/case.json`, `INPUT_ROOT=/input`, `OUTPUT=/app/output`, and `WORK=/app/work`. Locate the supplied `task.md` from the actual environment rather than assuming its path.

Identify the source/target languages, full-text or page-range scope, treatment of references, captions, tables, formulas, and any case-specific question or structured field. The commands below use Linux competition paths; on another system replace them with explicit local paths.

## 2. Extract evidence deterministically

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK" --budget-seconds 240
```

The extractor writes an early partial result, final `document_*.json`, evidence indexes, actual tool versions in `run_manifest.json`, and genuine page previews. Use `ordered_block_ids`, not raw PDF content-stream order. Inspect pages with columns, formulas, tables, or broken characters. If a scanned page needs OCR, follow the OCR handoff in `README.md`; never transcribe an unread page by imagination.

For plain-text or already structured cases, create the same segment fields directly from the supplied material and retain stable source locators. Do not require a PDF when the case supplies text.

## 3. Prepare source segments and candidates

```bash
python "$SKILL_DIR/scripts/translation_pipeline.py" prepare \
  --case "$CASE" --task "$TASK_MD" --extracted-dir "$OUTPUT" \
  --output "$OUTPUT" --work "$WORK"
```

Add `--pages "1-3,7"` when the case restricts scope. The command writes `WORK/translation/segments.json`, `glossary_candidates.json`, `budget_initial.json`, and an updated partial result. Read the initial segment/batch count and projected seconds immediately; `plan` later recomputes the projection from the actual protected batches. The command excludes running matter and honors `include_references`; continuation candidates remain unmerged until verified. Long blocks receive deterministic suffixes.

If extraction is incomplete, retain the available segments, add located uncertainty, and continue only where source text is reliable. Do not fill missing paragraphs from prior knowledge.

## 4. Lock the glossary in one model step

Review `glossary_candidates.json` against the source context. Save `WORK/translation/glossary_locked.json` with the same top-level `glossary` array.

- Keep every case-supplied locked term unchanged.
- For each additional term that needs locking, supply `target`, set `locked: true`, and set `verified: true` only after checking its context.
- Leave uncertain or unnecessary candidates unlocked. Record an uncertain translation as `[TERM-UNCERTAIN: <source term>]` in the relevant notes rather than guessing.
- Maintain one target per source term across title, abstract, body, captions, tables, and conclusion. Add a new entry only for a genuinely different sense and record the disambiguation.

Use one model request for glossary naming when candidates require it. If all terms are already locked or no additional naming is needed, do not spend that request. The schema and maintenance rules are in `references/glossary-format.md`.

## 5. Protect terms and sensitive tokens, then plan batches

```bash
python "$SKILL_DIR/scripts/translation_pipeline.py" plan \
  --work "$WORK" --output "$OUTPUT" --batch-size 21 \
  --max-batch-chars 8000 --seconds-per-batch 133.6 --budget-seconds 840 --max-batches 55
```

`plan` protects locked terms, complete dates, numbers, units, formulas, equation/figure/table numbers, citations, URLs, and email addresses as `{{P000001}}` tokens. A term's restoration value is its locked target; every other token's restoration value is the exact source text. It writes `protected_segments.json` and `batches/batch_NNN.json`.

Immediately after `prepare`, inspect the segment and estimated batch counts. `plan` reads the extraction start time and projects `elapsed_before_translation_s + 133.6 s × planned_batches`; 133.6 s/batch comes from `(449.504 − 48.676) / 3` in the v4 development run and is configurable, not a platform timing guarantee. If the projection exceeds 840 seconds or 55 batches, it removes lower-priority content first: title/abstract/conclusion, body, captions, tables, then references. Read `WORK/translation/budget_plan.json` for the actual scope and projection. Every excluded segment remains in the output with `[UNTRANSLATED: 900 秒运行预算不足，按已记录优先级收缩范围]`, a located uncertainty, and final `partial` status. Never silently drop sections or mark a budget-limited run `success`.

The default 21 segments and 8000 protected-source characters per batch reduce response pressure while avoiding unnecessary calls. In v4, the largest observed session output was 6829 tokens and the largest batch contained 5660 protected characters; scaling that upper envelope with a 25% margin gives an estimated 9295 tokens for the largest two-batch development configuration, below the 16384 response limit. The subsequent two-batch run observed 8840 tokens and no truncation. This is not an exact tokenizer or a truncation guarantee. If a response is truncated, retain the raw text as `.txt`, leave the batch missing, and let `merge` produce a located partial result; do not fabricate JSON completion. Each batch includes the locked glossary and at most one neighboring source segment on either side as context; context is not part of the requested translation.

## 6. Translate each batch exactly once

For every `batch_NNN.json`, use one model request and save `WORK/translation/translations/batch_NNN.translation.json`. Return JSON only:

```json
{
  "batch_id": "batch_001",
  "translations": [
    {
      "seg_id": "p001_b016",
      "translation": "含 {{P000001}} 的译文",
      "sentence_alignment": [{"src": "Source sentence with {{P000001}}.", "tgt": "含 {{P000001}} 的译句。"}],
      "notes": "指代、否定、限定或术语处理依据",
      "flags": []
    }
  ]
}
```

Translate every listed segment exactly once, preserve its `seg_id`, and preserve every placeholder exactly once in the full translation and across both sides of sentence alignment. `src` must reproduce the successive sentences of `protected_text` without omission or reordering. Keep negation, modality, comparison, causality, concession, and referents explicit. Do not translate context fields or add a scientific conclusion.

Use `[NEEDS_REVIEW]` in `flags` and explain the exact uncertainty in `notes`; use `[UNTRANSLATED: <原因>]` only when the segment genuinely cannot be translated. Do not spend an extra model request on broad self-review. If a batch fails mechanically, correct its JSON deterministically or retranslate only that batch within the remaining request/time budget.

Record the actual glossary-plus-batch request count in `WORK/model_usage.json` as `{"model_requests": <integer>, "definition": "glossary naming + translation batch requests only"}`. This translation-scoped count must not be compared directly with session-level `model/call-end` events, which also include Agent orchestration. If the count is unknown, omit the file; the result reports `null` rather than an estimate.

## 7. Merge, verify, and render

```bash
python "$SKILL_DIR/scripts/translation_pipeline.py" merge \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/translation_pipeline.py" verify \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/validate_result.py" \
  --case "$CASE" --result "$OUTPUT/result.json"
```

`merge` rejects duplicate/out-of-scope batch or segment IDs, checks placeholder multisets, restores locked terms and original sensitive tokens, verifies source-sentence coverage, and writes:

- `result.json`: all original contract fields plus located bilingual segments, glossary, captions/tables/formulas/references, verification, review list, sources, uncertainty, changes, and measured metrics;
- `bilingual.md`: editable segment-level original/translation alignment with sentence pairs;
- `glossary.json`, `verification.json`, and `manual_review.md`.

`success` requires complete unique segment coverage and passing mechanical ID, placeholder, term, number/unit, formula/figure/table, and citation checks. Missing batches or mechanical failures produce `partial`. A rule-preserved negation or qualifier is not a semantic proof; review items remain visible even for a mechanically successful result. Complete any additional case-specific `output_contract` fields from the same evidence before final validation.

## 8. Failure handling

| Condition | Required handling |
|---|---|
| Missing text layer | Render and use declared OCR/Tesseract; if unavailable, preserve the preview and use `[UNTRANSLATED: 无文字层]` with page location. |
| Blurred scan or low OCR confidence | Preserve raw OCR and confidence; mark `[NEEDS_REVIEW]` and identify the page/block for manual takeover. |
| Image formula | Preserve region and number; use `[UNTRANSLATED: 公式为图片，见原文 p.X]` where text is required. Never invent LaTeX. |
| Image table | Preserve image/caption and available header; do not invent cells. Record the unresolved range. |
| Unparseable references | Keep each original entry separate and untranslated when requested; never merge or silently omit entries. |
| Damaged or incomplete source | Mark the exact missing page/block and continue with reliable segments; do not reconstruct prose. |
| Mixed languages | Identify the actual language; translate only the requested source language and preserve other passages with a located note. |
| Unclear contract | Preserve all discoverable fields, use `partial`, and state the ambiguity in `status_reason`. |

## 9. Limits and self-check

Cross-page continuations are candidates, not automatic merges. OCR confidence is not scientific correctness. Formula candidates can include false positives, and placeholder integrity does not establish correct word choice, reference resolution, causality, or sentence-level semantic alignment. Inspect the generated preview for every questionable source region.

Run `scripts/self_test.py` for the deterministic synthetic checks. For a real run, repeat `verify`, inspect `manual_review.md`, confirm every contract field, and compare a sample of title/abstract/body/caption terms. The alignment and marker conventions are in `references/alignment-spec.md` and `references/untranslated-marks.md`; an explicitly synthetic interface example is in `examples/example_input.md` and `examples/example_output.json`. The post-review 16-sentence risk audit and its non-statistical limits are in `docs/manual_audit.md`.
