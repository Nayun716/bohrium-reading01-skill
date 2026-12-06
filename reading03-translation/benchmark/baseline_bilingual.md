# Attention Is All You Need：第 1–3 页双语翻译

- case_id：`development-arxiv-1706.03762-pages-1-3`
- 状态：`completed`
- 来源：Vaswani et al., *Attention Is All You Need*, arXiv:1706.03762v7（本地 PDF）
- 范围：英文第 1–3 页译为中文；图题与图内标签纳入；参考文献不翻译（本范围内无参考文献表）。
- 段落数：30；每段均附句级对应。
- 模型请求标识：`null`（无法准确获得）；实际耗时：`null`（无法准确获得）。

## 锁定术语表

| 英文 | 中文 |
|---|---|
| Transformer | Transformer |
| attention mechanism | 注意力机制 |
| self-attention | 自注意力 |
| encoder | 编码器 |
| decoder | 解码器 |

# 第 1 页

## `p01-s01` · permission_notice

**英文原文**

Provided proper attribution is provided, Google hereby grants permission to reproduce the tables and figures in this paper solely for use in journalistic or scholarly works.

**中文译文**

在提供适当署名的前提下，Google 特此允许仅为新闻报道或学术作品之用而复制本文中的表格和图。

**句级对应**

- `p01-s01-a01`
  - EN: Provided proper attribution is provided, Google hereby grants permission to reproduce the tables and figures in this paper solely for use in journalistic or scholarly works.
  - ZH: 在提供适当署名的前提下，Google 特此允许仅为新闻报道或学术作品之用而复制本文中的表格和图。

## `p01-s02` · arxiv_stamp

**英文原文**

arXiv:1706.03762v7 [cs.CL] 2 Aug 2023

**中文译文**

arXiv:1706.03762v7 [cs.CL] 2023 年 8 月 2 日

**句级对应**

- `p01-s02-a01`
  - EN: arXiv:1706.03762v7 [cs.CL] 2 Aug 2023
  - ZH: arXiv:1706.03762v7 [cs.CL] 2023 年 8 月 2 日

## `p01-s03` · title

**英文原文**

Attention Is All You Need

**中文译文**

注意力就是你所需要的一切

**句级对应**

- `p01-s03-a01`
  - EN: Attention Is All You Need
  - ZH: 注意力就是你所需要的一切

## `p01-s04` · authors_affiliations

**英文原文**

Ashish Vaswani* — Google Brain — avaswani@google.com
Noam Shazeer* — Google Brain — noam@google.com
Niki Parmar* — Google Research — nikip@google.com
Jakob Uszkoreit* — Google Research — usz@google.com
Llion Jones* — Google Research — llion@google.com
Aidan N. Gomez*† — University of Toronto — aidan@cs.toronto.edu
Łukasz Kaiser* — Google Brain — lukaszkaiser@google.com
Illia Polosukhin*‡ — illia.polosukhin@gmail.com

**中文译文**

Ashish Vaswani* — Google Brain — avaswani@google.com
Noam Shazeer* — Google Brain — noam@google.com
Niki Parmar* — Google Research — nikip@google.com
Jakob Uszkoreit* — Google Research — usz@google.com
Llion Jones* — Google Research — llion@google.com
Aidan N. Gomez*† — 多伦多大学 — aidan@cs.toronto.edu
Łukasz Kaiser* — Google Brain — lukaszkaiser@google.com
Illia Polosukhin*‡ — illia.polosukhin@gmail.com

**句级对应**

- `p01-s04-a01`
  - EN: Ashish Vaswani* — Google Brain — avaswani@google.com
  - ZH: Ashish Vaswani* — Google Brain — avaswani@google.com
- `p01-s04-a02`
  - EN: Noam Shazeer* — Google Brain — noam@google.com
  - ZH: Noam Shazeer* — Google Brain — noam@google.com
- `p01-s04-a03`
  - EN: Niki Parmar* — Google Research — nikip@google.com
  - ZH: Niki Parmar* — Google Research — nikip@google.com
- `p01-s04-a04`
  - EN: Jakob Uszkoreit* — Google Research — usz@google.com
  - ZH: Jakob Uszkoreit* — Google Research — usz@google.com
- `p01-s04-a05`
  - EN: Llion Jones* — Google Research — llion@google.com
  - ZH: Llion Jones* — Google Research — llion@google.com
- `p01-s04-a06`
  - EN: Aidan N. Gomez*† — University of Toronto — aidan@cs.toronto.edu
  - ZH: Aidan N. Gomez*† — 多伦多大学 — aidan@cs.toronto.edu
- `p01-s04-a07`
  - EN: Łukasz Kaiser* — Google Brain — lukaszkaiser@google.com
  - ZH: Łukasz Kaiser* — Google Brain — lukaszkaiser@google.com
- `p01-s04-a08`
  - EN: Illia Polosukhin*‡ — illia.polosukhin@gmail.com
  - ZH: Illia Polosukhin*‡ — illia.polosukhin@gmail.com

> 注：作者姓名、机构品牌名、邮箱及贡献标记按原文保留；仅将 University of Toronto 译为“多伦多大学”。

## `p01-s05` · section_heading

**英文原文**

Abstract

**中文译文**

摘要

**句级对应**

- `p01-s05-a01`
  - EN: Abstract
  - ZH: 摘要

## `p01-s06` · abstract

**英文原文**

The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. The best performing models also connect the encoder and decoder through an attention mechanism. We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely. Experiments on two machine translation tasks show these models to be superior in quality while being more parallelizable and requiring significantly less time to train. Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task, improving over the existing best results, including ensembles, by over 2 BLEU. On the WMT 2014 English-to-French translation task, our model establishes a new single-model state-of-the-art BLEU score of 41.8 after training for 3.5 days on eight GPUs, a small fraction of the training costs of the best models from the literature. We show that the Transformer generalizes well to other tasks by applying it successfully to English constituency parsing both with large and limited training data.

**中文译文**

占主导地位的序列转导模型基于复杂的循环神经网络或卷积神经网络，这些网络包含一个编码器和一个解码器。性能最佳的模型还通过注意力机制连接编码器和解码器。我们提出了一种新的简单网络架构——Transformer，它完全基于注意力机制，彻底摒弃了循环和卷积。在两个机器翻译任务上的实验表明，这些模型不仅质量更优，而且更易于并行化，训练所需时间也显著更少。我们的模型在 WMT 2014 英译德翻译任务上取得了 28.4 BLEU，比现有最佳结果（包括集成模型）提高了 2 BLEU 以上。在 WMT 2014 英译法翻译任务上，我们的模型在 8 块 GPU 上训练 3.5 天后，创下了 41.8 的单模型最新最佳 BLEU 分数，而训练成本仅为文献中最佳模型的一小部分。我们将 Transformer 成功应用于英语成分句法分析，无论训练数据充足还是有限，均表明它能很好地泛化到其他任务。

**句级对应**

- `p01-s06-a01`
  - EN: The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder.
  - ZH: 占主导地位的序列转导模型基于复杂的循环神经网络或卷积神经网络，这些网络包含一个编码器和一个解码器。
- `p01-s06-a02`
  - EN: The best performing models also connect the encoder and decoder through an attention mechanism.
  - ZH: 性能最佳的模型还通过注意力机制连接编码器和解码器。
- `p01-s06-a03`
  - EN: We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely.
  - ZH: 我们提出了一种新的简单网络架构——Transformer，它完全基于注意力机制，彻底摒弃了循环和卷积。
- `p01-s06-a04`
  - EN: Experiments on two machine translation tasks show these models to be superior in quality while being more parallelizable and requiring significantly less time to train.
  - ZH: 在两个机器翻译任务上的实验表明，这些模型不仅质量更优，而且更易于并行化，训练所需时间也显著更少。
- `p01-s06-a05`
  - EN: Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task, improving over the existing best results, including ensembles, by over 2 BLEU.
  - ZH: 我们的模型在 WMT 2014 英译德翻译任务上取得了 28.4 BLEU，比现有最佳结果（包括集成模型）提高了 2 BLEU 以上。
- `p01-s06-a06`
  - EN: On the WMT 2014 English-to-French translation task, our model establishes a new single-model state-of-the-art BLEU score of 41.8 after training for 3.5 days on eight GPUs, a small fraction of the training costs of the best models from the literature.
  - ZH: 在 WMT 2014 英译法翻译任务上，我们的模型在 8 块 GPU 上训练 3.5 天后，创下了 41.8 的单模型最新最佳 BLEU 分数，而训练成本仅为文献中最佳模型的一小部分。
- `p01-s06-a07`
  - EN: We show that the Transformer generalizes well to other tasks by applying it successfully to English constituency parsing both with large and limited training data.
  - ZH: 我们将 Transformer 成功应用于英语成分句法分析，无论训练数据充足还是有限，均表明它能很好地泛化到其他任务。

## `p01-s07` · author_footnote

**英文原文**

*Equal contribution. Listing order is random. Jakob proposed replacing RNNs with self-attention and started the effort to evaluate this idea. Ashish, with Illia, designed and implemented the first Transformer models and has been crucially involved in every aspect of this work. Noam proposed scaled dot-product attention, multi-head attention and the parameter-free position representation and became the other person involved in nearly every detail. Niki designed, implemented, tuned and evaluated countless model variants in our original codebase and tensor2tensor. Llion also experimented with novel model variants, was responsible for our initial codebase, and efficient inference and visualizations. Lukasz and Aidan spent countless long days designing various parts of and implementing tensor2tensor, replacing our earlier codebase, greatly improving results and massively accelerating our research.

**中文译文**

*同等贡献。署名顺序为随机排列。Jakob 提出用自注意力替代 RNN，并启动了评估这一想法的工作。Ashish 与 Illia 设计并实现了首批 Transformer 模型，并深度参与了这项工作的各个方面。Noam 提出了缩放点积注意力、多头注意力和无参数位置表示，并成为另一位几乎参与每个细节的人。Niki 在我们的原始代码库和 tensor2tensor 中设计、实现、调优并评估了无数模型变体。Llion 还试验了新颖的模型变体，并负责我们的初始代码库、高效推理和可视化。Lukasz 和 Aidan 花费了无数个漫长的日夜，设计 tensor2tensor 的各个部分并予以实现；它取代了我们早期的代码库，大幅改善了结果，并极大地加速了我们的研究。

**句级对应**

- `p01-s07-a01`
  - EN: *Equal contribution.
  - ZH: *同等贡献。
- `p01-s07-a02`
  - EN: Listing order is random.
  - ZH: 署名顺序为随机排列。
- `p01-s07-a03`
  - EN: Jakob proposed replacing RNNs with self-attention and started the effort to evaluate this idea.
  - ZH: Jakob 提出用自注意力替代 RNN，并启动了评估这一想法的工作。
- `p01-s07-a04`
  - EN: Ashish, with Illia, designed and implemented the first Transformer models and has been crucially involved in every aspect of this work.
  - ZH: Ashish 与 Illia 设计并实现了首批 Transformer 模型，并深度参与了这项工作的各个方面。
- `p01-s07-a05`
  - EN: Noam proposed scaled dot-product attention, multi-head attention and the parameter-free position representation and became the other person involved in nearly every detail.
  - ZH: Noam 提出了缩放点积注意力、多头注意力和无参数位置表示，并成为另一位几乎参与每个细节的人。
- `p01-s07-a06`
  - EN: Niki designed, implemented, tuned and evaluated countless model variants in our original codebase and tensor2tensor.
  - ZH: Niki 在我们的原始代码库和 tensor2tensor 中设计、实现、调优并评估了无数模型变体。
- `p01-s07-a07`
  - EN: Llion also experimented with novel model variants, was responsible for our initial codebase, and efficient inference and visualizations.
  - ZH: Llion 还试验了新颖的模型变体，并负责我们的初始代码库、高效推理和可视化。
- `p01-s07-a08`
  - EN: Lukasz and Aidan spent countless long days designing various parts of and implementing tensor2tensor, replacing our earlier codebase, greatly improving results and massively accelerating our research.
  - ZH: Lukasz 和 Aidan 花费了无数个漫长的日夜，设计 tensor2tensor 的各个部分并予以实现；它取代了我们早期的代码库，大幅改善了结果，并极大地加速了我们的研究。

## `p01-s08` · author_footnote

**英文原文**

†Work performed while at Google Brain.

**中文译文**

†该工作于在 Google Brain 期间完成。

**句级对应**

- `p01-s08-a01`
  - EN: †Work performed while at Google Brain.
  - ZH: †该工作于在 Google Brain 期间完成。

## `p01-s09` · author_footnote

**英文原文**

‡Work performed while at Google Research.

**中文译文**

‡该工作于在 Google Research 期间完成。

**句级对应**

- `p01-s09-a01`
  - EN: ‡Work performed while at Google Research.
  - ZH: ‡该工作于在 Google Research 期间完成。

## `p01-s10` · conference_footer

**英文原文**

31st Conference on Neural Information Processing Systems (NIPS 2017), Long Beach, CA, USA.

**中文译文**

第 31 届神经信息处理系统大会（NIPS 2017），美国加利福尼亚州长滩。

**句级对应**

- `p01-s10-a01`
  - EN: 31st Conference on Neural Information Processing Systems (NIPS 2017), Long Beach, CA, USA.
  - ZH: 第 31 届神经信息处理系统大会（NIPS 2017），美国加利福尼亚州长滩。

# 第 2 页

## `p02-s01` · section_heading

**英文原文**

1 Introduction

**中文译文**

1 引言

**句级对应**

- `p02-s01-a01`
  - EN: 1 Introduction
  - ZH: 1 引言

## `p02-s02` · body

**英文原文**

Recurrent neural networks, long short-term memory [13] and gated recurrent [7] neural networks in particular, have been firmly established as state of the art approaches in sequence modeling and transduction problems such as language modeling and machine translation [35, 2, 5]. Numerous efforts have since continued to push the boundaries of recurrent language models and encoder-decoder architectures [38, 24, 15].

**中文译文**

循环神经网络，尤其是长短期记忆网络 [13] 和门控循环神经网络 [7]，已被牢固确立为序列建模与转导问题中的最新最佳方法，例如语言建模和机器翻译 [35, 2, 5]。此后，大量研究不断拓展循环语言模型和编码器-解码器架构的边界 [38, 24, 15]。

**句级对应**

- `p02-s02-a01`
  - EN: Recurrent neural networks, long short-term memory [13] and gated recurrent [7] neural networks in particular, have been firmly established as state of the art approaches in sequence modeling and transduction problems such as language modeling and machine translation [35, 2, 5].
  - ZH: 循环神经网络，尤其是长短期记忆网络 [13] 和门控循环神经网络 [7]，已被牢固确立为序列建模与转导问题中的最新最佳方法，例如语言建模和机器翻译 [35, 2, 5]。
- `p02-s02-a02`
  - EN: Numerous efforts have since continued to push the boundaries of recurrent language models and encoder-decoder architectures [38, 24, 15].
  - ZH: 此后，大量研究不断拓展循环语言模型和编码器-解码器架构的边界 [38, 24, 15]。

## `p02-s03` · body

**英文原文**

Recurrent models typically factor computation along the symbol positions of the input and output sequences. Aligning the positions to steps in computation time, they generate a sequence of hidden states h_t, as a function of the previous hidden state h_{t-1} and the input for position t. This inherently sequential nature precludes parallelization within training examples, which becomes critical at longer sequence lengths, as memory constraints limit batching across examples. Recent work has achieved significant improvements in computational efficiency through factorization tricks [21] and conditional computation [32], while also improving model performance in case of the latter. The fundamental constraint of sequential computation, however, remains.

**中文译文**

循环模型通常沿输入和输出序列的符号位置分解计算。它们将位置与计算时间步对齐，根据先前的隐藏状态 h_{t-1} 和位置 t 的输入，生成一个隐藏状态序列 h_t。这种固有的顺序特性使得训练样本内部无法并行化；当序列较长时，由于内存约束限制了跨样本的批处理，这一问题会变得至关重要。近期研究通过分解技巧 [21] 和条件计算 [32] 显著提高了计算效率，后者还改善了模型性能。然而，顺序计算这一根本约束依然存在。

**句级对应**

- `p02-s03-a01`
  - EN: Recurrent models typically factor computation along the symbol positions of the input and output sequences.
  - ZH: 循环模型通常沿输入和输出序列的符号位置分解计算。
- `p02-s03-a02`
  - EN: Aligning the positions to steps in computation time, they generate a sequence of hidden states h_t, as a function of the previous hidden state h_{t-1} and the input for position t.
  - ZH: 它们将位置与计算时间步对齐，根据先前的隐藏状态 h_{t-1} 和位置 t 的输入，生成一个隐藏状态序列 h_t。
- `p02-s03-a03`
  - EN: This inherently sequential nature precludes parallelization within training examples, which becomes critical at longer sequence lengths, as memory constraints limit batching across examples.
  - ZH: 这种固有的顺序特性使得训练样本内部无法并行化；当序列较长时，由于内存约束限制了跨样本的批处理，这一问题会变得至关重要。
- `p02-s03-a04`
  - EN: Recent work has achieved significant improvements in computational efficiency through factorization tricks [21] and conditional computation [32], while also improving model performance in case of the latter.
  - ZH: 近期研究通过分解技巧 [21] 和条件计算 [32] 显著提高了计算效率，后者还改善了模型性能。
- `p02-s03-a05`
  - EN: The fundamental constraint of sequential computation, however, remains.
  - ZH: 然而，顺序计算这一根本约束依然存在。

## `p02-s04` · body

**英文原文**

Attention mechanisms have become an integral part of compelling sequence modeling and transduction models in various tasks, allowing modeling of dependencies without regard to their distance in the input or output sequences [2, 19]. In all but a few cases [27], however, such attention mechanisms are used in conjunction with a recurrent network.

**中文译文**

注意力机制已成为各种任务中性能出色的序列建模与转导模型不可或缺的组成部分，它能够对依赖关系进行建模，而不考虑这些依赖在输入或输出序列中的距离 [2, 19]。然而，除少数情况 [27] 外，这类注意力机制都与循环网络结合使用。

**句级对应**

- `p02-s04-a01`
  - EN: Attention mechanisms have become an integral part of compelling sequence modeling and transduction models in various tasks, allowing modeling of dependencies without regard to their distance in the input or output sequences [2, 19].
  - ZH: 注意力机制已成为各种任务中性能出色的序列建模与转导模型不可或缺的组成部分，它能够对依赖关系进行建模，而不考虑这些依赖在输入或输出序列中的距离 [2, 19]。
- `p02-s04-a02`
  - EN: In all but a few cases [27], however, such attention mechanisms are used in conjunction with a recurrent network.
  - ZH: 然而，除少数情况 [27] 外，这类注意力机制都与循环网络结合使用。

## `p02-s05` · body

**英文原文**

In this work we propose the Transformer, a model architecture eschewing recurrence and instead relying entirely on an attention mechanism to draw global dependencies between input and output. The Transformer allows for significantly more parallelization and can reach a new state of the art in translation quality after being trained for as little as twelve hours on eight P100 GPUs.

**中文译文**

在本研究中，我们提出 Transformer，这是一种摒弃循环、转而完全依赖注意力机制来建立输入与输出之间全局依赖关系的模型架构。Transformer 能够实现显著更高的并行度，并且只需在 8 块 P100 GPU 上训练 12 小时，就能在翻译质量上达到新的最佳水平。

**句级对应**

- `p02-s05-a01`
  - EN: In this work we propose the Transformer, a model architecture eschewing recurrence and instead relying entirely on an attention mechanism to draw global dependencies between input and output.
  - ZH: 在本研究中，我们提出 Transformer，这是一种摒弃循环、转而完全依赖注意力机制来建立输入与输出之间全局依赖关系的模型架构。
- `p02-s05-a02`
  - EN: The Transformer allows for significantly more parallelization and can reach a new state of the art in translation quality after being trained for as little as twelve hours on eight P100 GPUs.
  - ZH: Transformer 能够实现显著更高的并行度，并且只需在 8 块 P100 GPU 上训练 12 小时，就能在翻译质量上达到新的最佳水平。

## `p02-s06` · section_heading

**英文原文**

2 Background

**中文译文**

2 背景

**句级对应**

- `p02-s06-a01`
  - EN: 2 Background
  - ZH: 2 背景

## `p02-s07` · body

**英文原文**

The goal of reducing sequential computation also forms the foundation of the Extended Neural GPU [16], ByteNet [18] and ConvS2S [9], all of which use convolutional neural networks as basic building block, computing hidden representations in parallel for all input and output positions. In these models, the number of operations required to relate signals from two arbitrary input or output positions grows in the distance between positions, linearly for ConvS2S and logarithmically for ByteNet. This makes it more difficult to learn dependencies between distant positions [12]. In the Transformer this is reduced to a constant number of operations, albeit at the cost of reduced effective resolution due to averaging attention-weighted positions, an effect we counteract with Multi-Head Attention as described in section 3.2.

**中文译文**

减少顺序计算这一目标也构成了 Extended Neural GPU [16]、ByteNet [18] 和 ConvS2S [9] 的基础；这些模型均以卷积神经网络作为基本构建模块，并行计算所有输入和输出位置的隐藏表示。在这些模型中，关联任意两个输入或输出位置的信号所需的操作次数随位置间距离增长：ConvS2S 为线性增长，ByteNet 为对数增长。这使得学习相距较远位置之间的依赖关系更加困难 [12]。在 Transformer 中，这一操作次数被降为常数，但代价是由于对注意力加权的位置取平均而降低了有效分辨率；我们通过第 3.2 节所述的多头注意力来抵消这一影响。

**句级对应**

- `p02-s07-a01`
  - EN: The goal of reducing sequential computation also forms the foundation of the Extended Neural GPU [16], ByteNet [18] and ConvS2S [9], all of which use convolutional neural networks as basic building block, computing hidden representations in parallel for all input and output positions.
  - ZH: 减少顺序计算这一目标也构成了 Extended Neural GPU [16]、ByteNet [18] 和 ConvS2S [9] 的基础；这些模型均以卷积神经网络作为基本构建模块，并行计算所有输入和输出位置的隐藏表示。
- `p02-s07-a02`
  - EN: In these models, the number of operations required to relate signals from two arbitrary input or output positions grows in the distance between positions, linearly for ConvS2S and logarithmically for ByteNet.
  - ZH: 在这些模型中，关联任意两个输入或输出位置的信号所需的操作次数随位置间距离增长：ConvS2S 为线性增长，ByteNet 为对数增长。
- `p02-s07-a03`
  - EN: This makes it more difficult to learn dependencies between distant positions [12].
  - ZH: 这使得学习相距较远位置之间的依赖关系更加困难 [12]。
- `p02-s07-a04`
  - EN: In the Transformer this is reduced to a constant number of operations, albeit at the cost of reduced effective resolution due to averaging attention-weighted positions, an effect we counteract with Multi-Head Attention as described in section 3.2.
  - ZH: 在 Transformer 中，这一操作次数被降为常数，但代价是由于对注意力加权的位置取平均而降低了有效分辨率；我们通过第 3.2 节所述的多头注意力来抵消这一影响。

## `p02-s08` · body

**英文原文**

Self-attention, sometimes called intra-attention is an attention mechanism relating different positions of a single sequence in order to compute a representation of the sequence. Self-attention has been used successfully in a variety of tasks including reading comprehension, abstractive summarization, textual entailment and learning task-independent sentence representations [4, 27, 28, 22].

**中文译文**

自注意力有时也称为内部注意力，是一种将单个序列中不同位置关联起来、以计算该序列表示的注意力机制。自注意力已成功应用于多种任务，包括阅读理解、生成式摘要、文本蕴含以及学习与任务无关的句子表示 [4, 27, 28, 22]。

**句级对应**

- `p02-s08-a01`
  - EN: Self-attention, sometimes called intra-attention is an attention mechanism relating different positions of a single sequence in order to compute a representation of the sequence.
  - ZH: 自注意力有时也称为内部注意力，是一种将单个序列中不同位置关联起来、以计算该序列表示的注意力机制。
- `p02-s08-a02`
  - EN: Self-attention has been used successfully in a variety of tasks including reading comprehension, abstractive summarization, textual entailment and learning task-independent sentence representations [4, 27, 28, 22].
  - ZH: 自注意力已成功应用于多种任务，包括阅读理解、生成式摘要、文本蕴含以及学习与任务无关的句子表示 [4, 27, 28, 22]。

## `p02-s09` · body

**英文原文**

End-to-end memory networks are based on a recurrent attention mechanism instead of sequence-aligned recurrence and have been shown to perform well on simple-language question answering and language modeling tasks [34].

**中文译文**

端到端记忆网络基于循环注意力机制，而非与序列对齐的循环；已有研究表明，它在简单语言问答和语言建模任务上表现良好 [34]。

**句级对应**

- `p02-s09-a01`
  - EN: End-to-end memory networks are based on a recurrent attention mechanism instead of sequence-aligned recurrence and have been shown to perform well on simple-language question answering and language modeling tasks [34].
  - ZH: 端到端记忆网络基于循环注意力机制，而非与序列对齐的循环；已有研究表明，它在简单语言问答和语言建模任务上表现良好 [34]。

## `p02-s10` · body

**英文原文**

To the best of our knowledge, however, the Transformer is the first transduction model relying entirely on self-attention to compute representations of its input and output without using sequence-aligned RNNs or convolution. In the following sections, we will describe the Transformer, motivate self-attention and discuss its advantages over models such as [17, 18] and [9].

**中文译文**

然而，据我们所知，Transformer 是首个完全依赖自注意力来计算其输入和输出表示的转导模型，不使用与序列对齐的 RNN 或卷积。在以下各节中，我们将介绍 Transformer，说明采用自注意力的原因，并讨论它相较于 [17, 18] 和 [9] 等模型的优势。

**句级对应**

- `p02-s10-a01`
  - EN: To the best of our knowledge, however, the Transformer is the first transduction model relying entirely on self-attention to compute representations of its input and output without using sequence-aligned RNNs or convolution.
  - ZH: 然而，据我们所知，Transformer 是首个完全依赖自注意力来计算其输入和输出表示的转导模型，不使用与序列对齐的 RNN 或卷积。
- `p02-s10-a02`
  - EN: In the following sections, we will describe the Transformer, motivate self-attention and discuss its advantages over models such as [17, 18] and [9].
  - ZH: 在以下各节中，我们将介绍 Transformer，说明采用自注意力的原因，并讨论它相较于 [17, 18] 和 [9] 等模型的优势。

## `p02-s11` · section_heading

**英文原文**

3 Model Architecture

**中文译文**

3 模型架构

**句级对应**

- `p02-s11-a01`
  - EN: 3 Model Architecture
  - ZH: 3 模型架构

## `p02-s12` · body

**英文原文**

Most competitive neural sequence transduction models have an encoder-decoder structure [5, 2, 35]. Here, the encoder maps an input sequence of symbol representations (x_1, ..., x_n) to a sequence of continuous representations z = (z_1, ..., z_n). Given z, the decoder then generates an output sequence (y_1, ..., y_m) of symbols one element at a time. At each step the model is auto-regressive [10], consuming the previously generated symbols as additional input when generating the next.

**中文译文**

大多数具有竞争力的神经序列转导模型都采用编码器-解码器结构 [5, 2, 35]。其中，编码器将符号表示的输入序列 (x_1, ..., x_n) 映射为连续表示序列 z = (z_1, ..., z_n)。给定 z，解码器随后每次生成一个元素，逐步产生符号输出序列 (y_1, ..., y_m)。在每一步，模型都是自回归的 [10]，在生成下一个符号时，将先前生成的符号作为额外输入。

**句级对应**

- `p02-s12-a01`
  - EN: Most competitive neural sequence transduction models have an encoder-decoder structure [5, 2, 35].
  - ZH: 大多数具有竞争力的神经序列转导模型都采用编码器-解码器结构 [5, 2, 35]。
- `p02-s12-a02`
  - EN: Here, the encoder maps an input sequence of symbol representations (x_1, ..., x_n) to a sequence of continuous representations z = (z_1, ..., z_n).
  - ZH: 其中，编码器将符号表示的输入序列 (x_1, ..., x_n) 映射为连续表示序列 z = (z_1, ..., z_n)。
- `p02-s12-a03`
  - EN: Given z, the decoder then generates an output sequence (y_1, ..., y_m) of symbols one element at a time.
  - ZH: 给定 z，解码器随后每次生成一个元素，逐步产生符号输出序列 (y_1, ..., y_m)。
- `p02-s12-a04`
  - EN: At each step the model is auto-regressive [10], consuming the previously generated symbols as additional input when generating the next.
  - ZH: 在每一步，模型都是自回归的 [10]，在生成下一个符号时，将先前生成的符号作为额外输入。

# 第 3 页

## `p03-s01` · figure_caption

**英文原文**

Figure 1: The Transformer - model architecture.

**中文译文**

图 1：Transformer——模型架构。

**句级对应**

- `p03-s01-a01`
  - EN: Figure 1: The Transformer - model architecture.
  - ZH: 图 1：Transformer——模型架构。

## `p03-s02` · figure_labels

**英文原文**

Output Probabilities; Softmax; Linear; Add & Norm; Feed Forward; Multi-Head Attention; Masked Multi-Head Attention; N×; Positional Encoding; Input Embedding; Output Embedding; Inputs; Outputs (shifted right).

**中文译文**

输出概率；Softmax；线性层；相加并归一化；前馈网络；多头注意力；掩码多头注意力；N×；位置编码；输入嵌入；输出嵌入；输入；输出（右移）。

**句级对应**

- `p03-s02-a01`
  - EN: Output Probabilities; Softmax; Linear; Add & Norm; Feed Forward; Multi-Head Attention; Masked Multi-Head Attention; N×; Positional Encoding; Input Embedding; Output Embedding; Inputs; Outputs (shifted right).
  - ZH: 输出概率；Softmax；线性层；相加并归一化；前馈网络；多头注意力；掩码多头注意力；N×；位置编码；输入嵌入；输出嵌入；输入；输出（右移）。

> 注：图内重复标签合并列出一次；N× 保留不变。

## `p03-s03` · body

**英文原文**

The Transformer follows this overall architecture using stacked self-attention and point-wise, fully connected layers for both the encoder and decoder, shown in the left and right halves of Figure 1, respectively.

**中文译文**

Transformer 采用这一总体架构，其编码器和解码器均使用堆叠的自注意力层和逐位置全连接层，分别如图 1 的左半部分和右半部分所示。

**句级对应**

- `p03-s03-a01`
  - EN: The Transformer follows this overall architecture using stacked self-attention and point-wise, fully connected layers for both the encoder and decoder, shown in the left and right halves of Figure 1, respectively.
  - ZH: Transformer 采用这一总体架构，其编码器和解码器均使用堆叠的自注意力层和逐位置全连接层，分别如图 1 的左半部分和右半部分所示。

## `p03-s04` · section_heading

**英文原文**

3.1 Encoder and Decoder Stacks

**中文译文**

3.1 编码器和解码器堆栈

**句级对应**

- `p03-s04-a01`
  - EN: 3.1 Encoder and Decoder Stacks
  - ZH: 3.1 编码器和解码器堆栈

## `p03-s05` · body

**英文原文**

Encoder: The encoder is composed of a stack of N = 6 identical layers. Each layer has two sub-layers. The first is a multi-head self-attention mechanism, and the second is a simple, position-wise fully connected feed-forward network. We employ a residual connection [11] around each of the two sub-layers, followed by layer normalization [1]. That is, the output of each sub-layer is LayerNorm(x + Sublayer(x)), where Sublayer(x) is the function implemented by the sub-layer itself. To facilitate these residual connections, all sub-layers in the model, as well as the embedding layers, produce outputs of dimension d_model = 512.

**中文译文**

编码器：编码器由 N = 6 个相同层堆叠而成。每层包含两个子层。第一个子层是多头自注意力机制，第二个子层是简单的逐位置全连接前馈网络。我们在两个子层的每一个周围都采用残差连接 [11]，随后进行层归一化 [1]。也就是说，每个子层的输出为 LayerNorm(x + Sublayer(x))，其中 Sublayer(x) 是子层自身实现的函数。为便于实现这些残差连接，模型中的所有子层以及嵌入层均产生维度为 d_model = 512 的输出。

**句级对应**

- `p03-s05-a01`
  - EN: Encoder: The encoder is composed of a stack of N = 6 identical layers.
  - ZH: 编码器：编码器由 N = 6 个相同层堆叠而成。
- `p03-s05-a02`
  - EN: Each layer has two sub-layers.
  - ZH: 每层包含两个子层。
- `p03-s05-a03`
  - EN: The first is a multi-head self-attention mechanism, and the second is a simple, position-wise fully connected feed-forward network.
  - ZH: 第一个子层是多头自注意力机制，第二个子层是简单的逐位置全连接前馈网络。
- `p03-s05-a04`
  - EN: We employ a residual connection [11] around each of the two sub-layers, followed by layer normalization [1].
  - ZH: 我们在两个子层的每一个周围都采用残差连接 [11]，随后进行层归一化 [1]。
- `p03-s05-a05`
  - EN: That is, the output of each sub-layer is LayerNorm(x + Sublayer(x)), where Sublayer(x) is the function implemented by the sub-layer itself.
  - ZH: 也就是说，每个子层的输出为 LayerNorm(x + Sublayer(x))，其中 Sublayer(x) 是子层自身实现的函数。
- `p03-s05-a06`
  - EN: To facilitate these residual connections, all sub-layers in the model, as well as the embedding layers, produce outputs of dimension d_model = 512.
  - ZH: 为便于实现这些残差连接，模型中的所有子层以及嵌入层均产生维度为 d_model = 512 的输出。

## `p03-s06` · body

**英文原文**

Decoder: The decoder is also composed of a stack of N = 6 identical layers. In addition to the two sub-layers in each encoder layer, the decoder inserts a third sub-layer, which performs multi-head attention over the output of the encoder stack. Similar to the encoder, we employ residual connections around each of the sub-layers, followed by layer normalization. We also modify the self-attention sub-layer in the decoder stack to prevent positions from attending to subsequent positions. This masking, combined with fact that the output embeddings are offset by one position, ensures that the predictions for position i can depend only on the known outputs at positions less than i.

**中文译文**

解码器：解码器同样由 N = 6 个相同层堆叠而成。除每个编码器层中的两个子层外，解码器还插入第三个子层，对编码器堆栈的输出执行多头注意力。与编码器类似，我们在每个子层周围采用残差连接，随后进行层归一化。我们还修改了解码器堆栈中的自注意力子层，以防止各位置关注其后续位置。这种掩码与输出嵌入偏移一个位置这一事实相结合，确保位置 i 的预测只能依赖于小于 i 的各位置上的已知输出。

**句级对应**

- `p03-s06-a01`
  - EN: Decoder: The decoder is also composed of a stack of N = 6 identical layers.
  - ZH: 解码器：解码器同样由 N = 6 个相同层堆叠而成。
- `p03-s06-a02`
  - EN: In addition to the two sub-layers in each encoder layer, the decoder inserts a third sub-layer, which performs multi-head attention over the output of the encoder stack.
  - ZH: 除每个编码器层中的两个子层外，解码器还插入第三个子层，对编码器堆栈的输出执行多头注意力。
- `p03-s06-a03`
  - EN: Similar to the encoder, we employ residual connections around each of the sub-layers, followed by layer normalization.
  - ZH: 与编码器类似，我们在每个子层周围采用残差连接，随后进行层归一化。
- `p03-s06-a04`
  - EN: We also modify the self-attention sub-layer in the decoder stack to prevent positions from attending to subsequent positions.
  - ZH: 我们还修改了解码器堆栈中的自注意力子层，以防止各位置关注其后续位置。
- `p03-s06-a05`
  - EN: This masking, combined with fact that the output embeddings are offset by one position, ensures that the predictions for position i can depend only on the known outputs at positions less than i.
  - ZH: 这种掩码与输出嵌入偏移一个位置这一事实相结合，确保位置 i 的预测只能依赖于小于 i 的各位置上的已知输出。

## `p03-s07` · section_heading

**英文原文**

3.2 Attention

**中文译文**

3.2 注意力

**句级对应**

- `p03-s07-a01`
  - EN: 3.2 Attention
  - ZH: 3.2 注意力

## `p03-s08` · body_page_boundary_fragment

**英文原文**

An attention function can be described as mapping a query and a set of key-value pairs to an output, where the query, keys, values, and output are all vectors. The output is computed as a weighted sum

**中文译文**

注意力函数可以描述为将一个查询和一组键值对映射到一个输出，其中查询、键、值和输出均为向量。输出计算为加权和

**句级对应**

- `p03-s08-a01`
  - EN: An attention function can be described as mapping a query and a set of key-value pairs to an output, where the query, keys, values, and output are all vectors.
  - ZH: 注意力函数可以描述为将一个查询和一组键值对映射到一个输出，其中查询、键、值和输出均为向量。
- `p03-s08-a02`
  - EN: The output is computed as a weighted sum
  - ZH: 输出计算为加权和

> 注：第二句在第 3 页末尾尚未结束，续文位于第 4 页，不在本次翻译范围内；未擅自补译。

# 公式清单

第 1–3 页没有带编号的独立公式；页内公式和符号如下，译文中均保持原样。

| formula_id | 页码 | seg_id | 原文/公式 | 公式编号 |
|---|---:|---|---|---|
| f-p02-01 | 2 | p02-s03 | `h_t` | 无 |
| f-p02-02 | 2 | p02-s03 | `h_{t-1}` | 无 |
| f-p02-03 | 2 | p02-s03 | `t` | 无 |
| f-p02-04 | 2 | p02-s12 | `(x_1, ..., x_n)` | 无 |
| f-p02-05 | 2 | p02-s12 | `z = (z_1, ..., z_n)` | 无 |
| f-p02-06 | 2 | p02-s12 | `(y_1, ..., y_m)` | 无 |
| f-p03-01 | 3 | p03-s05 | `N = 6` | 无 |
| f-p03-02 | 3 | p03-s05 | `LayerNorm(x + Sublayer(x))` | 无 |
| f-p03-03 | 3 | p03-s05 | `Sublayer(x)` | 无 |
| f-p03-04 | 3 | p03-s05 | `d_model = 512` | 无 |
| f-p03-05 | 3 | p03-s06 | `N = 6` | 无 |
| f-p03-06 | 3 | p03-s06 | `i` | 无 |

# 参考文献说明

`references: []`。第 1–3 页不含参考文献表；正文中的 [13]、[35, 2, 5] 等引用标记均原样保留，未翻译或改动。

# 不确定性与人工复核

- `p03-s08`：第 3 页末尾的 “The output is computed as a weighted sum” 是跨页未完句；本译文仅翻译该页已有文字，未补入第 4 页内容。
