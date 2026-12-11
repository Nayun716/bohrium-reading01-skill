---
name: evidence-aligned-literature-notes
description: Turn real scientific PDFs into Chinese, section-aligned, fielded, searchable notes with verifiable page/block anchors, explicit preconditions, limitations, terminology reconciliation, and deterministic verification. Use for literature summarization, paper cards, structured reading notes, or evidence-grounded research question answering from source documents. Do not trigger for prose-only editing, generic summarization without a source document, or full-document translation as the sole request.
---

# 证据对齐的文献总结与结构化笔记

目标是保留论文自身的章节与论证顺序，并让关键论断可回到原始证据。不要把全文压缩成不分章节的通用摘要。论文事实只来自实际输入；示例、配置和开发期 Benchmark 不是当前论文的答案。

## 不可违反的规则

- 先读真实 `/input/case.json`、`task.md`、论文和可用的 `environment/resources.yaml`。保留 `case_id` 与原始 `output_contract` 的每个字段；通用笔记字段不能替代题目字段。
- 在任何昂贵处理前写 `/app/output/result.json`。状态只能为 `success`、`partial`、`cannot_determine`、`refused`，并诚实记录 `status_reason`、`sources`、`uncertainty`、`change_records`。
- 脚本负责章节切分、块归属、锚点、预算、候选扫描、数字/单位/引用核验与合并。模型只负责章节摘要、论文卡片字段和知识点定义；不得让模型代替确定性校验。
- 非中文论文的笔记正文用中文，但保留章节原标题、原文术语和逐字 `quote`。`quote` 不得翻译或改写。
- 未报告、无法判断和材料冲突分别记录；不得猜表格单元格、公式 LaTeX、样本量、实验条件或局限。
- 在 600 秒停止所有新批次；到 660 秒必须合并、校验并保存最佳结果。宁可保留定位清楚的 `partial`，不得为 `success` 静默漏节。

## 1. 建立路径并运行同一解析层

`SKILL_DIR` 是本文件所在目录（评测安装为 `/skills/weekly-skill`）。默认 `CASE=/input/case.json`、`TASK_MD=/input/task.md`、`INPUT_ROOT=/input`、`OUTPUT=/app/output`、`WORK=/app/work`。其他环境按实际路径设置。

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK" --budget-seconds 300
```

该步生成 `result.json`、`document_*.json`、证据 JSONL、运行清单和真实 PNG 预览。若任务明确限定页码，加 `--pages 1-3,5`。双栏读取只使用 `ordered_block_ids`；`split_from` 是混合栏拆分线索。无边框表格候选必须在下一个编号标题、表题或“短加粗 run-in 标题 + 普通正文”前截止，数值表行不得充当标题边界；仍须用 PNG 核对表格下界。运行细节见 `references/evidence-schema.md`。

扫描页按原 Skill 的 OCR 交接处理：把实际 OCR 结果写到 `WORK/ocr/<document-stem>/page_NNNN.json`，再以相同命令加 `--ocr-dir "$WORK/ocr"` 重跑。OCR 不可用时保留渲染图并标明人工接管位置。加密且无合法密码时设为 `refused`，不得编造凭据。

## 2. 确定性准备、预算三角与批次

记录解析已耗时，以其作为 `--elapsed-before-notes-s`；若尚无同机实测速率，使用默认启发式值并保留 `projection_is_heuristic=true`。

```bash
python "$SKILL_DIR/scripts/notes_pipeline.py" prepare \
  --case "$CASE" --task "$TASK_MD" --output "$OUTPUT" --work "$WORK" \
  --budget-seconds 660 --elapsed-before-notes-s <actual_seconds> \
  --max-batch-chars 6000 --max-batches 30
```

读取 `OUTPUT/notes_prepare.json`、`OUTPUT/budget_plan.json` 和 `WORK/notes/batches/batch_*.json`。计划优先级为 `title/abstract/conclusion > methods > experiments/results > body > captions > tables > references/appendix`，实验一级标题的子节继承优先级，References 之后不再提升。每批 1–3 个章节、最多 6000 源字符；响应规划为 `源字符 × 1.25 + 2500`，按 13000 tokens 的内部阈值减批，为 16384 tokens 响应预留 3384 tokens。该系数由 R2 最大实测输出 4555/5105 tokens 校准，仍是启发式而非保证。最多 30 个摘要批次，至少保留 34 次请求用于字段、知识点、重试与收尾。

预算计划中的排除项不是已完成内容。首个不可承受的高优先级批次出现后停止选入后续低优先级批次，不得用 References/appendix 回填空余预算。若有排除批次，最终必须保持 `partial`，说明未覆盖章节和页范围。不要修改预算记录来掩盖超时。

完成前两个批次后，checkpoint 自动按已完成的 section occurrence 外推剩余耗时；返回 `replan_now` 或投影超过 600 秒时，以报告中的 `--observed-rate-s-per-section <实测值> --observed-rate-supplied` 重跑 prepare。脚本自动保存首轮计划为 `budget_plan_initial.json`，并按实测速率减少选入批次。只处理最新计划选中的批次；已有响应可复用，但取消选择的章节仍属未覆盖。

每完成一个批次都运行以下检查，并遵守返回的 `action`；不得只在全部批次结束后检查时间：

```bash
python "$SKILL_DIR/scripts/notes_pipeline.py" checkpoint --output "$OUTPUT" --work "$WORK"
```

prepare 首次写入 `notes_run.json`；checkpoint 用单调时钟和解析已耗时自动计算总耗时，忽略 Agent 另报的 `--elapsed-s`，并追加到 `checkpoints.jsonl`。`replan_now` 表示立即按实测速率重规划；`stop_and_merge` 表示不再发起任何新摘要请求；`merge_now` 表示直接进入 merge/verify。重规划、停止或合并导致的遗漏均保持 `partial`。checkpoint 不能中断已经发出的请求，也不能保证所有论文都在预算内；最终仍须记录真实墙钟时间，超时不得标为 `success`。

同时读取：

- `WORK/notes/section_order.json`：原文章节 ID、标题和顺序；
- `WORK/notes/anchors.json`：可解析的 L1 原始锚点；
- `WORK/notes/precondition_candidates.json`：范围、样本、条件、假设和对照候选，均为待审候选；
- `WORK/notes/knowledge_candidates.json`：缩写—全称候选，同样需核实；
- `WORK/notes/documents.json`：题名及文档级定位。

## 3. 生成章节响应（每批一次模型请求）

逐批读取批次 JSON，在同一 `section_id` 的多个 chunk 间合并理解，但每节只写一条笔记。将响应写到 `WORK/notes/responses/batch_NNN.json`，格式严格遵循批次中的 `response_schema`。

批次中的 `section_note_owner_batch_ids` 指定每节唯一的笔记所有者；只给 `section_ids_to_write` 写笔记。`evidence_only_section_ids` 仍需阅读和用于综合，但其响应中不得重复写该节；若本批没有所有章节，`section_notes` 应为空数组。写作前先读该节所有已选 chunk，不要等到 merge 再合并重复笔记。重规划后以最新批次的所有者标记为准。

每条 `section_notes` 必须包含：`section_id`、原文 `title`、`title_zh`、`purpose`、`method`、`result`、`conclusion`、`transition`、`anchors`。某节确实没有某类内容时留空并在笔记中说明，不得从其他论文补全。`transition` 只写原文可支持的论证承接，不得虚构作者意图。

锚点从批次的 `anchors` 复制，至少带 `anchor_id`、`artifact`、`level`。数值、单位、公式编号、引用标记、表格值和具体条件使用 L1，并把 `quote` 缩窄为支持该主张的逐字原文子串；普通方法或过程至少 L2。中文笔记必须保留源数值形式，例如 `10 million`、`2050`，不得只写成“一千万”“二〇五〇”而绕过逐字数值核验；未经核验不得添加换算值。数字与单位按源文字符序列核对：源文常把 `28.4` 与 `BLEU` 写成 `BLEU score of 28.4` 或跨行分隔，笔记写成相邻的“28.4 BLEU”可能无法接地；优先沿用源文语序，如“BLEU 分数为 28.4”。版本号、表号、模型编号和 `F1` 等也会触发 token 检查，保留时须给出包含该标识的 L1 引文。规则见 `references/anchor-granularity.md`。

失败的批次可重试，但计入 64 请求预算。不要把两个章节的 `section_id` 合并，也不要按通用“背景—方法—结果”模板重排原文。

## 4. 生成论文卡片和可检索知识点

在完成**全部已选章节响应**后，先运行一次 checkpoint；尚未到 `merge_now` 时，再运行一次 `precheck --stage responses`。该阶段只延后尚未生成的卡片/知识点错误，缺失批次或章节笔记仍是必须修复的当前错误。按 `repair_hints` 修正并复检后，再基于已核验章节、原文证据和候选写论文卡片。不要在每个批次后运行此预检，也不要让它触发重规划。

```bash
python "$SKILL_DIR/scripts/notes_pipeline.py" precheck \
  --case "$CASE" --output "$OUTPUT" --work "$WORK" --stage responses
```

论文卡片与知识点文件之间仍各运行一次 checkpoint，若返回 `merge_now` 则停止新增内容并保存当前最佳字段：

- `WORK/notes/paper_card.json`：`research_question`、`data`、`method`、`findings`、`limitations`、`preconditions` 六字段；结构见 `docs/field-dictionary.md` 与 `references/paper-card-template.json`。
- `WORK/notes/knowledge_points.json`：`items` 数组；每项含稳定 `id`、原文 `term`、`aliases`、`type`、`definition`、`anchors`。中文译名放 `aliases`，不要替换原文术语。逐一核对 `knowledge_candidates.json`：确认有效的缩写—全称对必须在同一条目内同时保留 `term/aliases`；剔除误检时说明理由，不得仅因候选未核实就忽略整组。
- 可选 `WORK/notes/conflicts.json`：材料内部冲突或同概念不一致定义，保留双方位置。

`preconditions` 必须说明结论或方法成立的范围、样本、条件、假设或对照，并用 `applies_to` 指向相应 `finding_id` 或方法名。每项 `type` 只能取 `scope`、`sample`、`condition`、`assumption`、`control`；内部 ID 只写入 `applies_to`，不要写进科学论断文本。逐一审阅候选块，优先把直接限定发现的候选转写为独立条件并关联发现；不能因为已有若干条目就停止审阅其余候选。候选扫描只是召回辅助，核实后才能写入，不能把未核实候选批量复制为事实。若某字段确属未报告，保留空 `items`，在 `paper_card.field_notes` 写明检索范围和“未报告”，不要为了非空而造条目。

## 5. 合并、独立复核与合同收尾

merge 前再运行 checkpoint；600 秒后不再发起扩展性视觉复核或新的非必要请求，优先保存已核实字段并完成合同收尾。

卡片、知识点和可选冲突文件写完后，再运行**一次**只读 `precheck --stage all`。两个阶段共用的装配和核验函数与 merge 相同，但不修改 `result.json` 或 `verification.json`。无错误就直接 merge；有错误时按 `repair_hints` 修正响应或字段文件后再预检。预检只允许出现在“全部章节完成后”和“最终字段完成后”两个边界，不要在章节批次之间运行，不要因预检重规划预算、扩展候选或打断章节写作。

```bash
python "$SKILL_DIR/scripts/notes_pipeline.py" precheck \
  --case "$CASE" --output "$OUTPUT" --work "$WORK" --stage all
```

merge 仍是最终权威核验。

```bash
python "$SKILL_DIR/scripts/notes_pipeline.py" checkpoint --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/notes_pipeline.py" merge \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/notes_pipeline.py" verify \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/validate_result.py" --case "$CASE" --result "$OUTPUT/result.json"
```

`merge` 生成 `notes.md`、`paper_card.json`、`knowledge_points.json`、`glossary.json`、`verification.json`、`manual_review.md` 和完整 `result.json`。它检查锚点解析、L1 引文逐字包含、数值/单位/引用标记、发现锚点等级、字段完备、批次与章节覆盖、术语重复及定义冲突。机器通过不代表语义准确，必须完成 `manual_review.md` 中与实际材料相关的检查。

打开涉及关键结论、双栏、表格、公式和 OCR 的 PNG 预览。发现错误时修正 Agent 响应或字段文件并重新 merge/verify；不得直接篡改验证报告。完成当前案例特定的其他 `output_contract` 字段后再次校验。若验证错误、预算排除、OCR 或其他不确定性仍存在，保持 `partial`；仅当实际完成且合同允许时改为 `success`。

## 异常处置

| 情况 | 处置 |
|---|---|
| 扫描件 | 使用声明的 OCR；不可用时保留 PNG、具体页码与接管位置，设为 `partial` |
| 加密/权限受限 | 无合法密码则 `refused`，说明障碍，不猜内容 |
| 双栏错序 | 按 `ordered_block_ids` 复核，检查 `split_from`，必要时看渲染页 |
| 图表或公式缺失 | 保留区域与题注，标 `cannot_determine`，不造单元格或 LaTeX |
| 超长文 | 按预算优先级收缩，报告排除章节和页范围，保持 `partial` |
| 非中文论文 | 中文笔记 + 原章节标题/原术语/原文引文 |
| 合同不明确 | 保留所有可发现字段，`partial` 并解释歧义 |
| 材料冲突 | 在 `conflicts` 记录双方锚点，不静默选择 |

## 开发期自查（不得在评分案例中运行）

```bash
python "$SKILL_DIR/scripts/self_test.py" --output "$SKILL_DIR/benchmark/self_test_results.json"
```

公开论文对照、指标边界和不利结果见 `docs/benchmark.md`。`benchmark/` 全部是开发期材料，不是平台固定案例、白板或预制答案。不要根据开发结果宣称平台得分。
