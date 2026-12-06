# 方法说明

## 范围

本成果聚焦一个闭环：按原文章节生成笔记，以统一论文卡片保留结论成立条件，并用分级锚点回链证据。知识点层提供术语检索、确定性归并和冲突候选。它不是全自动科学事实判断器。

## 确定性处理

1. 复用阅读01的 `pdf_evidence.py`：恢复多栏阅读顺序、分离页眉页脚、抽取表格与公式候选、保留块几何和 OCR 交接。
2. 按解析器 `sections[].block_ids` 建立唯一章节归属，严格沿 `ordered_block_ids` 排列。重复归属先记警告并归到首个源章节；不把标题之前的元数据伪装成论文新章节。
3. 由页码、源章节和源块生成稳定锚点。L1/L2/L3 的用途与校验见 `references/anchor-granularity.md`。
4. 使用扩展的 `config/rules.json` 扫描范围、样本、条件、假设、对照和阈值候选。候选只用于召回，Agent 必须核对上下文后才能写入 `preconditions`。
5. 用括号模式和“后缀首字母精确等于缩写”产生候选，先修复换行断词，再剔除 `on the`、`The` 或前导句片段；支持 mNF/mPF 这类大小写混合缩写。知识点按 NFKC、大小写、空白、连字符归一化后合并；非相同定义保留在 `alternative_definitions` 并产出待审冲突，不静默选一。
6. 预算使用 660 秒内部合并期限，为 900 秒合同留 240 秒；摘要最多 30 批。批次默认最多 6000 源字符、1–3 节；按 `ceil(源字符×2.5+2500)` 估算响应，内部阈值 13000 tokens。完成两批后以实测速率强制重规划；每批后调用 checkpoint，600 秒停止新批次，660 秒必须合并。优先级、排除批次、覆盖页和未覆盖页全部落盘。
7. 合并后独立重算锚点、字段、token、覆盖和合同检查。内部 ID 不参与科学数值匹配；中文数字表达也会触发数值主张检查，笔记须保留源数字与量级形式。

## 模型分工

模型仅撰写章节摘要、卡片字段与知识点定义。它不能修改源块、生成不存在的锚点、替代数字/引用检查或宣告自身语义正确。每批响应保存到独立文件，可单独重试和复核。

## 复用来源与改动

- `scripts/pdf_evidence.py`：复用阅读01修订版；本题新增块内标题行拆分、文档级编号结构门控和数值表行排除。P2 的无章节整页块和 P3 的小数表行误检驱动了这些改动。
- `scripts/case_io.py`、`validate_result.py`：复用阅读01合同逻辑，未改变字段保留和状态规则。
- `scripts/self_test.py`：复用原合成回归，新增笔记合并、锚点等级、引文错误、候选、归并和指标测试；增加显式 fixture 根目录以适配受限 Windows 沙箱。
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
