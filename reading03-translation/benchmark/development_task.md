# 开发期自对照任务（非平台正式案例）

将 `1706.03762.pdf` 第 1–3 页从英文翻译为中文。覆盖正文、标题、摘要、图表题注、公式与编号；参考文献保留原文且不翻译。使用 `case.json` 中给定的锁定术语表。输出 `result.json`，必须包含 `case_id`、全部 `output_contract` 字段、`status`、`status_reason`、`sources`、`uncertainty` 和 `change_records`。每个翻译段须含稳定 `seg_id`、页码、原文、译文和句级对应；数字、单位、公式编号和引用标记须保留。无法确定的内容须明确标注。

来源：Vaswani et al., *Attention Is All You Need*, arXiv:1706.03762。仅用于开发期可复现自对照，不是平台固定案例或预制答案。
