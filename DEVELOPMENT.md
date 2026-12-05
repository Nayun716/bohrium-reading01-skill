# Development and release checks

This file concerns the public/synthetic development workflow only. It contains no formal competition case, prepared official answer, or platform hidden-test output.

## Reproducible checks

```bash
python -B scripts/self_test.py --output benchmark/self_test_results.json
python -B scripts/validate_result.py --case <case.json> --result <result.json> --report <validation.json>
```

The current recorded suite has 14 passing tests. It covers contract notation and local `$ref`, nested/item types, reading order, running matter, ruled tables, formula attachment, OCR handoff, multi-PDF isolation, encryption refusal, Poppler page selection, dotted filenames, cross-column guards, metric guards, deadlines, and missing documents. It generates synthetic PDFs in a temporary directory and makes no model calls.

The public-paper comparison is documented in `docs/benchmark.md`. `scripts/evaluate_benchmark.py` reconstructs the size-compliant Skill output from its four components, computes common metrics from actual outputs, and optionally reads a user-supplied session database for runtime. It does not access the network.

## Evidence handling

- Keep development PDFs outside the Skill package; verify the SHA-256 in `benchmark/source.json`.
- Preserve adverse results. The first Skill comparison exceeded 900 seconds; the final recorded run finished within budget but remained slower than baseline.
- Do not describe the public-paper comparison as a platform result or use it to infer hidden-case improvement.
- The final deterministic fixes after the Agent comparison were checked by the synthetic suite and a direct public-PDF smoke test. That smoke test remains `partial`; no new Agent quality/runtime gain is claimed.
- If a large raw JSON output is retained, split it only at explicit JSON boundaries, record component hashes, and verify recursive value equality after reconstruction. Every UTF-8 resource must remain below 500 KB and the total below 2 MB.

## Release checklist

1. Run the 14 synthetic tests and compile all Python sources without creating `__pycache__` files.
2. Run the public evaluator and confirm that documentation matches the regenerated metrics.
3. Validate the final public Skill output; a reviewed empty field must have `field_notes`.
4. Check frontmatter, UTF-8 decoding, JSON parsing, file count, individual/total size, symlinks, and `GITHUB_URL.txt`.
5. Reconstruct the split Skill result and compare it with the preserved original output.
6. Confirm that no credential, formal case, prepared official answer, binary fixture, or local-only runtime image is included.
7. Push the visible working copy, then use the official CLI with the actual model and harness metadata.

## Maintenance boundary

The main parser remains a single-file entry to minimize scoring-image import and packaging risk. Splitting layout/table/formula/OCR modules is optional future maintenance, not a completed claim. Any such refactor must preserve the current regression behavior and the public evaluator's ability to reconstruct the packaged evidence.
