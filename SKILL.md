---
name: scientific-pdf-evidence
description: Parse real scientific PDFs into evidence-indexed structured results, recover multi-column reading order, separate running matter, reconstruct table grids, preserve formula characters and span geometry, and degrade to OCR for scanned pages. Use for PDF-based literature extraction, evidence-grounded question answering, translation, verification, or knowledge structuring that must cite pages and source blocks. Do not trigger for prose-only editing or summarization when no source PDF or document evidence is involved.
---

# Scientific PDF evidence workflow

Produce the requested case result, not a generic full-text dump. Use deterministic extraction first, then answer the actual task from located evidence.

## Non-negotiable rules

- Read the real `/input/case.json`, the actual `task.md`, the referenced PDF, and `environment/resources.yaml` when present. Labels and filenames are not evidence.
- Preserve `case_id` and every original `output_contract` field. Never discard a field because the generic schema differs.
- Write an honest partial `/app/output/result.json` before expensive work; improve it incrementally.
- Distinguish `success`, `partial`, `cannot_determine`, and `refused`. Record actual actions in `change_records` and specific limitations in `uncertainty`.
- Never guess unreadable text, formula LaTeX, missing values, table headers, or scientific meaning. Use `cannot_determine` or a located uncertainty entry.
- Do not claim a benchmark score or measured improvement. Pipeline diagnostics describe observed behavior only.

## 1. Establish paths and contract

Set `SKILL_DIR` to the directory containing this file (the competition installs it as `/skills/weekly-skill`). Set `CASE`, `TASK_MD`, `INPUT_ROOT`, `OUTPUT`, and `WORK` from the actual environment; competition defaults are `/input/case.json`, the supplied `task.md`, `/input`, `/app/output`, and `/app/work`.

Read the case and task before parsing. Identify requested fields, languages, page constraints, and whether the task is parsing, extraction, translation, question answering, verification, or knowledge structuring. If `output_contract` is a JSON schema, preserve all its `properties`, including properties reached through local `$ref` and deterministic `allOf` wrappers; if it is a field list, preserve every named field.

## 2. Run deterministic extraction immediately

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK"
```

The command writes a minimal result before parsing, then checkpoints each extracted page to `result.json` and `document_<name>.partial.json`. It creates `run_manifest.json`, per-document JSON and Markdown, an evidence JSONL index, a compact `document_<name>.review.json` plus checklist, and batch-rendered PNG previews for all selected pages when at most 24 pages are selected (key structural pages for longer documents). Current OCR renders are reused rather than rendered twice. Its internal default budget is 480 seconds, reserving 420 seconds of the 900-second contract for evidence review and case-specific completion; `--budget-seconds` can lower it. Use `--pages 1-3,5` when the case explicitly limits pages; explicit `pages`, `page_numbers`, or `page_range` fields in `case.json` are also honored. It returns nonzero only for a fatal interruption; per-document failures remain represented in the partial result and manifest.

If PyMuPDF is unavailable, the script uses `pdftotext -bbox-layout`. In that fallback, table and font-level structure require agent review. Do not install packages during a scored run unless the environment explicitly permits it.

## 3. Complete OCR only when needed

Inspect `run_manifest.json`, `result.json`, and `uncertainty`. A scanned page already rendered under `OUTPUT/rendered/<document>/page_NNNN.png` needs OCR when its uncertainty says so.

Prefer the platform-declared OCR tool. Save each page as `WORK/ocr/<document>/page_NNNN.json` using the schema in `references/evidence-schema.md`: an object with a `blocks` array; each block contains exact OCR `text` and optional pixel `bbox` and `confidence`. The PNG pixel origin is top-left. Rerun the same extraction command with:

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK" --ocr-dir "$WORK/ocr"
```

If neither the declared OCR tool nor Tesseract is available, keep the rendered image, mark the page incomplete, and state the manual takeover location. Do not transcribe an unread page by imagination.

## 4. Verify structure before using it

Read `document_<name>.review.json` and its `.review.md` checklist first. This compact view contains section summaries, table matrices/spans/gaps, reference previews with exact-text character counts and part locators, formula text/number links, figure groups, field notes, actionable uncertainties, benign diagnostic notes, and preview paths. Exact reference text, formula spans, ordered IDs, and table cells remain in the full document for targeted checks. Do not read the full span-level document end to end unless a specific correction requires it. Routine field-level sources are already attached in `result.json`; verify them instead of rebuilding the evidence index. Do not create additional audit scripts, regenerate existing evidence, or reformat unrelated artifacts; those are optional work and must stop at the convergence deadline.

- Open the already rendered preview for pages involved in the answer, especially multi-column pages, tables, formulas, and low-confidence OCR. Do not rerender a listed preview without a concrete reason.
- In the per-document JSON, follow `ordered_block_ids`; do not use raw content-stream order as reading order. Blocks with `split_from` were separated from a mixed-column source block.
- Check that headers and footers are in `headers_footers`, not body prose. Vertical identifiers outside the central body are retained in `margin_notes`, not the reading order. Treat `continuations` as candidates: they are deliberately not auto-merged. Use `section_tree` for exact numeric parent-child relations and inspect `hierarchy_warnings`; missing ancestors are not synthesized. Same-source split number/title pairs are evaluated as one numbered heading. A quoted multiline Appendix heading is extended only through its geometrically and typographically matched closing line. Numbered and hanging-indent references retain every source block in `parts`, so a continued entry must not lose its later page/column locator.
- For tables, use `matrix`, `cells`, and `spans`; Markdown and HTML are presentations. `caption_relation` is the table's position relative to its caption: `below` means caption first, then table. The first Markdown row is not proof of a semantic header. Borderless detection searches above or below an explicit caption within the same column, rejects prose/figure-like candidates, and may trim a prose prefix only before a sufficiently numeric table band. Above-caption candidates preserve source columns unless repeated numeric anchors support a different grid; wholly empty rows/columns are pruned with synchronized indices. Numeric reconstruction assigns tokens by column centers, rejects ambiguous or unsupported multi-token cells, and retains missing cells in `numeric_row_gaps`. Every numeric token keeps text, bbox, source IDs, and alternative column candidates. Never deduplicate repeated values or fill a blank by shifting later values. A source-supported multi-value cell has `value_kind=multi_value`, original cell/text positions, and separate token records; do not coerce it to one scalar. A cropped `System/Dev/Test` line immediately above a table may be recovered with geometric span candidates; absent labels and unlabeled fragments are recorded, never invented. Left-edge tokens are restored only when expanded source words prove the suffix relation. A single visible `Dev/Test/Validation Set` line immediately above a crop may be recovered only when existing column centers establish one unambiguous contiguous span. Recovered header source blocks leave narrative order. `table_groups` links conservative cross-page continuations while original page tables remain unchanged. Verify all inferred grids, trimmed edges, multi-value cells, and spans visually.
- For figures, use logical `figures` with `component_block_ids` and `text_block_ids`; multiple image components sharing a caption are one logical figure. Vector figures require either numeric-axis evidence or a compact short-label diagram with no same-column prose barrier. Figure-internal text remains in page blocks with page/bbox/figure locators but is excluded from narrative order, section content, and running matter. Captions remain in reading order but do not become section body blocks. Verify all figure groups and captions visually; do not interpret scientific meaning.
- For formulas, use raw Unicode `text` and `spans` with font, flags, `subscript`/`superscript`/`baseline` geometry, and bbox. `fragment_block_ids` preserves the members of a same-baseline display cluster, and `number_block_id` links an adjacent equation number when present. `latex: null` means no reliable LaTeX conversion was made; it is not an unresolved error when the contract requests raw formulas.
- Check `conflicts`, unreadable-character entries, and low OCR confidence. Record disagreements rather than silently choosing a convenient reading.

## 5. Complete the case-specific result

Use the per-document JSON and evidence JSONL as the source of truth. The parser conservatively auto-fills unambiguous fields such as `title`, `abstract`, `sections`, `tables`, `formulas`, `references`, and `reading_order`; review those values rather than assuming they are complete. Author candidates contain a separated leading name line, while affiliation and email lines are retained in their own categories; verify author-list membership. Abstract text must exclude author footnotes and venue/copyright running matter. The parser never auto-fills `answer`, translations, or scientific conclusions. For extraction, translation, or question answering, answer only the requested scope; a translation may be new text, but its source quote and location must remain unchanged.

Each key claim or extracted value needs a source object with `page`, `block_id` or table/figure locator, `bbox` when available, `source_tool`, and an exact `quote` where practical. Cite the smallest sufficient block. For an unsupported item, write the contract's explicit not-reported representation and add a located uncertainty; do not infer it from domain priors.

Update `status`, `status_reason`, `sources`, `uncertainty`, and `change_records` to reflect the actual completed work. Do not leave the script's initialization or deterministic-extraction message as the final explanation. For a pure parsing task, set `status=success` after every requested field has been reviewed and located at a targeted, representative level, even when a legitimate category is empty; exhaustive visual comparison of every body block or reference is not required. Explain every empty field in `field_notes`. Benign rejected-candidate diagnostics are not unresolved fields. Keep `partial` when a concrete requested field, source conflict, or required visual verification remains unresolved. Add no Office or slide artifact unless the case requests one; requested editable artifacts must also receive genuine PDF/PNG rendering through the available renderer.

The field and evidence schemas are specified in `references/evidence-schema.md`. A complete interface example, explicitly marked illustrative, is in `examples/minimal.md`.

## 6. Validate and preserve partial work

```bash
python "$SKILL_DIR/scripts/validate_result.py" --case "$CASE" --result "$OUTPUT/result.json"
```

A successful result with an unexplained empty contract field or no sources fails validation. A genuinely empty category requires a specific `field_notes` entry and produces a review warning. Fix errors, or downgrade status and explain the exact remaining limitation. Warnings require review, not concealment.

During development only, run `python "$SKILL_DIR/scripts/self_test.py"` for 19 synthetic regression groups. Do not run self-tests or Benchmark scripts during a scored case. The public-paper development comparison and its adverse results are documented in `docs/benchmark.md`; it is not a formal case or a substitute for current-case review.

For more than 12 selected pages, stop optional refinements at 480 seconds and validate by 600 seconds. For shorter inputs, stop optional refinements at 600 seconds and validate by 660 seconds. Complete only requested fields after the optional-work cutoff and leave the best honest result on disk; unresolved review remains `partial` rather than crossing the 900-second hard limit. Ensure `result.json`, the best available structured document, evidence index, run manifest, and rendered previews remain on disk. A located partial result is preferable to an unverifiable polished answer.

## Failure handling

| Condition | Required action |
|---|---|
| Encrypted PDF | Refuse unless the case legitimately supplies credentials; record that no password was available. |
| No text layer | Render and use declared OCR or Tesseract; otherwise retain preview and mark incomplete. |
| Image-only table | Preserve the image region and caption, identify manual/OCR takeover, and do not invent cells. |
| Broken fonts or replacement characters | Preserve raw output, flag affected blocks, and verify against the page image. |
| Ambiguous page or column order | Report the affected pages/blocks and inspect previews; do not silently merge. |
| Tool missing | Record actual availability in `run_manifest.json` and use the documented fallback. |
| Contract unclear | Preserve all discoverable fields, use `partial`, and identify the ambiguity in `status_reason`. |
