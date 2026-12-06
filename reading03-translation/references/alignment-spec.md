# 段号与对齐约定

## 稳定段号

PDF 证据抽取器先按 `ordered_block_ids` 确定阅读顺序。翻译段号由页码和原始块号构成：

- 单段块：`p003_b004` 表示第 3 页的源块 `p3_b004`；
- 长块拆分：`p003_b004_x01`、`p003_b004_x02`，并保留 `split_from`；
- 原始 `block_id`、`bbox`、`section_id`、`page` 和 `source_artifact` 均保留，段号不是唯一证据。

源文本 `raw_source_text` 保留抽取原文；`source_text` 仅进行换行空白规范化和可说明的行末断词连接。长块按英文句界确定性拆分，超过句界限制时按最近空格拆分。段号在相同抽取结果和参数下稳定。

## 跨页与跨栏

跨栏顺序由证据抽取器的布局排序决定。跨页接续保存在 `document.continuation_candidates`，当前流程不自动合并，因为无语末标点并不足以证明同段。Agent 应检查页面预览；未确认时分别翻译并保留候选关系，避免错位或重复。

## 段级与句级对齐

每个译文段与源段通过 `seg_id` 一一对应。模型另返回：

```json
{"src": "Protected source sentence {{P000001}}.", "tgt": "含 {{P000001}} 的译句。"}
```

合并时，`src` 中的占位符回填为原始源文本，`tgt` 中回填锁定术语或原始敏感标记。只有全部源句占位符通过检查且连接后的源句覆盖 `source_text`，`alignment_status` 才为 `source_coverage_verified`。该状态只证明源句覆盖和标记一致，不证明句级语义等价。

缺少句级对齐或覆盖失败时，保留段级对齐并标为 `segment_only_fallback`，加入人工复核；不得伪造逐句对应。`bilingual.md` 同时给出段号、页码、块号、原文、译文、译法说明和可用句级表。

## 批次边界与预算

默认每批最多 21 段、8000 个保护后源字符。批次只限制模型调用的运输边界，不改变稳定段号或跨页候选关系。时间投影为 `elapsed_before_translation_s + 133.6 × planned_batches`；字符与 token 估算依据见 `docs/methods.md` 和 `benchmark/response_budget.json`。预算排除段仍保留原段号、源文和未译标记，不得以批次收缩为由重排或删除段号。
