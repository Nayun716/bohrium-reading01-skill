# 分级锚点格式与强制规则

## 锚点身份

稳定 `anchor_id` 使用 `p{页}_s{章节}_b{块}`，例如 `p7_s4_b023`。多文档输入必须同时保留 `artifact`；相同 `anchor_id` 在不同文档中不能互相替代。`section_id` 和 `block_id` 来自本次实际解析，页码从 1 开始。

| 级别 | 必填内容 | 适用主张 |
|---|---|---|
| L1 | `anchor_id`、`artifact`、`page`、`section_id`、`block_id`、`bbox`、逐字 `quote`；表格可再加 `table_id/row/col` | 数值、单位、公式、引用标记、具体条件、表格单元格、关键结果 |
| L2 | `anchor_id`、`artifact`、`page`、`section_id`、`block_id` | 方法描述、过程、局限、非数值性结论 |
| L3 | `anchor_id`、`artifact`、`page`、`section_id` | 背景、动机、相关工作、章节主旨；不得承载数值主张 |

L1 的 `quote` 必须是证据索引中该块的逐字子串。非中文论文不得把译文放进 `quote`。中文笔记中的数值主张保留源数字与量级形式（如 `10 million`、`2050`），使数字可逐字回查；只写中文数字会触发核验错误。`bbox` 使用 PDF 点坐标、左上角原点；OCR 交接的像素框由解析器转换，不得自行估造。

## 机器校验

`notes_pipeline.py` 对每个科学文本字段执行：

1. 锚点必须在 `anchors.json` 中唯一解析；多文档下 `artifact` 用于消歧。
2. 含数字、单位、公式编号、图表号或引用标记的主张必须至少有一个 L1 锚点。
3. `findings` 必须至少达到 L2。
4. L1 必须有非空 `bbox` 和 `quote`，且引文是指定源块的逐字子串。
5. 笔记侧数字、数字+单位、公式编号和引用标记必须出现在对应 L1 引文中；内部 `id` 和 `applies_to` 不作为科学数值。
6. 所有关键字段必须有锚点；确属未报告的空字段需显式 `field_notes` 并人工确认。
7. 原文可见但未生成锚点属于解析覆盖缺陷，不得写成“论文未报告”。先核对 `ordered_block_ids`、`kind=table_cell_text`、`superseded_by` 和表格 bbox，再修复解析或保留明确的 `partial`。
8. `precheck --stage responses` 在每批响应后执行同一套核验，但延后卡片、知识点及尚未写作批次的错误；`precheck --stage all` 在收尾执行完整检查。它只读、不写 `result.json` 或 `verification.json`；merge 仍是最终权威核验。

候选切句会把 PDF 硬换行折回同一句，并避免在小数点、章节号和 `et al.` 等缩写后断开；候选文本通过偏移映射还原为原文子串。它只用于召回，不能代替人工确认条件的语义归属。

这些检查验证定位与 token 依据，不证明释义的语义正确性。语义忠实度、跨句推理、图表视觉内容和章节承接仍需人工或独立模型复核。
