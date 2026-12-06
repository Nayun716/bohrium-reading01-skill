# 开发期自对照记录

## 结论与适用范围

本记录只包含公开论文的开发期实验，不是平台固定案例、平台 benchmark 分数或正式测试结果。原始 CS 对照中，Skill 的可核验收益主要是合同合法、逐段来源定位、引用标记以及单位/日期/图表编号的原样保留。共同源段覆盖、题目给定术语、数字保留和句级源覆盖在两组均达到 100%，差值为 0 是天花板效应，不能写成 Skill 在这些维度有增益。

术语口径经过去水和公平性修正：`Figure` 是格式标签，`P100 GPUs` 是硬件标识，均不再算作领域术语。使用 25 项共享词表后，原 baseline 与 Skill 的扩展术语执行率都为 100%；新增共享术语 baseline 也得到相同结果。术语增益不再作为本 Skill 的证据。效率仍为负增益。16 句风险导向人工抽检见 `manual_audit.md`，不构成全文准确率估计。

## 输入与公平性

- CS 文献：Vaswani et al., *Attention Is All You Need*，arXiv:1706.03762，实际 PDF 第 1–3 页。[arXiv 2017](https://arxiv.org/abs/1706.03762)
- PDF SHA-256：`BDFAA68D8984F0DC02BEACA527B76F207D99B666D31D1DA728EE0728182DF697`。
- 原始对照使用案例给定的 5 个公共术语。后续公平对照把 `shared_glossary.json` 中同一份 25 项领域词表同时提供给未加载 Skill 的 baseline 和 Skill 评测口径；baseline 不读取 Skill、脚本或既有译文。
- 原始 baseline 分为 30 段，共享术语 baseline 分为 29 段，Skill 按证据块分为 41 段。段数本身不是完整性结论；统一评测以 Skill 的 41 个真实源段为参照映射 baseline，并保留页级回退标记。
- `glossary_inclusion_criteria` 已写入指标文件：纳入需要稳定译名的领域概念与模型/架构名称；格式标签和硬件标识分别由图表、数字与单位检查处理，不计入领域术语数。
- 原始输入、真实输出和计算报告均在 `benchmark/`，结果文件以 `dev_` 标识开发证据。PDF 不放入 UTF-8 文本包，来源文件给出 URL 和哈希。

## 原始 CS 对照的共同口径

| 指标 | 原始 baseline | v4 Skill | 差值与解释 |
|---|---:|---:|---|
| 共同源段有效翻译覆盖 | 41/41 = 100% | 41/41 = 100% | 0；两组均饱和。 |
| 题目给定的 5 个锁定术语 | 31/31 = 100% | 33/33 = 100% | 0；两组均饱和。 |
| 清理后的 25 个共享锁定术语 | 87/87 = 100% | 87/87 = 100% | 0；剔除 3 次非术语“违规”后，原扩展增益消失。 |
| 清理后的 20 个新增领域术语 | 41/41 = 100% | 41/41 = 100% | 0；不再把格式/硬件标签计为术语。 |
| 全部数字原样保留 | 63/63 = 100% | 63/63 = 100% | 0；两组均饱和。 |
| 数字+单位原样保留 | 4/6 = 66.67% | 6/6 = 100% | 只度量精确 token 保留，不判断单位本地化是否正确。 |
| 完整日期原样保留 | 0/1 | 1/1 | baseline 的“2023 年 8 月 2 日”语义正确，只是不满足原样保留。 |
| 图表编号/标签原样保留 | 0/2 | 2/2 | baseline 使用中文图题标签；该指标不惩罚其语义。 |
| 引用标记原样保留 | 20/21 = 95.24% | 21/21 = 100% | 绝对多保留 1 个标记。 |
| 句级源文覆盖 | 30/30 = 100% | 41/41 = 100% | 只验证源句覆盖，不证明语义等价。 |
| 合同验证 | false，4 个错误 | true，0 错误、0 警告 | `delta.contract_valid = 1`。 |
| 可定位 sources | 3 | 41 | `delta.sources_count = 38`。 |
| 总模型调用结束事件 | 13 | 38 | `delta.efficiency.model_calls_delta = 25`，正值表示 Skill 更多。 |
| 端到端会话耗时 | 386.537 s | 449.504 s | `delta.efficiency.elapsed_s_delta = 62.967`，正值表示 Skill 更慢。 |
| 最终状态 | `completed`（不合合同） | `success` | 保留 baseline 原始状态，不为美化结果改写成 `partial`。 |

`delta_skill_minus_baseline` 现在明确包含 `contract_valid`、`sources_count` 和效率负值。`completed` 是 baseline 生产者写入的原始状态，合同验证器独立判定其不在允许状态集合且有 3 个 sources 定位错误；二者同时保留，正说明原始输出未通过合同，而非指标矛盾。

Skill 内部核验另记录占位符 135/135、原锁定术语 67/67、数字与单位组合检查 69/69。内部按段命中与共同评测的出现次数不是同一计数口径。完整数值见 `metrics_final.json`。

## 共享术语公平对照

新增 `dev_baseline_shared_glossary_result.json` 是未加载 Skill、但获得同一 25 项词表的真实 baseline；`dev_budget_v5_result.json` 是实际使用同一词表的 Skill 输出。该实验比较“只有词表”与“词表 + Skill 强制保护、回填和核验”，避免把 baseline 未见词表或事后清理词表误作机制优势。

| 指标 | 共享术语 baseline | v5 Skill |
|---|---:|---:|
| 25 个共享锁定术语 | 87/87 = 100% | 87/87 = 100% |
| 20 个新增领域术语 | 41/41 = 100% | 41/41 = 100% |
| 合同验证 | false | true |
| 可定位 sources | 1 | 41 |
| `delta.sources_count` | — | +40 |

公平口径下没有术语执行率增益；可核验性与合同合规差异仍存在。该对照与其他三个开发 Agent 并行运行，墙钟时间受并发调度影响，既不与顺序执行的 v4 直接比较，也不用于两组间的效率结论。详见 `metrics_shared_glossary.json`。

## 请求口径与效率

| 口径 | 数值 | 定义 |
|---|---:|---|
| `model_usage_final.json` / `translation_requests` | 4 | v4 的术语定名 1 次 + 翻译批次 3 次；不含其他 Agent 工具编排和校验。 |
| `runtime_records.skill` / `session_model_calls` | 38 | 同一 Skill 会话全部 `model/call-end` 事件，包含工具编排、读文件、决策和校验。 |

4 与 38 的统计范围不同，不可直接相减；38 低于 64 次预算。该对照也写入 `metrics_final.json.request_accounting` 和 `model_usage_final.json`。效率 delta 如实为 +25 次调用、+62.967 秒，Skill 的收益不在速度。

PDF 抽取实测 4.156 秒，不能把额外耗时都归因于确定性抽取、保护和核验。模型编排与生成也占开销，但尚无完整分阶段剖析。人工干预次数和规模扩大后的反超阈值均未测量。

## 按批次的预算与响应验证

v4 的 15 秒/段模型已由按批次投影取代：

$$
T_{proj}=T_{before}+133.6\times N_{batches}
$$

133.6 秒/批来自 v4 的 `(449.504 − 48.676) / 3 = 133.609 s`。`prepare` 和 `plan` 都使用实际估计/计划批数，不再用段数代替批数。旧计划保留为 `iteration_v4_budget_plan.json`，新真实计划为 `budget_plan_final.json`。

默认配置由 15 段、6000 字符改为 **21 段、8000 保护字符**。v4 最大单次输出为 6829 tokens，最大批次为 5660 个保护字符；按该上包络缩放并增加 25% 余量，新配置在本案例的最大响应估计为 9295 tokens。真实 v5 运行结果：

- 2 批，分别 21 和 20 段，41/41 段完成，排除 0 段；
- 最大单次输出 8840 tokens，低于估计值 9295，未发生截断；
- 投影 337.918/840 秒；状态 `success`，合同 0 错误、0 警告；
- 2 次翻译请求，0 次术语命名请求；
- 四个开发 Agent 并行导致会话总耗时 818.68 秒，明显高于投影，不能与顺序 v4 直接比较，也不能据此重标定串行速率。

完整字符、token、模拟和并行限制见 `response_budget.json`。15 页全文仍未实测，预算投影只是启发式，不能承诺所有长文都在 900 秒内完成。

## 公式与非 CS 学科样例

新增文献为 Callaghan et al., *A stochastic model for wound healing*，arXiv:q-bio/0507035，属于 q-bio.CB 细胞行为与随机建模，验证 PDF 第 1–2 页。[arXiv 2005](https://arxiv.org/abs/q-bio/0507035)

- 真实范围内只有编号公式 `(1)`，位于 PDF 第 2 页；预检索所述 `(2)–(4)` 不在本范围，已更正任务与来源记录，不计入证据。
- baseline 和 Skill 的 `formula_ids` 均为 **checked 2 / preserved 2**：正文 `Eq. (1)` 引用与独立编号 `(1)` 均保留，结束了公式编号零证据状态。
- Skill 输出 20/20 段，状态 `success`，合同 0 错误、0 警告，逐段 sources 20；baseline 为 15 段、sources 1，原始状态 `completed_with_uncertainty` 不合合同。
- `formulas` 数组保留 3 个抽取候选：1 个真实编号公式、1 个无编号随机过程表达式、1 个作者行误报。保留误报并显式说明比删除不利证据更符合核验边界。
- 公式抽取为 `∂c/∂t = D∇2c + kc(1 −c/co)`，未把字体几何猜测改写成未经证实的 LaTeX。

该样例同时提供非 CS 术语和公式保护证据，但仅 2 页、1 篇 q-bio 论文，不能推断化学、医学或所有学科的同等表现。详见 `formula_metrics.json`、`formula_noncs_source.json`。

## 迭代证据与不利结果

| 版本 | 总模型调用 | 耗时 | 术语+翻译请求 | 实际结果与处理 |
|---|---:|---:|---:|---|
| v1 | 44 | 962.676 s | 6 | 超过 900 秒预算；41/41 段机械通过，但 6 项人工复核。 |
| v2 | 36 | 589.399 s | 4 | 每批 15 段并修正单位词尾边界；回到预算内，复核降为 1 项。 |
| v2 人工抽查 | — | — | — | 发现机械全通过的 `2 Aug 2023` 被错译为“2023 年 2 月”；错误原样保留在 `dev_iteration_v2_result.json`。 |
| v3 | 41 | 610.880 s | 4 | 完整日期原子化保护；合法空参考文献增加限定豁免。 |
| v4 | 38 | 449.504 s | 4 | 6000 字符批次与 840 秒投影；41/41 段、日期和合同验证通过。 |
| v5 预算验证 | 31 | 818.68 s（并行） | 2 | 21 段/8000 字符、按批次投影，2 批无截断；6 项源文连续性或抽取形式复核。 |

v1–v5 的代码、词表和运行条件随迭代变化，不能当作同版本重复试验或估计方差。公式 Skill 曾因会话中断续跑；最终只使用真实批次译文确定性合并。合法空 `captions`、`formulas` 和 `manual_review_list` 不再被误判为成功结果缺字段，核心字段为空仍会报错。当前合成回归测试为 13 项。

## 复现

原始 CS 对照：

```bash
python scripts/evaluate_benchmark.py \
  --case benchmark/development_case.json \
  --baseline benchmark/dev_baseline_result.json \
  --skill benchmark/dev_final_result.json \
  --glossary benchmark/shared_glossary.json \
  --model-usage benchmark/model_usage_final.json \
  --output benchmark/metrics_reproduced.json
```

共享术语和公式/非 CS 对照分别替换为 `dev_baseline_shared_glossary_result.json`、`dev_formula_baseline_result.json` 与相应 case/skill 输出。恢复真实耗时时必须同时传 `--database`、`--parent-session-id` 和对应的 `--baseline-session-id` / `--skill-session-id`，避免混用不同运行；没有数据库时省略运行时字段，不估算。

运行 `python scripts/self_test.py` 检查 13 项合成测试，再核对 `final_verification.json`、`response_budget.json`、`budget_plan_final.json`、`formula_metrics.json` 和 `manual_audit.md`。所有结果只证明所述公开样例上的能力和限制，不证明平台案例、扫描件或所有长文上的相同表现。
