# 文献结构化笔记（合成示意，非正式案例）

## 论文卡片

### 研究问题

- 合成图模型能否在合成测试集上评估？
  - 证据：L1 · p.1 · p1_b002 · p1_s1_b002
    > We evaluate Graph Network (GN) using 100 samples.

### 数据与样本

- Synthetic set；规模：100 samples
  - 证据：L1 · p.1 · p1_b002 · p1_s1_b002
    > We evaluate Graph Network (GN) using 100 samples.

### 方法

- Graph Network；条件：Synthetic evaluation
  - 证据：L2 · p.1 · p1_b002 · p1_s1_b002

### 主要发现

- finding_001；合成示例中的准确率为 92%。；强度：reported
  - 证据：L1 · p.1 · p1_b004 · p1_s2_b004
    > Accuracy was 92% only on the synthetic test set.

### 局限

- 仅使用合成测试集。
  - 证据：L2 · p.1 · p1_b004 · p1_s2_b004

### 结论与方法的前提条件

- `finding_001` 的数值仅适用于合成测试集。；类型：scope；适用于：finding_001
  - 证据：L1 · p.1 · p1_b004 · p1_s2_b004
    > Accuracy was 92% only on the synthetic test set.

## 按原文章节排列的笔记

### 2 Results

- 中文标题：结果
- 结果：合成示例中的准确率为 92%。
- 结论：该数值仅适用于合成测试集。
  - 证据：L1 · p.1 · p1_b004 · p1_s2_b004
    > Accuracy was 92% only on the synthetic test set.

## 可检索知识点

### kp001 Graph Network

- 别名：GN、图网络
- 类型：method
- 定义：合成示例中的图模型。
