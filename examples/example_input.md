# 最小调用输入（合成示例，非正式案例）

`case.json`：

```json
{
  "case_id": "synthetic-interface-example",
  "pdf_path": "paper.pdf",
  "output_contract": {
    "title": {"type": "string"},
    "abstract": {"type": "string"},
    "tables": {"type": "array"}
  }
}
```

调用方须提供真实 `paper.pdf`。本示例不附带论文，也不含任何正式案例内容。

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case /input/case.json --task /input/task.md \
  --input-root /input --output /app/output --work /app/work
python "$SKILL_DIR/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json
```

对应的示意输出见 `example_output.json`。其中所有文本均为接口示例，不得复制为实际解析结果。
