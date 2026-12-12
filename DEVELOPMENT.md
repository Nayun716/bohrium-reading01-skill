# Development and release checks

This file concerns the public/synthetic development workflow only. It contains no formal competition case, prepared official answer, or platform hidden-test output.

## Reproducible checks

```bash
python -B scripts/self_test.py --output benchmark/self_test_results.json
python -B scripts/validate_result.py --case <case.json> --result <result.json> --report <validation.json>
```

The current recorded suite has 19 passing regression groups. It covers contract notation, local `$ref`/`allOf`, status-independent types, runtime-record validation, section trees, hanging-indent and numbered references, multi-line titles, above/below-caption tables, numeric-anchor grids, empty-row/column pruning, explicit missing cells, source-supported multi-value cells, duplicate-token and ambiguous-grid rejection, cropped/partial and single-group header recovery, shared-caption and vector figure grouping, figure-text exclusion, split numbered and closed multiline Appendix headings, left-edge suffix repair, cross-page table groups, formula geometry, reading order, running matter, OCR handoff, multi-PDF isolation, encryption refusal, Poppler selection, dotted filenames, metric guards, deadlines, and missing documents. It generates synthetic PDFs in a temporary directory and makes no model calls.

The public-paper comparison is documented in `docs/benchmark.md`. `scripts/evaluate_benchmark.py` reconstructs the size-compliant Skill output from its four components, computes common metrics from actual outputs, and optionally reads a user-supplied session database for runtime. It does not access the network.

## Evidence handling

- Keep development PDFs outside the Skill package; verify the SHA-256 in `benchmark/source.json`.
- Preserve adverse results. The first Skill comparison exceeded 900 seconds; the 72-point version remained slower than its baseline. In the repeated final comparison, the second baseline exceeded 900 seconds; both final Skill runs completed within budget.
- Do not describe the public-paper comparison as a platform result or use it to infer hidden-case improvement.
- The direct deterministic public-PDF output remains `partial`. Two independent revision8 Skill runs both reached reviewed `success`; their core structures are value-equal, with actual runtimes and metric reports in `benchmark/repeat_metrics.json`. Revision9 Agent evidence is separate in `metrics_agent_revision9.json` and `revision9_provenance.json`; its release run reached reviewed `success` in 382.756 seconds. Revision10 deterministic table checks and both independent BERT Agent trials are recorded in `revision10_provenance.json`; both trials remained `partial` and exceeded their internal review deadlines. Attempt 155977 scored revision10 at 72.6667, identical to revision9. Revision11 figure/heading/review-packet checks and two reviewed `success` Agent trials are recorded in `revision11_provenance.json`; their elapsed times were 644.3 and 658.615 seconds, with the final validation at 617.7 seconds. No revision11 platform score is claimed.
- If a large raw JSON output is retained, split it only at explicit JSON boundaries, record component hashes, and verify recursive value equality after reconstruction. Every UTF-8 resource must remain below 500 KB and the total below 2 MB.

## Release checklist

1. Run the 19 synthetic regression groups and compile all Python sources without creating `__pycache__` files.
2. Run the public evaluator and confirm that documentation matches the regenerated metrics.
3. Validate the final public Skill output; a reviewed empty field must have `field_notes`.
4. Check frontmatter, UTF-8 decoding, JSON parsing, file count, individual/total size, symlinks, and `GITHUB_URL.txt`.
5. Reconstruct the split Skill result and compare it with the preserved original output.
6. Confirm that no credential, formal case, prepared official answer, binary fixture, or local-only runtime image is included.
7. Push the visible working copy, then use the official CLI with the actual model and harness metadata.

## Maintenance boundary

The main parser remains a single-file entry to minimize scoring-image import and packaging risk. Splitting layout/table/formula/OCR modules is optional future maintenance, not a completed claim. Any such refactor must preserve the current regression behavior and the public evaluator's ability to reconstruct the packaged evidence.
