# Minimal synthetic interface example

**This is an illustrative synthetic example, not a formal competition case, answer, benchmark, or test score.**

Input `/input/case.json`:

```json
{
  "case_id": "synthetic-demo",
  "pdf_path": "paper.pdf",
  "output_contract": {
    "answer": {"type": "string"},
    "sources": {"type": "array"},
    "uncertainty": {"type": "array"},
    "change_records": {"type": "array"}
  }
}
```

The real `paper.pdf` must be present under `/input`; the example does not bundle a paper or prepared answer.

Invocation:

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case /input/case.json --task /input/task.md \
  --input-root /input --output /app/output --work /app/work
python "$SKILL_DIR/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json
```

Illustrative output skeleton after the Agent has reviewed the actual extracted evidence:

```json
{
  "case_id": "synthetic-demo",
  "answer": "示例：此处填写由真实 PDF 证据支持的答案；若材料未报告，应明确写未报告。",
  "status": "partial",
  "status_reason": "示例：确定性解析已完成，指定表格的合并单元格仍须视觉复核。",
  "sources": [
    {
      "claim": "answer",
      "page": 1,
      "block_id": "p1_b004",
      "bbox": [50.0, 170.0, 500.0, 190.0],
      "source_tool": "pymupdf",
      "quote": "示例引文，不代表任何正式案例原文"
    }
  ],
  "uncertainty": [
    {"what": "示例表格", "why": "合并单元格归属尚未确认", "page": 2}
  ],
  "change_records": [
    {"step": "agent_review", "detail": "示例：核对了第一页正文与渲染预览。", "time": "<实际 UTC 时间>"}
  ]
}
```

A real successful run must not contain these illustrative placeholders. It must preserve every actual contract field, use genuine source text and timestamps, and pass `validate_result.py`.
