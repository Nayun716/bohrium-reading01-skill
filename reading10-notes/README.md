# Evidence-aligned literature notes

`benchmark/` 全部为开发期公开论文或合成夹具的自对照产物，非平台固定案例、非白板、非预制答案。示例均明确标为示意，不得作为当前论文事实来源。

## 交付内容

- `SKILL.md`：Agent 调用流程、模型/脚本分工、预算和异常处置。
- `scripts/`：PDF 证据解析、合同处理、笔记流水线、独立校验、回归与公平对照。
- `references/`：证据 schema、分级锚点、论文卡片模板和无法判定标记。
- `docs/`：字段字典、方法、限制、开发对照和人工复核记录。
- `examples/`：明确标注的合成输入、示意输出和示意笔记。
- `benchmark/`：开发期 case、公开论文 URL/SHA-256、实际指标、预算与迭代记录。

## 最小使用

```bash
python scripts/pdf_evidence.py --case /input/case.json --task /input/task.md --input-root /input --output /app/output --work /app/work --budget-seconds 300
python scripts/notes_pipeline.py prepare --case /input/case.json --task /input/task.md --output /app/output --work /app/work --budget-seconds 660 --max-batches 30 --elapsed-before-notes-s <实际解析秒数>
# Agent 读取 work/notes/batches，按 section_ids_to_write 写 responses
python scripts/notes_pipeline.py checkpoint --output /app/output --work /app/work
# 全部章节完成后只做一次 responses 预检，再写 paper_card.json、knowledge_points.json
python scripts/notes_pipeline.py precheck --case /input/case.json --output /app/output --work /app/work --stage responses
# 最终字段完成后再做一次 all 预检；不要在章节批次之间运行
python scripts/notes_pipeline.py precheck --case /input/case.json --output /app/output --work /app/work --stage all
python scripts/notes_pipeline.py merge --case /input/case.json --output /app/output --work /app/work
python scripts/notes_pipeline.py verify --case /input/case.json --output /app/output --work /app/work
python scripts/validate_result.py --case /input/case.json --result /app/output/result.json
```

完整字段和异常合同见 `SKILL.md`、`docs/field-dictionary.md`、`references/anchor-granularity.md`。依赖为 Python 3、运行环境已有的 PyMuPDF/Poppler；OCR 使用平台声明工具或已有 Tesseract。评分运行不安装新包，不访问作者个人文件。

## 来源和维护

解析与合同层复用阅读01修订版，限定词规则复用阅读03并扩展；具体文件与改动范围见 `docs/methods.md`。本题新增 `notes_pipeline.py`、笔记字段/锚点规范和对应评测。维护信息、未测项和已知边界见 `docs/limitations.md`。公开仓库目录为 `reading10-notes/`，入口文件为 `SKILL.md`。
