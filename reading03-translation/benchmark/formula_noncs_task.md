# 开发期公式与非 CS 对照任务（非平台正式案例）

将 `q-bio-0507035.pdf` 第 1–2 页从英文翻译为中文。论文属于 q-bio.CB 细胞行为与随机建模。覆盖标题、摘要、正文、图表题注、公式及编号；参考文献保留原文且不翻译。使用案例给定的共享锁定术语表。特别核对 PDF 第 2 页的独立编号公式 (1)、变量、上下标、比例关系和数值，不得根据常识补全抽取不清的公式；公式 (2)–(4) 不在本案例页码范围内，不得计入本案例证据。

输出 `result.json`，必须包含 `case_id`、全部 `output_contract` 字段、`status`、`status_reason`、`sources`、`uncertainty` 和 `change_records`。每个翻译段须含稳定 `seg_id`、页码、原文、译文和句级对应；`formulas` 数组必须保留真实公式定位。无法确定的内容须明确标注。

来源：Callaghan et al., *A stochastic model for wound healing*，arXiv:q-bio/0507035。仅用于开发期公式保护和非 CS 学科适配验证，不是平台固定案例或预制答案。
