# Evidence and output schema

The actual `output_contract` in `case.json` always takes precedence. The fields below are the runtime envelope, not a replacement for that contract.

## Result envelope

```json
{
  "case_id": "copied from case.json",
  "status": "success | partial | cannot_determine | refused",
  "status_reason": "actual completion state and remaining limits",
  "input": {"pdf_paths": [], "pages": 0, "has_text_layer": true, "encrypted": false, "scanned": false},
  "document": {},
  "sources": [],
  "uncertainty": [],
  "conflicts": [],
  "field_notes": {},
  "change_records": [],
  "metrics": {}
}
```

All original contract fields appear alongside these keys. Local `$ref` and deterministic `allOf` wrappers are resolved for field discovery and initialization; validation still uses the original contract and checks present non-null values even under `partial`. Use `partial` when deterministic extraction exists but requested fields or flagged evidence remain unresolved. Use `cannot_determine` when available material cannot support the requested result; use `refused` for a concrete barrier such as missing encryption credentials. A legitimate empty category needs a specific `field_notes` entry; an unexplained empty field cannot be marked successful. Explicitly named parsing fields may be auto-filled for review, but answers, translations, and scientific conclusions are never auto-filled.

## Block evidence

Each text, table, or image block has this basic identity:

```json
{
  "page": 3,
  "block_id": "p3_b007",
  "kind": "text",
  "bbox": [50.0, 120.0, 270.0, 180.0],
  "text": "original extracted text with retained line breaks",
  "source_tool": "pymupdf",
  "reading_order": 6,
  "column_path": "1"
}
```

Coordinates are PDF points with a top-left origin. `column_path` records recursive layout branches, not a semantic section. `split_from` identifies the original mixed-column block. `orientation` preserves horizontal/vertical line direction; vertical margin identifiers are excluded from body order but retained in `margin_notes`. Source locators accept `source_path`, `path`, or `path_pattern` in addition to page/block/artifact fields. `original_block_index` identifies content-stream order where available. OCR blocks additionally retain `bbox_pixels` and optional `confidence`. If an OCR block has no bbox, it is appended in source order with an explicit `order_warning` and an uncertainty entry; no coordinate is invented.

A claim-level source should be narrower than a whole page whenever possible:

```json
{
  "claim": "the exact result field or answer proposition",
  "page": 3,
  "block_id": "p3_b007",
  "bbox": [50.0, 120.0, 270.0, 180.0],
  "source_tool": "pymupdf",
  "quote": "exact supporting text"
}
```

For a table cell, add `table_id`, `row`, and `col`; for a figure or formula, add the corresponding element identifier. If extraction methods disagree, add both readings to `conflicts` with their locations and do not choose without evidence.

## Document structure and continuation

`title_block_ids` lists every adjacent block contributing to a multi-line title; each receives its own claim source. Flat `sections` retain `section_id`, `number`, `parent_section_id`, `children`, page and source block. A same-source split number/title pair contributes both IDs to one numbered heading. Multiline quoted Appendix headings retain every matched line through the closing quote. Nested `section_tree` contains only detected nodes with exact numeric parents; `hierarchy_warnings` records an absent parent without inventing one.

References contain `block_ids` and `parts`. Every part has its own `page`, `block_id`, `bbox`, `text`, and `source_tool`; `continued` and `assembly_note` describe deterministic assembly. Numbered entries use explicit markers of one to three digits. Unnumbered author-year entries use per-column hanging indentation, so a four-digit year at the start of a continuation is not an index.

`continuations` are cross-page paragraph candidates in document reading order, with `relation: candidate_only`; they are not auto-merged. Right-column to next-left-column transitions are permitted. Captions, formulas, and references cannot serve as body continuation endpoints.

## Figures

Each logical figure contains `figure_id`, `page`, `block_id`, `bbox`, `caption`, `caption_block_id`, `component_block_ids`, `text_block_ids`, `component_count`, and `source_tool`. `component_count: 0` with `vector: true` denotes a caption-grounded vector/text figure; `detection` records numeric-tick or short-label evidence. Every internal text block remains in the full page payload with its own page, block ID, bbox, source tool, and `figure_id`. These IDs are omitted from narrative `ordered_block_ids`, section body content, footnotes, and margin notes; the caption remains in reading order but outside section body content. Grouping and caption verification remain visual-review candidates and do not imply scientific interpretation.

## Tables

Each table contains `table_id`, `page`, `bbox`, `n_rows`, `n_cols`, `header_rows`, `matrix`, `cells`, `spans`, `markdown`, `html`, and `source_tool`. Text-alignment candidates also retain `caption_relation` (`above` or `below`) and `caption_text`. This field records the table's position relative to the caption: `below` means the caption precedes the table. Matrix row and column indices are zero-based in `cells`. A cell with `covered: true` belongs to a detected merged region. Center-clustered borderless cells additionally carry `source_block_ids`; their table bbox covers all contributing source blocks. Span records inferred from a cell bbox covering global grid intervals carry a verification note. Rejected candidates restore original text blocks and emit a reason in the review packet. `table_groups` contains conservative cross-page groups with member table IDs and a derived matrix; the original per-page tables are unchanged. `header_rows: null` means the semantic header depth was not established. Markdown's mandatory first-row header is presentational only.

`pymupdf-word-numeric-grid` is used only when repeated numeric anchors imply a different, sufficiently supported column structure. Numeric words are assigned by center distance; an ambiguous data token rejects reconstruction. Each cell's `numeric_tokens` records the original token text, bbox, source block IDs, assigned column, and up to two `column_candidates`. `numeric_row_gaps` lists missing columns without shifting later values or inventing a number. Multiple numeric tokens in one derived cell ordinarily reject reconstruction. The sole exception is `numeric_multi_value_cells`: every token must have a distinct source position and occur in order in the same original cell's text. Such a cell has `value_kind: multi_value`, `value_status: source_preserved`, `source_cell`, and all token candidates; it is not a scalar and must not be deduplicated. Two-group header spans are geometric candidates and require visual verification. `header_recovery` records a `System/Dev/Test` line recovered immediately above the crop, including `missing_groups` and `fragment_groups`; unavailable labels remain absent rather than being inferred. `kind: single_group` records one `Dev/Test/Validation Set` label whose span was selected from existing column centers. Recovered span origins carry source bboxes and block IDs, and all pre-existing cell/span/numeric-gap row indices advance by one. Left-edge repair requires the expanded source line to prove both the leading-token suffix relation and identical remaining text.

## Formulas

Formula candidates contain `formula_id`, optional `number` and `number_block_id`, `page`, `block_id`, `bbox`, raw `text`, `spans`, `source_tool`, and `latex`. A `formula_number` block remains separately indexed with `attached_to` but does not act as a separate column during ordering. Same-baseline display clusters retain every source ID in `fragment_block_ids`; text is concatenated without adding characters. Span `script` is `superscript`, `subscript`, `baseline`, or `unknown`, using font flags and baseline geometry; `baseline_offset` is retained when available. Multi-line displays may additionally use `display_group_id`, `display_group_block_ids`, and `fragment_index` after visual review. `latex: null` is intentional unless a reliable conversion has been independently verified and is not itself an unresolved error for a raw-formula contract.

## Review packet

`document_<name>.review.json` uses `pdf-evidence-review/v2`: section summaries and content counts, table matrices/spans/gaps, reference previews with exact-text character counts and part locators, formula raw text/number links, logical figures, running matter, actionable uncertainties, benign rejected-candidate diagnostics, and existing preview paths. Exact reference text, formula spans, ordered IDs, and table cells stay in the full document for targeted checks. Its `.review.md` companion is a targeted checklist. These are review views, not a second source of truth; corrections must remain synchronized with `result.json` and the full document artifact.

## External OCR handoff

Save `page_NNNN.json` under `<ocr-dir>/<document-stem>/`, using the exact stem shown in `run_manifest.json`/the generated artifact name (including a collision hash when present). For a single document, `<ocr-dir>/page_NNNN.json` is also accepted; flat files are ignored for multi-document inputs.

```json
{
  "blocks": [
    {"text": "OCR text exactly as recognized", "bbox": [110, 200, 900, 260], "confidence": 91.5}
  ]
}
```

`bbox` in this handoff is `[left, top, right, bottom]` in pixels of the corresponding rendered PNG. The extractor converts it to PDF points and retains both. Omit bbox when unavailable rather than inventing one. Confidence is the OCR engine's mean word confidence on its native 0–100 scale when available.

## Change and uncertainty records

A change record has `step`, `detail`, and an actual UTC `time`. An uncertainty has `what` and `why`, plus `page`, `block_id`, `image`, or another locator when applicable. Record only actions that occurred and uncertainties with a concrete basis.
