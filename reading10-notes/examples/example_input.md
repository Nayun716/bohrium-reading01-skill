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

调用：先运行 `pdf_evidence.py`，再运行 `notes_pipeline.py prepare --budget-seconds 660 --max-batches 30 --max-batch-chars 6000`；Agent 按 `work/notes/batches/` 写响应和卡片，每批后运行 `notes_pipeline.py checkpoint --output <OUTPUT> --work <WORK>`，并运行 `precheck --stage responses` 提前修正引文/数字错误。卡片与知识点写完后运行 `precheck --stage all`，最后运行 `merge`、`verify` 与 `validate_result.py`。完成度按所选批次的唯一章节并集计算，跨批拆分的同一节只写一条笔记。预算不足时依次保留摘要/结论、方法、实验结果，再考虑普通正文；排除内容必须标为 `partial`。
