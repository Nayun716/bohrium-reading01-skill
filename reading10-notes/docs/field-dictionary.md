# 字段字典

实际 `case.json.output_contract` 始终优先。以下字段是结构化笔记的稳定复用层。

| 字段 | 类型与内容 | 完成条件 |
|---|---|---|
| `section_notes[]` | `section_id,title,title_zh,purpose,method,result,conclusion,transition,anchors[]` | 按原文章节顺序；同一节跨 chunk 只保留一条；承接关系有原文依据 |
| `paper_card.research_question` | `{text,anchors[]}` | 写研究对象、问题或假设，不把背景当研究问题 |
| `paper_card.data.items[]` | `{name,description,size,anchors[]}` | 记录数据集/样本/材料及规模；未报告规模用 `null` 并说明 |
| `paper_card.method.items[]` | `{name,conditions[],anchors[]}` | 方法名与实验/计算条件分开记录 |
| `paper_card.findings.items[]` | `{id,claim,evidence,strength,anchors[]}` | `strength` 区分 `reported` 与 `inferred`；推断必须标明且不能冒充作者结论 |
| `paper_card.limitations.items[]` | `{text,anchors[]}` | 优先作者明确局限；读者推断需标 `inferred`，无依据不写 |
| `paper_card.preconditions.items[]` | `{text,type,applies_to,anchors[]}` | `type=scope/sample/condition/assumption/control`；`applies_to` 指向发现 ID 或方法名 |
| `paper_card.field_notes` | 字段到说明的对象 | 解释确属未报告或合法为空的字段及检索范围 |
| `knowledge_points.items[]` | `{id,term,aliases[],type,definition,anchors[]}` | 原文术语保留在 `term`；中文译名和缩写放 `aliases`；同义项合并 |
| `conflicts[]` | `{description,positions[],anchors?}` 或知识点冲突结构 | 保留双方定义/数值与位置；候选冲突标 `requires_human_review` |
| `glossary.items[]` | `{term_id,term,aliases[],type,anchors[]}` | 从去重后的知识点派生，用于检索与跨论文比较 |
| `verification` | 机器校验计数、错误、警告、覆盖信息和 `completion_review` | 错误必须修正或导致 `partial`；不得直接编辑成通过 |
| `review_resolutions.json`（运行期） | `{items:[{what,page?,block_id?,status="resolved",detail,evidence[]}]}` | 只用于有实际证据的阻断项解决记录；证据须为存在的渲染页或有效锚点 |

## 运行信封

`result.json` 另含 `case_id,status,status_reason,sources,uncertainty,conflicts,change_records`。`sources` 汇总当前实际使用的定位；`uncertainty` 只写有具体依据的未决问题；`change_records` 记录真实发生的初始化、解析、准备、合并与人工检查。

## 机器可判与人工确认

机器可判：字段存在与类型、锚点解析、引文逐字包含、锚点等级、数字/单位/引用 token 的源文支持、中文数字旁路、批次响应覆盖、规范化重复率、缩写候选配对、非相同定义的冲突候选。`field_completeness_rate` 只衡量六字段是否非空且有锚点；`field_item_counts` 按 `research_question/data/method/findings/limitations/preconditions` 顺序衡量条目丰富度，两者不得互相替代。缩写候选配对只作内部审计，因候选数过小而不进入对比 delta 或效果结论。

必须人工或独立语义复核：研究问题概括是否准确、摘要是否遗漏关键限定、跨句论断是否忠实、前提条件是否归属正确、图表和 OCR 视觉内容、候选冲突是否真冲突、未报告字段是否经过充分检索。
