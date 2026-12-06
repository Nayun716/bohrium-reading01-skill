# 审阅后版本人工抽检

## 抽样与判定边界

抽检对象为 `postreview_run` 的 41 个译文段。采用风险导向判断抽样，因为有限人工复核应优先覆盖日期、数值、公式、否定限定和跨页边界等易出错结构；该设计不能替代随机抽样，也不能估计总体准确率。审阅者为主 Agent 自评，不是独立人工标注。下表 16 句中，15 句判定为“准确”或“准确（语言修订后）”，1 句判定为“部分（源文未完，已标注）”。语言修订后，本轮抽检未发现事实性译文错误，但这不构成准确率估计，也不能排除未抽中句子的错误。

| 定位 | 源句 | 译文 | 判定 | 理由 |
|---|---|---|---|---|
| p001_b020 | arXiv:1706.03762v7 [cs.CL] 2 Aug 2023 | arXiv:1706.03762v7 [cs.CL] 2 Aug 2023 | 准确 | 标识符、版本和完整日期均保留。 |
| p001_b003 | Attention Is All You Need | 注意力就是你所需要的一切 | 准确 | 标题命题完整，无额外限定。 |
| p001_b016 句1 | The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. | 主流的序列转导模型基于复杂的循环或卷积神经网络，其中包含一个编码器和一个解码器。 | 准确 | dominant 译为主流；编码器、解码器和循环/卷积关系一致。 |
| p001_b016 句3 | We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely. | 我们提出了一种新的简单网络架构——Transformer，它完全基于注意力机制，完全摒弃了循环和卷积。 | 准确 | solely 与 entirely 的排除关系均保留。 |
| p001_b016 句5 | Our model achieves 28.4 BLEU on the WMT 2014 Englishto-German translation task, improving over the existing best results, including ensembles, by over 2 BLEU. | 我们的模型在WMT 2014 英语到德语翻译任务上取得了28.4 BLEU，比包括集成模型在内的现有最佳结果提高了超过2 BLEU。 | 准确 | 28.4、超过 2、WMT 2014 和集成模型均对应原文。 |
| p001_b016 句6 | On the WMT 2014 English-to-French translation task, our model establishes a new single-model state-of-the-art BLEU score of 41.8 after training for 3.5 days on eight GPUs, a small fraction of the training costs of the best models from the literature. | 在WMT 2014 英语到法语翻译任务上，我们的模型在八块 GPU 上训练3.5 天后，创下了新的单模型最佳BLEU得分41.8，而训练成本仅为文献中最佳模型的一小部分。 | 准确（语言修订后） | 41.8、3.5 天、八块 GPU 和成本比较均保留；数值与单位完整保留并统一中文化。原始 JSON 中的 `3.5 days` 不回改，本表明确记录修订。 |
| p001_b017 句1–2 | ∗Equal contribution. Listing order is random. | ∗同等贡献。署名顺序为随机排列。 | 准确 | 贡献符号和随机署名说明无遗漏。 |
| p002_b002 句1 | Recurrent neural networks, long short-term memory [13] and gated recurrent [7] neural networks in particular, have been firmly established as state of the art approaches in sequence modeling and transduction problems such as language modeling and machine translation [35, 2, 5]. | 循环神经网络，尤其是长短期记忆[13]和门控循环[7] 神经网络，已被牢固确立为序列建模与转导问题（如语言建模和机器翻译[35, 2, 5]）中的最先进方法。 | 准确 | 三类引用标记及“尤其”限定均保留。 |
| p002_b003 句3 | This inherently sequential nature precludes parallelization within training examples, which becomes critical at longer sequence lengths, as memory constraints limit batching across examples. | 这种固有的顺序性使得训练样本内部无法并行化；在序列较长时，由于内存约束限制了跨样本的批处理，这一点变得尤为关键。 | 准确 | 否定、适用位置和内存因果条件均明确。 |
| p002_b004 句1 | Attention mechanisms have become an integral part of compelling sequence modeling and transduction models in various tasks, allowing modeling of dependencies without regard to their distance in the input or output sequences [2, 19]. | 注意力机制已成为各种任务中强大的序列建模与转导模型不可或缺的一部分，它使得对依赖关系进行建模时无需考虑其在输入或输出序列 [2, 19]中的距离。 | 准确 | without regard 译为无需考虑，引用 [2, 19] 保留。 |
| p002_b005 句2 | The Transformer allows for significantly more parallelization and can reach a new state of the art in translation quality after being trained for as little as twelve hours on eight P100 GPUs. | Transformer允许显著更多的并行化，并且只需在八块P100 GPUs上训练短短十二小时，就能达到新的翻译质量最佳水平。 | 准确 | significantly 与 as little as 均保留，训练时长和硬件数量正确。 |
| p002_b008 句1 | Self-attention, sometimes called intra-attention is an attention mechanism relating different positions of a single sequence in order to compute a representation of the sequence. | 自注意力有时称为内部注意力，是一种注意力机制，它关联单个序列中的不同位置，以计算该序列的表示。 | 准确 | 别名、单个序列和计算目的均一致。 |
| p002_b010 句1 | To the best of our knowledge, however, the Transformer is the first transduction model relying entirely on self-attention to compute representations of its input and output without using sequencealigned RNNs or convolution. | 然而，据我们所知，Transformer是第一个完全依靠自注意力来计算其输入和输出表示的转导模型，而不使用序列对齐的RNN或卷积。 | 准确 | “据我们所知”、首次性、完全依赖和排除条件均保留。 |
| p003_b001 | Figure 1: The Transformer - model architecture. | Figure 1：Transformer——模型架构。 | 准确 | 图号和图题含义完整；保留英文 Figure 是格式选择。 |
| p003_b004_s2 句1、6 | The encoder is composed of a stack of N = 6 identical layers. … all sub-layers … produce outputs of dimension dmodel = 512. | 编码器由 N = 6个相同层堆叠而成。……模型中的所有子层以及嵌入层都产生维度为 dmodel = 512的输出。 | 准确 | 层数、嵌入层和 512 维输出关系一致。 |
| p003_b007 句1–2 | An attention function can be described as mapping a query and a set of key-value pairs to an output, where the query, keys, values, and output are all vectors. The output is computed as a weighted sum | 注意力函数可以描述为将一个查询和一组键值对映射到一个输出，其中查询、键、值和输出都是向量。输出计算为加权和 | 部分（源文未完，已标注） | 首句准确；第二句在第 3 页末未完，未用第 4 页内容补写，保留人工复核项。 |

## 历史反例：机械通过仍可能语义错误

v2 的 `p001_b020` 曾把 `2 Aug 2023` 错译为“2023 年 2 月”。当时数字、占位符、引用和句级源覆盖均通过，但人工抽查发现日“2”被误作月份且月份 `Aug` 丢失。该错误保留在 `benchmark/dev_iteration_v2_result.json`，没有修改历史输出。审阅后版本把完整日期作为原子占位符，本表第 1 句验证了修复后的真实输出。这个反例说明人工抽检不能由机械核验替代，也不能因本轮抽检未再发现错误而宣称全文无误。
