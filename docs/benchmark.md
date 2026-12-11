# 公开论文自对照、重复运行与迭代证据

## 结论范围

本实验仅评估 Vaswani 等 *Attention Is All You Need* 的公开 PDF 第 1–6 页，不是平台固定案例、正式测试输出或平台分数。[Vaswani 2017](https://arxiv.org/abs/1706.03762)

当前最终 Skill 的两次独立运行均为 `success`，核心结构逐值一致；共同口径下，标题、作者顺序、摘要、11 组阅读顺序、20 个表格单元格和 4 组公式原文均通过。相对两次无 Skill 基线，保留的运行要素分离、公式原始字符与独立编号块挂接更稳定。两次最终 Skill 用时 396.600 和 346.769 秒，两次基线用时 623.054 和 966.840 秒。该样本显示本次工作流的时间改善，但两次运行不能估计普遍提速或运行方差；第二次基线超过 900 秒。

## 输入与公平性

- 同一 PDF：SHA-256 `BDFAA68D8984F0DC02BEACA527B76F207D99B666D31D1DA728EE0728182DF697`，页范围 1–6，同一 `development_case.json`、`development_task.md` 和合同。
- 基线子 Agent 不读取 Skill、已有解析结果或先前 Skill 输出；最终 Skill 子 Agent 读取当前 Skill，不读取基线或先前 Skill 输出。提示分别存于 `baseline_prompt.txt`、`baseline_repeat2_prompt.txt`、`skill_prompt.txt`。
- 主会话最新模型选择为 `kimi-k3.1-pro`；子会话按宿主机制继承父会话选择。第二次基线和最终两次 Skill 只有实际开始/结束时间，没有原生模型调用计数，未填入估计值。
- 两组都允许普通 PDF 工具与视觉检查。Skill 条件使用当前确定性管线、紧凑审核包和已有预览；基线条件自行提取、组织并审核结果。
- 标注依据为六页真实渲染图，见 `annotations.json`：8 个作者及顺序、11 组阅读顺序、Table 1 的 20 个单元格和 4 组公式原文。
- 第二基线采用平铺阅读顺序、表头/行字典和 `source_text` 公式。评测器只做不改值的结构适配；缺失的 `sources`、`uncertainty` 等运行字段保持错误，不补造。

## 最终两次运行的共同口径质量

| 指标 | 基线运行 1 | 基线运行 2 | Skill 重复 1 | Skill 重复 2 |
|---|---:|---:|---:|---:|
| 最终状态 | `success` | `success` | `success` | `success` |
| 标题、摘要原文一致 | 是、是 | 是、是 | 是、是 | 是、是 |
| 作者数量与顺序 | 8，一致 | 8，一致 | 8，一致 | 8，一致 |
| 阅读顺序标注对 | 11/11 | 11/11 | 11/11 | 11/11 |
| arXiv 侧栏戳进入阅读顺序 | 是 | 是 | 否 | 否 |
| 真正页码进入阅读顺序 | 5 | 5 | 0 | 0 |
| Table 1 单元格 | 20/20，5×4 | 17/20，5×4 | 20/20，5×4 | 20/20，5×4 |
| 公式编号 `(1)`、`(2)` 存在 | 2/2 | 2/2 | 2/2 | 2/2 |
| 公式编号独立块 ID 挂接 | 0/2 | 0/2 | 2/2 | 2/2 |
| 4 组公式原文平均相似度 | 0.940771 | 0.914341 | 1.000000 | 1.000000 |
| 合同验证 | 0 错误 | 3 错误 | 0 错误 | 0 错误 |
| `sources` 数 | 4 | 0 | 69 | 69 |
| 会话耗时 | 623.054 s | 966.840 s | 396.600 s | 346.769 s |
| 900 秒预算 | 满足 | 超出 | 满足 | 满足 |

第二基线的 17/20 来自其表格原文使用 `^` 等归一化标记；形状仍正确。其合同错误为缺少统一 `sources`、`uncertainty`，以及成功结果没有规定来源数组。该 Agent 另有字段级证据，但未按共同运行合同组织，不能等同于这些证据不存在。

Skill 两次的标题、作者、摘要、章节、表格矩阵、公式及编号、逐页块顺序、页眉页脚、脚注和边注核心结构完全相等；`repeat_metrics.json` 列出比较字段。语义表头审核、字段说明和时间戳可不同，不主张完整 JSON 字节一致。69 个来源是定位覆盖情况，不是质量分数。

## 自动输出与 Agent 复核

当前确定性管线直接输出仍为诚实 `partial`，但公开指标已达到：8 位作者及顺序一致、摘要一致、11/11 阅读顺序、Table 1 为 5×4 且 20/20、4 组公式相似度 1.0、2/2 编号独立块挂接。直接结果见 `metrics_automatic.json`，不得与审核后的 `success` 混称。

相对 72 分版的直接公开输出，本轮修复了摘要混入作者脚注/会议页脚、纯单位进入作者候选、作者上下排交错、公式 (1) 片段与编号未完整挂接、无边框表格 6×5 错拆。当前管线还识别页 4 脚注续段、第二组 MultiHead 同一基线片段，并使表格 bbox 覆盖全部源单元格。上述规则均由合成夹具与真实 PDF 共同检查，不读取平台固定案例。

最终 Skill 重复 1 无需结构修正；重复 2 只在看图后把 Table 1 的语义 `header_rows` 设为 1，并记录审核状态。两次都确认选定页没有参考文献，因此 `references:[]` 是带范围说明的合法空值，验证警告已复核。

## revision9 确定性与跨文档回归

以下结果不替换上述 revision8 Agent 对照，也不把历史 `success` 迁移到新代码。revision9 直接结果均为诚实 `partial`；三次独立 Agent 试验另行列出，最终发布候选使用冻结后的当前代码。

- Attention 第 1–6 页共同口径保持：题名和摘要精确、8 位作者及顺序一致、阅读顺序 11/11、Table 1 为 5×4 且 20/20、4 组公式原文相似度 1.0、2/2 编号独立块挂接，合同 0 错误。完整重算保存于 `metrics_revision9.json`。
- Attention 全部 15 页：38,825 字符、683 块、7 个保留表格、19 个公式候选、5 个跨页正文候选；40 条编号参考文献索引连续，末条不再吸收附录和图注，无章节层级警告。表格/公式候选数是管线输出量，不是准确率。
- BERT 全部 16 页：63,522 字符、641 块、130 个重排文本块、8 个带真实题注的表格、56 条作者—年份参考文献；完整两行题名与 4 位作者正确，单位和组合邮箱单独保留，无章节层级警告。该结果用于发现多行题名、悬挂缩进、上方题注和正文伪表格问题，没有逐字段人工答案，不据此计算准确率。[Devlin 2018](https://arxiv.org/abs/1810.04805)
- 两篇 PDF 的 SHA-256、当前代码哈希、运行输出哈希和环境版本见 `revision9_provenance.json`。公开 PDF 二进制不进入 Skill 包。

### revision9 独立 Agent 结果

| 运行 | 用时 | 状态 / 验证 | 实际修正与不利结果 |
|---|---:|---|---|
| 试验 1 | 499.550 s | `success`，0 错误 | 补齐 Table 1 语义表头，但漏分首页权限声明，并把本应保留的 `caption_relation=below` 错改为 `above`。 |
| 试验 2 | 563.857 s | `success`，0 错误 | 正确分出权限声明并补表头，但同样反转 `caption_relation`；另修正部分公式 script 标签。 |
| 发布候选 | 382.756 s | `success`，0 错误，1 个已解释空 references 警告 | 权限声明已由管线自动分离；仅补 `header_rows=1` 并同步审核说明，`caption_relation=below` 保持正确。 |

三次共同公开指标均为题名/摘要精确、8 位作者顺序一致、阅读顺序 11/11、Table 1 20/20、4 组公式原文相似度 1.0。前两次错误不被最终运行抹除，已分别促成页顶权限声明续行规则和 `caption_relation` 的显式语义说明。发布候选与确定性输出的题名、摘要、章节、章节树、阅读顺序、表格矩阵和公式原文一致；作者字段只更新审核说明。发布候选指标见 `metrics_agent_revision9.json`，用时是子 Agent 自报墙钟值，不是平台 Harness 计时。

## 时间迭代与不利结果

| 版本 | 实际耗时 | 说明 |
|---|---:|---|
| 首次 Skill 对照 | 903.478 s，32 次模型结束事件 | 超过 900 秒。 |
| 72 分版最终 Skill 对照 | 832.466 s，24 次模型结束事件 | 比首次少 71.012 秒，但比第一基线慢 209.412 秒。 |
| 本轮自动化前试用 | 780.459 s | Agent 仍修正首页块序、公式片段、脚注续段和 MultiHead 分组；未计入最终重复。 |
| 最终 Skill 重复 1 | 396.600 s | 无结构修正，成功。 |
| 最终 Skill 重复 2 | 346.769 s | 无语义表头以外的结构修正，成功。 |
| 基线运行 1 / 2 | 623.054 / 966.840 s | 第二次本地开发运行未在 900 秒强制终止，仍记为超出本题预算。 |

两次基线均值 794.947 秒，两次最终 Skill 均值 371.685 秒，均值差为 −423.262 秒。均值只汇总这两个开发样本，不替代逐次结果，也不证明其他文档或平台 Harness 的收益。旧版单次 Skill 慢于基线的事实不因新结果而删除。

基线公式可提供归一化 Unicode 和 LaTeX，可读性可能更好；Skill 的 `latex=null` 是保守表示选择。公式相似度只衡量原文保留，不证明数学语义正确。公开实验不能推出其他学科、语言、扫描件、完整长文档或平台固定案例的相同收益。

## 原始证据与复现

- `baseline_result.json`、`baseline_block_inventory.json` 是第一基线原字节复制；`baseline_repeat2_result.json` 是第二基线原字节复制。
- 第二次最终 Skill 原输出经 JSON 空白压缩后，无损拆为 `skill_result.json`、`skill_document.json`、`skill_pages_1_3.json` 和 `skill_pages_4_6.json`，以满足单文件 500 KB 限制。重组递归值相等断言通过；原始、压缩和各组件哈希见 `artifact_provenance.json`。
- 第一次最终 Skill 原结果记录哈希，不重复打包大文件。两次核心结构相等断言见 `repeat_metrics.json`。
- `metrics_repeat1.json`、`metrics_repeat2.json` 分别保存两组共同口径指标；`metrics_final.json` 是第二组的可重算副本。`skill_validation_report.json`、`self_test_results.json` 来自实际运行。
- PDF 是二进制，不进入仅限 UTF-8 文本的 Skill 包；按 `source.json` 获取并核验哈希。

重算第二组：

```bash
python scripts/evaluate_benchmark.py \
  --case benchmark/development_case.json \
  --annotations benchmark/annotations.json \
  --pdf <下载并核验后的1706.03762.pdf> \
  --baseline benchmark/baseline_repeat2_result.json \
  --skill benchmark/skill_result.json \
  --output benchmark/metrics_reproduced.json
```

将 `--baseline` 换成 `benchmark/baseline_result.json` 可计算第一基线与同一核心结构 Skill 输出的指标；该命令不重放 Agent，也不恢复子 Agent 墙钟时间。第一基线原生会话数据库参数仍可使用 `--baseline-session-id a5d16192-7af8-4bd4-a6a2-b15a407d6627`；没有数据库时省略运行字段，不估算。合成回归使用 `python scripts/self_test.py`，但不得在评分案例中运行。
