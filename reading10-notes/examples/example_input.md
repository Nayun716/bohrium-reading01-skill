# 示意输入（合成，非正式案例）

```json
{
  "case_id": "illustrative-synthetic-001",
  "pdf_path": "synthetic.pdf",
  "output_contract": {
    "section_notes": {"type": "array"},
    "paper_card": {"type": "object"},
    "knowledge_points": {"type": "array"}
  }
}
```

任务：按论文原有章节输出中文结构化笔记，保留研究问题、数据、方法条件、发现、局限和前提条件；数值主张使用带逐字原文的 L1 锚点。

调用：先运行 `pdf_evidence.py`，再运行 `notes_pipeline.py prepare --budget-seconds 660 --max-batches 30 --max-batch-chars 6000`；Agent 按 `work/notes/batches/` 写响应和卡片。同一节跨批次时只给 `section_ids_to_write` 写笔记，`evidence_only_section_ids` 仍须阅读但不重复输出。每批后运行 `notes_pipeline.py checkpoint --output <OUTPUT> --work <WORK>`；全部章节完成后运行一次 `precheck --stage responses`，再写卡片和知识点，最后运行一次 `precheck --stage all`。修正所列错误后运行 `merge`、`verify` 与 `validate_result.py`。不要在章节批次之间预检。预算不足时依次保留摘要/结论、方法、实验结果，再考虑普通正文；排除内容必须标为 `partial`。
