# 最小调用示例（合成数据，非正式案例）

## 输入

`case.json`：

```json
{
  "case_id": "synthetic-demo-001",
  "translation": {"source_lang": "en", "target_lang": "zh", "pages": "1", "include_references": false},
  "locked_glossary": [{"term_id": "t001", "source": "photocatalyst", "target": "光催化剂"}],
  "output_contract": {"properties": {"segments": {"type": "array"}, "glossary": {"type": "array"}, "verification": {"type": "object"}}}
}
```

源块（不是正式论文内容）：

```text
block_id: p1_b001
page: 1
The photocatalyst retains 92% activity after 3 cycles [1].
```

## 调用

对真实 PDF 先运行 `pdf_evidence.py`，随后：

```bash
python "$SKILL_DIR/scripts/translation_pipeline.py" prepare --case case.json --extracted-dir output --output output --work work
# Agent 审核 work/translation/glossary_candidates.json，保存 glossary_locked.json
python "$SKILL_DIR/scripts/translation_pipeline.py" plan --work work --output output --batch-size 21 --max-batch-chars 8000 --seconds-per-batch 133.6 --budget-seconds 840
# Agent 翻译 work/translation/batches/batch_001.json 并保存对应 translation.json
python "$SKILL_DIR/scripts/translation_pipeline.py" merge --case case.json --output output --work work
python "$SKILL_DIR/scripts/validate_result.py" --case case.json --result output/result.json
```

`example_output.json` 展示接口形状，明确标为合成示例。它不包含任何平台固定案例答案，也不能作为运行证据。
