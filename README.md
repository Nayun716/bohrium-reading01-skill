# Scientific PDF Evidence

A reusable Agent Skill for evidence-preserving scientific PDF parsing and downstream extraction, translation, question answering, verification, and knowledge structuring. The deterministic program handles document structure; the Agent completes the case-specific `output_contract` from traceable evidence.

## Requirements and provenance

- Python 3.10 or newer; all contract handling and validation use the standard library.
- Preferred extractor: PyMuPDF 1.24 or newer. This working copy was exercised with PyMuPDF 1.28.2. It supplies text spans, images, font geometry, rendering, and table detection.
- Fallback: Poppler `pdftotext` with `-bbox-layout`; `pdftoppm` can render when PyMuPDF is unavailable.
- Optional OCR: Tesseract with `eng` and, when installed, `chi_sim`; alternatively, the platform's declared OCR tool writes the documented JSON handoff.
- No network access, API token, personal file, or undisclosed service is used by the scripts.

Inspect the actual `environment/resources.yaml` when supplied. Tool availability and versions are measured at runtime in `run_manifest.json`, not assumed from this document. If dependency installation is permitted outside a scored run, the preferred extra is installed with `python -m pip install "pymupdf>=1.24"`; the Poppler-only path needs no Python package installation.

## Invocation

Set `SKILL_DIR` to the directory containing `SKILL.md`; supporting files are resolved relative to it, never relative to the caller's working directory.

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case /input/case.json \
  --task /input/task.md \
  --input-root /input \
  --output /app/output \
  --work /app/work
python "$SKILL_DIR/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json
```

All arguments are explicit paths. The defaults match the competition runtime; the internal extraction deadline defaults to 480 seconds and can be changed with `--budget-seconds`, reserving 420 seconds for agent review and contract completion. Use `--pages 1-3,5` or explicit case page fields when scope is limited. Explicit PDF references in `case.json` take precedence; if they do not resolve, the input directory is scanned as a fallback. Multiple explicitly referenced PDFs are processed separately, with a hash suffix when sanitized filenames would collide; dotted stems such as `1706.03762` are preserved in artifact names.

## Outputs

- `result.json`: `case_id`, every original `output_contract` field, status and reason, document result, sources, uncertainty, conflicts, `field_notes`, change records, and measured runtime metrics. Explicitly named parsing fields are conservatively auto-filled for agent review; answers and translations are not.
- `document_<name>.json`: multi-part title and role candidates, abstract, flat sections plus `section_tree`/`hierarchy_warnings`, ordered blocks, tables and `table_groups`, formula candidates, figures and captions, references with independent `parts`, running matter, vertical margin notes, footnotes, continuation candidates, diagnostics, and preview locations.
- `document_<name>.md`: readable ordered extraction with page and block markers.
- `document_<name>_evidence.jsonl`: one located record per block and table.
- `document_<name>.review.json` and `.review.md`: review/v2 section summaries, table matrices/spans/gaps, reference previews and part locators, formula links, logical figures, actionable uncertainties, diagnostic notes, and targeted checklist, avoiding an end-to-end read of span-level JSON.
- `run_manifest.json`: actual environment, tool versions, per-document status and elapsed time, overall timing, and failures.
- `previews/` and `rendered/`: genuine page renders for visual verification and OCR. Up to 24 selected pages are batch-rendered; longer inputs retain key structural pages, and current OCR renders are reused.

Runtime artifacts are not Skill resources and may include binary images. The submitted Skill itself contains UTF-8 text only.

## Method

1. **Early contract materialization.** The parser writes a valid partial result before PDF processing and checkpoints every extracted page. Contract lists, field dictionaries, JSON-schema `properties`, local `$ref`, and deterministic `allOf` wrappers are supported; present values receive type checks regardless of status.
2. **Line-aware block recovery.** PyMuPDF blocks that contain horizontally disjoint lines are split before layout ordering, preventing a source block from mixing a heading or one column with another column. Each piece retains `split_from`.
3. **Recursive XY ordering.** Horizontal bands and vertical gutters are selected only where no block crosses the proposed cut. Full-width elements therefore separate bands, while overlapping column regions are read left to right and top to bottom within each band.
4. **Running-matter separation.** Repetition across pages plus margin position identifies headers and footers; numeric page-number-only blocks must be in the bottom 8% unless repetition independently identifies running matter. Venue/copyright notices in the bottom margin and small footnote continuations are retained separately. Vertical margin identifiers are excluded from body order without deleting evidence.
5. **Structure recovery.** Adjacent same-size aligned title lines are joined with all source IDs retained. Numbered/common headings produce flat sections and an exact-parent `section_tree`; same-source split number/title pairs and typographically closed multiline Appendix headings are recovered, numeric table rows are excluded, and missing parents are warnings rather than fabricated nodes. Author-name lines are separated from affiliation/email lines, including grouped email addresses. Numbered references and author-year hanging-indent entries retain independent `parts`. Cross-page paragraph candidates are recorded but not automatically merged.
6. **Figure grouping.** Shared-caption image components form one logical figure. Caption-grounded vector figures require numeric ticks or compact short-label evidence without a same-column prose barrier. Figure text retains page/block/bbox locators but is excluded from narrative, section content, and running matter.
7. **Table representation.** Ruled tables are extracted as matrices, cell bounding boxes, grid-inferred span candidates, Markdown, and HTML. Borderless inference searches both above and below an explicit caption, bounded within the same column; in-text sentences such as “Table 2 shows …” are not captions. Above-caption grids preserve source columns unless repeated numeric anchors support reconstruction. Center-based token assignment retains alternative columns and explicit missing-cell records; ambiguous or unsupported multi-token mappings are rejected. Source-supported multi-value cells retain every token and position rather than being deduplicated. Below-caption center clustering remains quality-gated, and conservative `table_groups` never modify original page tables.
8. **Formula fidelity.** Raw Unicode, equation-number candidates, font names, flags, sizes, span boxes, and superscript markers are retained. A right-aligned number-only block is attached when geometry supports it. Short mathematical fragments are concatenated only on the same baseline within a display band, with all fragment IDs preserved. Math fonts alone do not create unnumbered formula candidates; LaTeX is not hallucinated.
9. **OCR degradation.** Pages with negligible text, or dominant image content plus a short text layer, are rendered. Tesseract or external OCR blocks receive page coordinates and confidence records. Missing OCR remains an explicit limitation; a blank page with no image is not sent to OCR.
10. **Measured diagnostics.** Character/block/table counts, elapsed time, reordered blocks, separated running matter, cell counts, and evidence-locator coverage describe what the pipeline did; they are not accuracy claims.

## Failure handling and limits

- Password-protected input is refused when no password is supplied. Credentials must not be invented or embedded.
- The Poppler fallback retains text and coordinates but has no equivalent font/table model; review those structures manually or with the declared tools.
- Borderless tables, irregular merged cells, floating side notes, unusual section numbering, and aggressively typeset formulas can require visual correction. Uncertain headers and spans remain explicitly uncertain.
- OCR confidence is not scientific correctness. Verify numbers, signs, Greek letters, subscripts, and superscripts against the rendered page.
- Figure images and formulas are structurally indexed, not semantically interpreted. No scientific fact is supplied from filename or domain labels.
- A `partial` extraction is not a completed answer. The Agent must populate the actual case contract or explain precisely why that is impossible.

## Self-check

Run the validator, then inspect every page used for a key answer. Confirm exact source quotes, column order, table cell membership, equation numbers, and running-matter separation. Repeat the command on the same input to check that artifact structure is stable; timestamps and elapsed time are expected to differ. Use a nearby non-trigger—editing an already supplied paragraph with no PDF—to confirm that this Skill is not selected unnecessarily.

During development, run `python "$SKILL_DIR/scripts/self_test.py"` for 19 synthetic regression groups. `docs/benchmark.md` preserves two revision8 Skill runs and two baseline runs, including earlier timeouts and one repeated-baseline budget overrun; revision9–11 deterministic and Agent checks are reported separately. These development resources must not be run during a scored case. Detailed design and boundaries are in `docs/methods.md` and `docs/limitations.md`; release checks are in `DEVELOPMENT.md`.

See `examples/example_input.md` and `examples/example_output.json` for a separate synthetic interface input/output pair, or `examples/minimal.md` for the compact version. `references/evidence-schema.md` defines fields and the OCR handoff. `docs/field-dictionary.md`, `docs/manual_audit.md`, `references/anchor-granularity.md`, and `references/untranslated-marks.md` define field semantics, visual review, minimal evidence anchors, and translation-preservation rules. `docs/score-review.md` records the verified 68.6667/72.0000/71.6667/72.6667/72.6667 Attempt comparison, accessible evidence limits, and the changes made in response.
