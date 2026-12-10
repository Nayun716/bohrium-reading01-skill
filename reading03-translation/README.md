# Verifiable Literature Translation Skill

一个可被 Agent 调用的科研文献翻译工作流：以真实 PDF/文本为证据，输出术语锁定、段落级双语对照、句级源覆盖检查和确定性核验报告。模型仅承担候选术语定名、分批翻译和案例特定问答；原文定位、段号、占位保护、术语回填及机械核验由脚本完成。

**`benchmark/` 全部为开发期公开论文 arXiv:1706.03762 与 arXiv:q-bio/0507035 的自对照产物，非平台固定案例、非预制答案、非平台评测结果。**

## 依赖与来源

- Python 3.10+；翻译编排、合同处理和验证仅使用标准库。
- 首选 PDF 抽取器：PyMuPDF 1.24+；本工作副本实测为 Python 3.12.10、PyMuPDF 1.28.2。
- 降级抽取：Poppler `pdftotext -bbox-layout`；实测版本 26.02.0。`pdftoppm` 用于页面渲染。
- 可选 OCR：平台声明的 OCR 工具或 Tesseract。当前开发机未安装 Tesseract，因此没有宣称完成本机 OCR 测试。
- 脚本不访问网络、不需要 API Token、不读取作者个人文件。模型请求由调用 Agent 完成，脚本本身不内置模型服务。

`pdf_evidence.py`、`case_io.py` 和基础合同验证器复用自已公开的 `scientific-pdf-evidence` 作品：<https://github.com/Nayun716/bohrium-reading01-skill>。本题复制了实际代码，不依赖原目录。`case_io.py` 允许有范围依据的 `references=[]`（`include_references=false`），以及实际无内容时的 `captions=[]`、`formulas=[]`、`manual_review_list=[]`；`segments`、`verification` 等核心空合同字段仍报错。新增部分是 `translation_pipeline.py`、`rules.json`、术语/对齐/标记规范与翻译测试；原抽取器的布局排序、证据索引、表格/公式和 OCR 降级逻辑保持不变。

如运行环境允许在开发阶段安装依赖，可执行 `python -m pip install "pymupdf>=1.24"`。评分运行中不自动安装包；先检查 `environment/resources.yaml`，缺失工具时走文档化降级并记录真实状态。

## 输入

1. `case.json`：含 `case_id`、原始 `output_contract`，以及可选的 `translation` 和 `locked_glossary`。
2. 实际 `task.md`：规定语向、页码范围、图表和参考文献处理方式，以及任何额外问答字段。
3. 源 PDF 或文本。PDF 使用实际文件，不假设存在预提取答案层。

`translation` 示例字段：`source_lang`、`target_lang`、`pages`、`include_captions`、`include_references`。页段支持 `1-3,7`。合同可以是 JSON Schema `properties`、字段字典或字段列表；输出不得丢弃未知合同字段。

## 完整调用

以下 Linux 路径对应竞赛运行时；其他环境替换为实际显式路径。

```bash
export SKILL_DIR=/skills/weekly-skill
export CASE=/input/case.json
export TASK_MD=/input/task.md
export INPUT_ROOT=/input
export OUTPUT=/app/output
export WORK=/app/work

# 1. 证据抽取；会先写诚实 partial result.json
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK" --budget-seconds 240

# 2. 翻译范围、稳定段号、候选术语
python "$SKILL_DIR/scripts/translation_pipeline.py" prepare \
  --case "$CASE" --task "$TASK_MD" --extracted-dir "$OUTPUT" \
  --output "$OUTPUT" --work "$WORK"

# 3. Agent 审核 candidates，保存为 glossary_locked.json，再规划批次
python "$SKILL_DIR/scripts/translation_pipeline.py" plan \
  --work "$WORK" --output "$OUTPUT" --batch-size 21 \
  --max-batch-chars 8000 --seconds-per-batch 133.6 --budget-seconds 840 --max-batches 55

# 4. Agent 将 batches/batch_NNN.json 各翻译一次，写入
#    WORK/translation/translations/batch_NNN.translation.json

# 5. 合并、回填、核验、渲染
python "$SKILL_DIR/scripts/translation_pipeline.py" merge \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/translation_pipeline.py" verify \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"
python "$SKILL_DIR/scripts/validate_result.py" \
  --case "$CASE" --result "$OUTPUT/result.json"
```

所有资源都从 `SKILL_DIR` 解析，不能假定调用者当前目录。评分预算为 64 次模型请求、900 秒、单次响应 16384 tokens；翻译批次上限 55，默认每批最多 21 段、8000 个保护后源字符。该配置由真实 outputTokens 上包络加 25% 余量估算，给双语重复源句和推理留出响应空间。`plan` 按 `抽取前耗时 + 133.6 秒 × 实际计划批数` 投影，默认内部上限 840 秒；投影超限会按“标题/摘要/结论 → 正文 → 图注 → 表格 → 参考文献”的保留优先级收缩，并在 `budget_plan.json`、`status_reason` 和 `uncertainty` 中记录未覆盖范围。所有被排除段仍以未译标记进入最终结果，状态只能是 `partial`，不会因追求 `success` 而静默漏段。

## OCR 交接

`run_manifest.json` 和 `uncertainty` 标出需 OCR 的页面。优先使用平台 OCR；也可使用 Tesseract。把每页结果保存为 `WORK/ocr/<document>/page_NNNN.json`：

```json
{"blocks": [{"text": "OCR 原文", "bbox": [0, 0, 100, 30], "confidence": 0.93}]}
```

坐标为渲染 PNG 的像素坐标，原点在左上。随后对 `pdf_evidence.py` 增加 `--ocr-dir "$WORK/ocr"` 重新抽取。OCR 不可用或置信度低时保留页面预览、定位并标记，不按上下文猜写。

## 输出

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、全部合同字段、运行状态、双语段、术语、图表/公式/参考文献、证据、核验、人工复核、变更与实测指标。 |
| `bilingual.md` | 可编辑的段级原文/译文对照，含页码、块号、译法说明和可用句级表。 |
| `glossary.json` | 候选与锁定术语、首次位置、频次和审核状态。 |
| `verification.json` | 段数、占位符、术语、数字单位、公式/图表编号、引用、否定限定和句级源覆盖的真实计数。 |
| `manual_review.md` | 需人工确认的段落、页码和具体原因。 |
| `run_manifest.json` 与证据索引 | 抽取工具实测版本、文档状态、页/块定位；工具与 PDF 路径采用可移植名称，不记录本机用户目录。 |

`model_requests` 只来自 Agent 实际写入的 `WORK/model_usage.json`，未知时为 `null`。`metrics` 还记录源段/已译/未译计数、未译原因、术语检查与违例、数字和引用检查/保留、复核项数及从抽取起点计算的 `elapsed_s`。`merge_elapsed_s` 仅测量合并阶段，所有计数来自当前运行。

## 自查与最小示例

```bash
python "$SKILL_DIR/scripts/self_test.py"
python "$SKILL_DIR/scripts/translation_pipeline.py" render --output "$OUTPUT"
```

15 项合成测试覆盖术语/数字/引用回填、占位符篡改拒绝、重复段号拒绝、否定限定复核、批次上下文、按批次时间投影、可移植路径、合法空集合和运行时指标写盘。`examples/` 提供明确标注的合成输入输出，不是正式案例或预制答案。开发期公开论文自对照及复现口径见 `docs/benchmark.md`；共享术语公平对照、真实 token/批次预算和 q-bio 公式证据分别见 `metrics_shared_glossary.json`、`response_budget.json`、`formula_metrics.json`，均不是平台 benchmark 分数。

术语字段见 `references/glossary-format.md`，段号与句级对齐见 `references/alignment-spec.md`，未译标记见 `references/untranslated-marks.md`。方法边界和维护限制分别见 `docs/methods.md`、`docs/limitations.md`；16 句风险导向人工抽检及历史日期错误反例见 `docs/manual_audit.md`。
