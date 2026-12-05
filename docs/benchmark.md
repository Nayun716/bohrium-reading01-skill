# 公开论文自对照与迭代证据

## 结论范围

本实验仅评估 Vaswani 等 *Attention Is All You Need* 的公开 PDF 第 1–6 页，不是平台固定案例、正式测试输出或平台分数。[Vaswani 2017](https://arxiv.org/abs/1706.03762)

最终 Skill 在运行要素隔离、公式编号独立块挂接和公式原文保真上优于基线；标题、摘要、作者集合、阅读顺序、表格单元格和公式编号存在性两组相同。早期基线 8/11 的阅读顺序结果由跨块标题定位缺陷造成，修正为 11/11 后不再主张该项增益。Skill 比基线慢，未观察到效率增益。共同口径质量与最终耗时来自 `benchmark/metrics_final.json`，历史迭代和 Agent 落盘检查点来自 `benchmark/iteration_metrics.json`；前者可通过 `scripts/evaluate_benchmark.py` 重算。

## 输入与公平性

- 同一 PDF：SHA-256 `BDFAA68D8984F0DC02BEACA527B76F207D99B666D31D1DA728EE0728182DF697`，页范围 1–6，同一 `development_case.json`、`development_task.md` 和合同。
- 基线子 Agent 不读取 Skill、已有解析结果或 Skill 输出；Skill 子 Agent 读取当前 Skill，不读取基线或先前 Skill 输出。两组实际提示分别存于 `baseline_prompt.txt`、`skill_prompt.txt`。
- 主会话最新模型选择为 `kimi-k3.1-pro`；子会话没有独立 model/selection 事件，按宿主机制继承父会话选择。模型名不是从输出猜测。
- 基线使用 Poppler 与独立块清单；Skill 使用当前确定性管线和视觉复核。两组都允许视觉检查，因此表格结果包含人工修正，不是自动检测器的单独成绩。
- 标注依据为六页真实渲染图，见 `annotations.json`：8 个作者、11 组阅读顺序、Table 1 的 20 个单元格和 4 组公式原文。

## 共同口径结果

| 指标 | 基线 | 最终 Skill | 解释 |
|---|---:|---:|---|
| 最终状态 | `success` | `success` | 均只覆盖第 1–6 页。 |
| 标题精确一致 | 1/1 | 1/1 | 无差异。 |
| 摘要原文一致 | 1/1 | 1/1 | NFKC 后去空白比较。 |
| 作者姓名集合 | 8/8 | 8/8 | 两组均完成作者/单位角色拆分。 |
| 阅读顺序标注对 | 11/11 = 100% | 11/11 = 100% | 允许一个标注短语跨至多 4 个相邻同页块；拆分标题不再被误判为定位失败。 |
| arXiv 侧栏戳进入阅读顺序 | 是 | 否 | Skill 将其保留在 margin_notes，不删除证据。 |
| 真正页码进入阅读顺序 | 5 | 0 | 页码须位于底部 8% 且等于当前页码，排除页 4 脚注编号。 |
| 块 bbox 覆盖率 | 100% | 100% | 两组证据均有坐标，无覆盖增益。 |
| Table 1 单元格 | 20/20，5×4 | 20/20，5×4 | 兼容 NFKC 上下标与空白/下划线排版；两组均正确。 |
| 公式编号 `(1)`、`(2)` 存在 | 2/2 | 2/2 | 无编号存在性差异。 |
| 公式编号独立块 ID 挂接 | 0/2 | 2/2 | 基线编号保留在行内，无独立块链接；不据此断言其数学归属错误。 |
| 4 组公式原文平均相似度 | 0.940771 | 1.000000 | NFKC 后仅去空白；基线新增的 `/`、`_` 等归一化符号会影响原文保真。 |
| 合同验证 | 0 错误，1 警告 | 0 错误，1 警告 | 两者均为合法空 references 的已审阅警告；接受等价的 path/path_pattern 定位字段。 |
| sources 数 | 4 | 45 | 数量不是质量分数；Skill 以块级来源为主。 |
| 模型调用结束事件 | 20 | 24 | 均低于 64。 |
| 会话耗时 | 623.054 s | 832.466 s | Skill 多 209.412 s；无提速结论。 |
| 900 秒硬预算 | 满足 | 满足 | 最终 Skill 的 Agent 校验落盘于 769.389 s；会话结束时间还包含其最终报告。 |

## 自动输出与人工复核的差异

修订前，竖排 arXiv 戳被误选为标题，作者候选为空，8 个合同字段均为空，作者标记被误报为 9 个公式。修订后标题正确，伪公式消失，常见合同字段自动落盘。六页自动管线的无边框 Table 1 候选为 6×5，仍含拆列错误；最终 Skill Agent 对照页面修正为 5×4。故 20/20 是“确定性抽取 + 视觉复核”的最终结果，不是自动表格检测器的独立准确率。

`iteration_metrics.json` 保存各阶段实际状态、字段、表格形状和运行记录。v1/v2 使用三页派生 PDF，v3 与 Agent 对照使用完整源文件第 1–6 页，不同页范围的计数和耗时不可横向比较。

## 时间迭代与不利结果

首次 Skill 对照为 903.478 秒、32 次模型结束事件，超过 900 秒。最终流程禁止评分案例运行开发自测，并要求 720 秒停止可选修正、780 秒前校验；重跑为 832.466 秒、24 次事件，减少 71.012 秒并回到预算内。每个版本只有一次运行，不能据此估计时间方差或保证其他输入不超预算。

基线公式提供归一化 Unicode 和 LaTeX，可读性可能更好；Skill 的 `latex=null` 是有意的保守选择。公式相似度只衡量原文保留，不证明数学语义正确。单次公开实验也不能推出其他学科、扫描件、完整长文档或平台固定案例的相同收益。

最终 Agent 对照之后，独立代码复审又修复了 Schema 嵌套校验、跨栏表格边界、孤立公式编号和 Poppler 页范围。当前代码通过 14 项合成回归，并在同一公开 PDF 第 1–6 页完成直接抽取，保留待审阅的诚实 `partial`，合同校验 0 错误；未为这些后置修复重跑第三个 Agent 对照，因此不把它们计入上述质量或耗时增益。

## 原始证据与复现

- `baseline_result.json` 和 `baseline_block_inventory.json` 为原字节复制。
- 最终 Skill 原输出仅做 JSON 空白压缩后，为遵守单文件 500 KB 限制无损拆为 `skill_result.json`（文档外字段）、`skill_document.json`（文档非 pages 字段）、`skill_pages_1_3.json` 和 `skill_pages_4_6.json`。重组后逐值相等断言通过；原始与各组件哈希见 `artifact_provenance.json`。
- `skill_validation_report.json`、`self_test_results.json` 均来自实际运行。
- PDF 是二进制，不进入仅限 UTF-8 文本的 Skill 包；按 `source.json` 获取并核验哈希。

```bash
python scripts/evaluate_benchmark.py \
  --case benchmark/development_case.json \
  --annotations benchmark/annotations.json \
  --pdf <下载并核验后的1706.03762.pdf> \
  --baseline benchmark/baseline_result.json \
  --skill benchmark/skill_result.json \
  --output benchmark/metrics_reproduced.json
```

如需恢复真实会话耗时，额外传 `--database <真实会话数据库>`、`--baseline-session-id a5d16192-7af8-4bd4-a6a2-b15a407d6627`、`--skill-session-id 6845bc81-8435-4b40-94fa-ebf43973ce91`。没有数据库时省略运行字段，不估算。合成回归使用 `python scripts/self_test.py`，但不得在评分案例中运行。
