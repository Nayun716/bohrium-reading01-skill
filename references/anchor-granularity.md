# 证据锚点粒度

每个关键结论或提取值使用能支持它的最小原文单位。页级来源可用于声明“某页已处理”，不能替代表格单元格、公式编号或作者角色的具体锚点。

## 通用对象

```json
{
  "claim": "sections",
  "page": 2,
  "block_id": "p2_b004",
  "bbox": [50.0, 100.0, 200.0, 112.0],
  "source_tool": "pymupdf",
  "quote": "2 Methods",
  "artifact": "document_example.json"
}
```

上述字段和值仅说明接口。实际 quote 必须逐字来自当前材料；页码是一基 PDF 页码，bbox 使用 PDF 点、原点位于页面左上。缺失坐标时保留 `null` 或省略并记录原因，不构造覆盖全页的假精确框。

## 结构元素

- **题名、章节、段落**：引用题名块、标题块或最小完整正文块。跨块句子可列出所有相关块，不把整页作为 quote。
- **作者、单位、邮箱**：引用实际角色所在块。一个混合块支持多个角色时，各来源可共享 `block_id`，但 quote 只取对应行。
- **摘要**：引用摘要正文块；作者脚注、会议页脚和关键词各有自己的类别与锚点。
- **表格**：来源使用 `table_id` 作为 `block_id`，并保留页码、bbox、题注。单元格内部再以 `row`、`col`、`source_block_ids` 定位；跨页续表不得在无证据时合并。
- **公式**：`block_id` 指主公式块，`fragment_block_ids` 指所有原始片段，`number_block_id` 指独立编号块。quote 是原始 Unicode 串联结果，不是推测的 LaTeX。
- **图区**：使用图像块 ID 与图区 bbox；题注另有 `caption_block_id`。图题关联只是结构证据，不是图内科学结论。
- **页眉页脚、脚注、边注**：分别使用 `headers_footers`、`footnotes`、`margin_notes` 中的原块；从正文排除不等于删除证据。
- **OCR**：`source_tool` 标明实际 OCR 来源；像素框先按真实 PNG 尺寸转换为 PDF 点。无 bbox 的 OCR 块保持原顺序并产生定位警告。

## 审核与冲突

来源记录支持“何处读到”，不证明解释一定正确。无法读出的字符、OCR 与文字层冲突、材料之间的不一致应进入 `uncertainty` 或 `conflicts`。修正解析结构时保留原块 ID，并在 `change_records` 写明修正依据；不得通过改写 quote 消除冲突。
