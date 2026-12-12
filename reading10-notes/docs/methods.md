# 方法说明

## 范围

本成果聚焦一个闭环：按原文章节生成笔记，以统一论文卡片保留结论成立条件，并用分级锚点回链证据。知识点层提供术语检索、确定性归并和冲突候选。它不是全自动科学事实判断器。

## 确定性处理

1. 复用阅读01的 `pdf_evidence.py`：恢复多栏阅读顺序、分离页眉页脚、抽取表格与公式候选、保留块几何和 OCR 交接。
2. 按解析器 `sections[].block_ids` 建立唯一章节归属，严格沿 `ordered_block_ids` 排列。重复归属先记警告并归到首个源章节；不把标题之前的元数据伪装成论文新章节。
3. 由页码、源章节和源块生成稳定锚点。L1/L2/L3 的用途与校验见 `references/anchor-granularity.md`。
4. 使用扩展的 `config/rules.json` 扫描范围、样本、条件、假设、对照和阈值候选。候选只用于召回，Agent 必须核对上下文后才能写入 `preconditions`。
5. 用括号模式和“后缀首字母精确等于缩写”产生候选，先修复换行断词，再剔除 `on the`、`The` 或前导句片段；支持 mNF/mPF 这类大小写混合缩写。知识点按 NFKC、大小写、空白、连字符归一化后合并；非相同定义保留在 `alternative_definitions` 并产出待审冲突，不静默选一。
6. 预算使用 660 秒内部合并期限，为 900 秒合同留 240 秒；摘要最多 30 批。批次默认最多 6000 源字符、1–3 节；按 `ceil(源字符×1.25+2500)` 估算响应，内部阈值 13000 tokens，为 16384 上限保留 3384 tokens。1.25 系数参考 R2 最大实测输出 4555/5105 tokens，仍标为启发式。完成两批后 checkpoint 按 section occurrence 外推并在预计超过 600 秒时返回 `replan_now`；每批后从 `notes_run.json` 的单调时钟自动计算总耗时，600 秒停止新批次，660 秒必须合并。方法与实验优先于普通正文，References 及其后内容统一为最低优先级；首个不可承受的高优先级批次出现后停止低优先级补位。卡片、知识点和 merge 前也执行 phase checkpoint。优先级、首轮/重规划计划、历史 checkpoint、排除批次和覆盖页全部落盘。
7. 合并后独立重算锚点、字段、token、覆盖和合同检查。内部 ID 不参与科学数值匹配；中文数字表达也会触发数值主张检查，笔记须保留源数字与量级形式。R12 在写作指令中要求先选 L1 引文再写中文，版本、表号、公式号和阿拉伯数字必须由同一引文逐字支持，非源数值避免附带中文计数词；核验规则本身未放宽。
8. R12 仅对无边框 `pymupdf-text-candidate` 增加保守散文门控：没有稳定数值列且单元格呈长句特征的候选被拒绝，原块保持 `TEXT` 和阅读顺序；含数值列的真实表格仍保留。`Table 2 shows ...` 不再视为表题。恢复正文后，`0.x` 数值句首及内部已有句界的候选不得切成编号标题。误拒绝不确定表格只损失表格结构，不让正文消失。

## 模型分工

模型仅撰写章节摘要、卡片字段与知识点定义。它不能修改源块、生成不存在的锚点、替代数字/引用检查或宣告自身语义正确。每批响应保存到独立文件，可单独重试和复核。

## 复用来源与改动

- `scripts/pdf_evidence.py`：复用阅读01修订版；本题新增块内标题行拆分、文档级编号结构门控、数值表行排除和无边框表格的 run-in 标题下界。P1 第 8 页正文被表格候选吞并、P2 的无章节整页块和 P3 的小数表行误检驱动了这些改动。R12 进一步拒绝 P3 第 6/7/9 页的散文伪表格，并避免将 `0.3 F1 ...` 误切成新节。
- `scripts/case_io.py`、`validate_result.py`：复用阅读01合同逻辑，未改变字段保留和状态规则。
- `scripts/self_test.py`：复用原合成回归，新增笔记合并、锚点等级、引文错误、候选、归并和指标测试；增加显式 fixture 根目录以适配受限 Windows 沙箱。R12 共 19 项，新增散文候选/真实数值表/短文本表反例及数值句首标题反例。
- `scripts/evaluate_benchmark.py`：由阅读01解析指标改为本题的章节、字段、前提条件、锚点、术语和合同指标。
- `references/evidence-schema.md`：复用阅读01证据与 OCR 交接格式。
- `config/rules.json`：复用阅读03否定/限定/数字规则，新增范围、条件、样本、对照和阈值规则。
- `scripts/notes_pipeline.py`：本题新增，实现章节—块映射、锚点、预算、批次、合并和验证。

## 可复现命令

```bash
python scripts/pdf_evidence.py --case case.json --task task.md --input-root . --output output --work work --budget-seconds 300
python scripts/notes_pipeline.py prepare --case case.json --task task.md --output output --work work --elapsed-before-notes-s <实测秒数>
# Agent 按批次写入 work/notes/responses，并写 paper_card.json 与 knowledge_points.json
python scripts/notes_pipeline.py merge --case case.json --output output --work work
python scripts/notes_pipeline.py verify --case case.json --output output --work work
python scripts/validate_result.py --case case.json --result output/result.json
```

运行依赖 Python 3；PDF 主路径使用环境已有的 PyMuPDF，回退使用 `pdftotext -bbox-layout` 与 `pdftoppm`。评分运行中不自行安装依赖。所有资源路径相对于 Skill 目录，不依赖作者个人目录。
