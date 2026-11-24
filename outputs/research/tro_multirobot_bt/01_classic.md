# 第 1 条线：理论根基 + 奠基工作（经典，约 1998–2022）

**主题**：IEEE Transactions on Robotics (T-RO) 上关于多机器人行为树 / 多机器人行为规划的论文调研
**负责范围**：理论根基 + 奠基工作（经典）
**调研日期**：2026-11-10
**本文件条目数**：34 条

## 口径（严格遵守）

- `[TRO]` = 正式发表在 IEEE Transactions on Robotics（2004 年后），或其前身 IEEE Transactions on Robotics and Automation (T-RA, 1985–2004)。已录用 / Early Access 单独注明。
- `[RAL]` = IEEE Robotics and Automation Letters，**不是 T-RO**。
- `[OTHER]` = ICRA / IROS / ISR / CASE / IJRR / Autonomous Robots / RAS / Proc. IEEE / Annual Review / AAAI / AIAA / IEEE TASE / IEEE TSE / IEEE Trans. Games / IEEE Control Systems Letters / arXiv 专著等。
- T-RO 与 IEEE Trans. on Automation Science and Engineering (TASE) 是**不同期刊**；本线明确把 TASE、TSE 论文标为 `[OTHER]` 并作为错标警示。
- 2025–2026 的条目若只有 arXiv 预印本，绝不写成「已发表于 T-RO」。本线按同一纪律处理所有 arXiv 预印本（例如 arXiv:1502.02960）。

---

## 一、用户稿件的三条重点核查结论（先给答案）

**核查 1 — Colledanchise & Ögren, "How Behavior Trees Modularize Hybrid Control Systems ..."**
卷期页与年份**正确值是 IEEE T-RO 33(2):372–389, 2017（April 2017）**，作者 Michele Colledanchise、Petter Ögren，DOI `10.1109/TRO.2016.2633567`。
稿件「2016/2017 混用」有明确来源：① DOI 号里带 `2016`；② Google Scholar 把发表日期记为 `2016/12/19`，那是 IEEE Xplore **Early Access（online first）** 日期；③ KTH DiVA 的正式题录写 `2017, Vol. 33, no 2, p. 372-389`；④ dblp 期刊题录 `journals/trob/ColledanchiseO17` 明确 `volume 33, number 2, pages 372-389, year 2017`。
**结论：正式引用年份应统一写 2017；若写 2016 必须注明是 Early Access。**

**核查 2 — "Handling Concurrency in Behavior Trees", arXiv:2110.11813**
**确实发表于 T-RO 正刊**：Michele Colledanchise、Lorenzo Natale（**注意：作者是 Natale，不是 Ögren**），IEEE Transactions on Robotics **38(4):2557–2576, 2022**，DOI `10.1109/TRO.2021.3125863`。dblp `journals/trob/ColledanchiseN22` 与作者主页（L. Natale research page）、KAIST/多方题录一致。arXiv abs 页写 `Journal reference: IEEE Transactions on Robotics, 2021`，Comments 写 "preprint version accepted to be published in IEEE Transaction on Robotics" —— 2021 是 **Early Access / 录用年**，正式卷期是 2022 年 8 月（Vol. 38, No. 4）。
**用户本地 PDF 文件名标注为 TRO 是正确的**，但年份若按 arXiv 写成 2021 属于「把 Early Access 当正式卷期」。
另有一条关键链条：arXiv abs 的 admin note 写明 "text overlap with arXiv:1908.01539"，后者是 IROS 2019 会议论文 "Analysis and Exploitation of Synchronized Parallel Executions in Behavior Trees"（pp. 6399–6406）—— 即 T-RO 2022 是 IROS 2019 的期刊扩展版。本线已把两者分别收录并标 `[OTHER]` / `[TRO]`。

**核查 3 — "Improving the Parallel Execution of Behavior Trees", arXiv:1809.04898**
**不是 T-RO**。真实 venue 是 **2018 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS 2018), pp. 7103–7110**，DOI `10.1109/IROS.2018.8593504`。arXiv abs 页 `Journal reference` 字段明确写 "2018 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)"，ACM DL 题录给出页码 7103–7110。**标 `[OTHER]`**。用户怀疑正确。
（它提出 Concurrent BTs / CBTs，是 T-RO 2022 "Handling Concurrency" 的前序工作，但本身是会议论文。）

**另需注意的错标高发点**：IEEE T-RO 上标题含 "behavior tree" 的论文极少，反倒是 IEEE **RA-L**（`On the Implementation of Behavior Trees in Robotics` 2021、Biggar & Zamani 2020、Biggar et al. 2021）、IEEE **TASE**（Styrud et al. 2026）、IEEE **TSE**（Ghzouli et al. 2023）上有多篇，最容易被误写成 T-RO。

---

## 二、文献清单（34 条）

> 字段顺序：标题｜作者（全名，按原文顺序）｜年月｜venue｜TRO 标签｜一句话贡献（中文 ≤40 字）｜架构标签｜是否多机器人｜是否真机｜证据 URL｜核实状态
> 条目块之间用 `---` 分隔。「是否真机」取「是 / 否 / 仅仿真 / 待核实」；纯理论、综述、专著记「否」；无法从一手材料判定记「待核实」，绝不臆测。

### A 组：T-RO 正刊上 Behavior Tree 核心论文（4 条）

---
```text
标题｜How Behavior Trees Modularize Hybrid Control Systems and Generalize Sequential Behavior Compositions, the Subsumption Architecture, and Decision Trees
作者｜Michele Colledanchise, Petter Ögren
年月｜2017-04（Early Access 2016-12-19）
venue｜IEEE Transactions on Robotics 33(2):372-389
TRO标签｜[TRO]
一句话贡献｜证明 BT 泛化顺序行为组合、包容架构与决策树，统一混合系统切换结构。
架构标签｜BT / 混合系统
是否多机器人｜否
是否真机｜否（纯理论分析 + 示例）
证据 URL｜https://dblp.org/rec/journals/trob/ColledanchiseO17 ; https://doi.org/10.1109/TRO.2016.2633567 ; http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:40301
核实状态｜一手核实（dblp 期刊题录 + KTH DiVA + DOI；正式年份 2017，2016 仅为 Early Access/DOI 号）
```
---
```text
标题｜Handling Concurrency in Behavior Trees
作者｜Michele Colledanchise, Lorenzo Natale
年月｜2022-08（Early Access / 录用 2021；arXiv 投稿 2021-10-22）
venue｜IEEE Transactions on Robotics 38(4):2557-2576；预印本 arXiv:2110.11813
TRO标签｜[TRO]
一句话贡献｜提出两类新节点解决 BT 并行组合的并发冲突，并给出执行性能度量。
架构标签｜BT / 并发
是否多机器人｜否（并发节点，非多机器人系统）
是否真机｜是（仿真统计 + 真机实验，arXiv 摘要明确 "in both simulations and the real world"）
证据 URL｜https://dblp.org/rec/journals/trob/ColledanchiseN22 ; https://arxiv.org/abs/2110.11813 ; https://doi.org/10.1109/TRO.2021.3125863
核实状态｜一手核实（dblp + arXiv abs + DOI；作者为 Natale 非 Ögren；2021 为 Early Access，正式卷期 2022）
```
---
```text
标题｜Active Inference and Behavior Trees for Reactive Action Planning and Execution in Robotics
作者｜Corrado Pezzato, Carlos Hernández Corbato, Stefan Bonhof, Martijn Wisse
年月｜2023-04（DOI 号含 2022，为 Early Access）
venue｜IEEE Transactions on Robotics 39(2):1050-1069
TRO标签｜[TRO]
一句话贡献｜把主动推理与 BT 结合，实现反应式动作规划与执行。
架构标签｜BT / 主动推理
是否多机器人｜否
是否真机｜待核实（本次仅取得 dblp 期刊题录，未读到正文实验部分）
证据 URL｜https://dblp.org/rec/journals/trob/PezzatoCBW23 ; https://doi.org/10.1109/TRO.2022.3226144
核实状态｜一手核实题录（dblp API 返回卷期页/DOI）；实验细节待核实
```
---
```text
标题｜KT-BT: A Framework for Knowledge Transfer Through Behavior Trees in Multirobot Systems
作者｜Sanjay Sarma Oruganti Venkata, Ramviyas Parasuraman, Ramana M. Pidaparti
年月｜2023-10
venue｜IEEE Transactions on Robotics 39(5):4114-4130
TRO标签｜[TRO]
一句话贡献｜提出 KT-BT 框架，用 BT 在多机器人之间迁移行为知识。
架构标签｜BT / 知识迁移
是否多机器人｜是
是否真机｜待核实（本次仅取得 dblp 期刊题录）
证据 URL｜https://dblp.org/rec/journals/trob/VenkataPP23 ; https://doi.org/10.1109/TRO.2023.3290449
核实状态｜一手核实题录（dblp API 返回卷期页/DOI）；实验细节待核实
```
---

> A 组说明：第 3、4 条为 2023 年，超出本线「经典 2000–2022」主体区间，但它们是 T-RO 正刊上**仅有的多机器人/规划向 BT 论文**，作为「本线边界 + 第 2 条线接口」收录，供新颖性定位时使用。

### B 组：RA-L 上的 BT 论文（最易被误标为 T-RO，2 条）

---
```text
标题｜On the Implementation of Behavior Trees in Robotics
作者｜Michele Colledanchise, Lorenzo Natale
年月｜2021-07
venue｜IEEE Robotics and Automation Letters 6(3):5929-5936；预印本 arXiv:2106.15227
TRO标签｜[RAL]
一句话贡献｜综述机器人 BT 的实现要点、开源库差异与分层软件架构。
架构标签｜BT
是否多机器人｜否
是否真机｜是（含 R1 机器人 "Fetch and Deliver" 用例）
证据 URL｜https://arxiv.org/abs/2106.15227 ; https://doi.org/10.1109/LRA.2021.3087442 ; https://dblp.org/pid/139/3426.html
核实状态｜一手核实（arXiv abs Journal ref + dblp [j3] + DOI；**不是 T-RO**）
```
---
```text
标题｜A Framework for Formal Verification of Behavior Trees With Linear Temporal Logic
作者｜Oliver Biggar, Mohammad Zamani
年月｜2020-04
venue｜IEEE Robotics and Automation Letters 5(2):2341-2348
TRO标签｜[RAL]
一句话贡献｜用 LTL 形式化表达 BT，给出保持模块性的可靠验证算法。
架构标签｜BT / LTL / 形式化验证
是否多机器人｜否
是否真机｜否（形式化框架 + 示例）
证据 URL｜https://doi.org/10.1109/LRA.2020.2970634 ; https://cgi.cse.unsw.edu.au/~eptcs/references.cgi?FMAS2024.14.html
核实状态｜一手核实（DOI + 出版社题录 + 多个独立参考文献；**不是 T-RO**）
```
---

### C 组：机器人 BT 的奠基链条（8 条，用户点名的 6 条全部在此）

---
```text
标题｜Sequential Composition of Dynamically Dexterous Robot Behaviors
作者｜Robert R. Burridge, Alfred A. Rizzi, Daniel E. Koditschek
年月｜1999-06
venue｜The International Journal of Robotics Research 18(6):534-555
TRO标签｜[OTHER]
一句话贡献｜提出 sequential composition，用「漏斗」组合控制器保证切换稳定。
架构标签｜混合系统 / 顺序组合
是否多机器人｜否
是否真机｜是（击球机器人实物实验 + 统计）
证据 URL｜https://doi.org/10.1177/02783649922066385 ; https://repository.upenn.edu/items/e6c7e6d1-5bf3-4ba1-813a-bd0c5f2e3e70 ; https://osti.gov/biblio/354263
核实状态｜一手核实（DOI + UPenn 机构库 + OSTI；作者为 Burridge / Rizzi / Koditschek，**非 Fukuda**；页码 534-555）
```
---
```text
标题｜Increasing Modularity of UAV Control Systems Using Computer Game Behavior Trees
作者｜Petter Ögren
年月｜2012-08
venue｜AIAA Guidance, Navigation, and Control Conference, Minneapolis, MN（AIAA 论文号 4458）
TRO标签｜[OTHER]
一句话贡献｜论证任意混合动态系统可写成 BT，把游戏 BT 引入 UAV 控制。
架构标签｜BT / 混合系统
是否多机器人｜否
是否真机｜否（理论论证）
证据 URL｜https://www.csc.kth.se/~petter/Publications/index.html ; https://scholar.google.com/citations?view_op=view_citation&user=DRlfe-AAAAAJ
核实状态｜一手核实（KTH 官方出版列表确认会议与年月）；「4458」是 AIAA 论文编号，非页码，勿写成页 4458
```
---
```text
标题｜Towards a Unified Behavior Trees Framework for Robot Control
作者｜Alejandro Marzinotto, Michele Colledanchise, Christian Smith, Petter Ögren
年月｜2014-05（ICRA 2014, May 31 – Jun 7, Hong Kong）
venue｜2014 IEEE International Conference on Robotics and Automation (ICRA), pp. 5420-5427
TRO标签｜[OTHER]
一句话贡献｜给出 BT 统一数学框架，建立 BT 与受控混合动态系统的等价。
架构标签｜BT / 混合系统
是否多机器人｜否
是否真机｜是（NAO 机器人抓取任务）
证据 URL｜https://doi.org/10.1109/ICRA.2014.6907656 ; https://www.diva-portal.org/smash/get/diva2:808739/FULLTEXT01.pdf ; https://dblp.org/pid/139/3426.html
核实状态｜一手核实（DOI + KTH DiVA 全文后印本 + dblp [c3]）
```
---
```text
标题｜The Advantages of Using Behavior Trees in Multi-Robot Systems
作者｜Michele Colledanchise, Alejandro Marzinotto, Dimos V. Dimarogonas, Petter Ögren
年月｜2016-06（ISR 2016, Munich, 21–22 June）
venue｜47th International Symposium on Robotics (ISR 2016), VDE Verlag, pp. 23-30
TRO标签｜[OTHER]
一句话贡献｜把单机 BT 扩展为多机器人 BT，结合内建回退实现容错与并行。
架构标签｜BT
是否多机器人｜是
是否真机｜仅仿真（摘要为容错/性能分析，未见真机实验表述）
证据 URL｜http://kth.diva-portal.org/smash/record.jsf?pid=diva2:1044435 ; https://www.vde-verlag.de/proceedings-en/454231004.html
核实状态｜一手核实题录（KTH DiVA 与 VDE 出版社均记 pp. 23-30）；Google Scholar 另记 "1-8"，系 PDF 内页码，二者并存，建议引用 pp. 23-30
```
---
```text
标题｜Behavior Trees in Robotics and AI: An Introduction
作者｜Michele Colledanchise, Petter Ögren
年月｜2018
venue｜CRC Press（Chapman & Hall/CRC Artificial Intelligence and Robotics Series），First Edition, 192 pp.
TRO标签｜[OTHER]
一句话贡献｜首部 BT 系统性专著，统一定义、设计方法与理论分析。
架构标签｜BT
是否多机器人｜否
是否真机｜否（专著）
证据 URL｜https://doi.org/10.1201/9780429489105 ; http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:40301
核实状态｜一手核实（CRC Press DOI + KTH DiVA；KTH DiVA 把作者顺序记作 Ögren & Colledanchise，主流引用仍为 Colledanchise & Ögren，须注意反序）
```
---
```text
标题｜Behavior Trees in Robot Control Systems
作者｜Petter Ögren, Christopher I. Sprague
年月｜2022-05
venue｜Annual Review of Control, Robotics, and Autonomous Systems 5(1):81-107；预印本 arXiv:2203.13083
TRO标签｜[OTHER]
一句话贡献｜从控制论视角综述 BT 的模块性、层级结构与高层反馈。
架构标签｜BT / 混合系统
是否多机器人｜否（综述，含多机器人议题）
是否真机｜否（综述）
证据 URL｜https://doi.org/10.1146/annurev-control-042920-095314 ; https://arxiv.org/abs/2203.13083 ; http://kth.diva-portal.org/smash/record.jsf?pid=diva2%3A1659165
核实状态｜一手核实（Annual Reviews DOI + KTH DiVA + arXiv）；**正式标题是 "Behavior Trees in Robot Control Systems"**，不是稿件写的 "Behavior Trees in Robotics"
```
---
```text
标题｜BT Expansion: a Sound and Complete Algorithm for Behavior Planning of Intelligent Robots with Behavior Trees
作者｜Zhongxuan Cai, Minglong Li, Wanrong Huang, Wenjing Yang
年月｜2021-02（AAAI-21, Feb 2–9）
venue｜Proceedings of the AAAI Conference on Artificial Intelligence 35(7):6058-6065
TRO标签｜[OTHER]
一句话贡献｜提出 BT Expansion，用状态空间形式化证明规划的可靠性与完备性。
架构标签｜BT / 符号规划
是否多机器人｜否
是否真机｜仅仿真（摘要明确 "Experiments with a mobile manipulator and test sets are simulated"）
证据 URL｜https://ojs.aaai.org/index.php/AAAI/issue/view/391 ; https://doi.org/10.1609/AAAI.V35I7.16755 ; https://dblp.org/rec/conf/aaai/CaiLHY21
核实状态｜一手核实（AAAI 官方目次 + dblp BibTeX + DOI）
```
---
```text
标题｜A Survey of Behavior Trees in Robotics and AI
作者｜Matteo Iovino, Edvards Scukins, Jonathan Styrud, Petter Ögren, Christian Smith
年月｜2022-08
venue｜Robotics and Autonomous Systems 154:104096；预印本 arXiv:2005.05842
TRO标签｜[OTHER]
一句话贡献｜全面综述机器人与 AI 中 BT 的方法、应用领域与开放挑战。
架构标签｜BT
是否多机器人｜否（综述，含多机器人分类）
是否真机｜否（综述）
证据 URL｜https://doi.org/10.1016/j.robot.2022.104096 ; https://arxiv.org/abs/2005.05842 ; http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:85516
核实状态｜一手核实（Elsevier DOI + KTH DiVA + arXiv）
```
---

### D 组：T-RO 之外 BT 的形式化 / 收敛性 / 并发 / 正确性 / 验证链条（8 条）

> 本组回答「尽量找全 T-RO 上 BT 的形式化、并行/并发、正确性、验证论文」：经 dblp 期刊目录检索，**2000–2022 年 T-RO 正刊上这类论文只有 A 组的 2 篇（2017、2022）**，其余理论链条全部在 ICRA / IROS / L-CSS / arXiv。以下按时间列出构成 T-RO 2017 与 T-RO 2022 两条主线的关键前序与并行工作。

---
```text
标题｜How Behavior Trees Modularize Robustness and Safety in Hybrid Systems
作者｜Michele Colledanchise, Petter Ögren
年月｜2014-09
venue｜2014 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS), pp. 1482-1488
TRO标签｜[OTHER]
一句话贡献｜形式化 BT 的鲁棒性与安全性，追溯到包容与顺序组合思想。
架构标签｜BT / 混合系统
是否多机器人｜否
是否真机｜否（形式化分析 + 示例）
证据 URL｜https://doi.org/10.1109/IROS.2014.6942752 ; https://dblp.org/pid/139/3426.html
核实状态｜一手核实（DOI/IEEE Xplore 题录 + dblp [c2]）；是 T-RO 2017 的直接会议前身
```
---
```text
标题｜Performance Analysis of Stochastic Behavior Trees
作者｜Michele Colledanchise, Alejandro Marzinotto, Petter Ögren
年月｜2014-05
venue｜2014 IEEE International Conference on Robotics and Automation (ICRA), pp. 3265-3272
TRO标签｜[OTHER]
一句话贡献｜提出随机 BT，用 DTMC 自底向上聚合成功概率与执行时间。
架构标签｜BT / MDP（DTMC 性能分析）
是否多机器人｜否
是否真机｜仅仿真（Monte Carlo 验证）
证据 URL｜https://doi.org/10.1109/ICRA.2014.6907328 ; http://www.diva-portal.org/smash/record.jsf?pid=diva2:727463 ; https://dblp.org/pid/139/3426.html
核实状态｜一手核实（DOI + KTH DiVA + dblp [c4]）
```
---
```text
标题｜Synthesis of Correct-by-Construction Behavior Trees
作者｜Michele Colledanchise, Richard M. Murray, Petter Ögren
年月｜2017-09
venue｜2017 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS), pp. 6039-6046
TRO标签｜[OTHER]
一句话贡献｜结合 LTL 与有限转移系统，多项式时间综合正确构造的 BT。
架构标签｜BT / LTL / 符号规划
是否多机器人｜否（对抗环境下的单智能体）
是否真机｜仅仿真（三个递增复杂度示例）
证据 URL｜https://doi.org/10.1109/IROS.2017.8206502 ; https://authors.library.caltech.edu/84411 ; https://dblp.org/pid/139/3426.html
核实状态｜一手核实（ACM DL + CaltechAUTHORS + KTH DiVA + dblp）
```
---
```text
标题｜Improving the Parallel Execution of Behavior Trees
作者｜Michele Colledanchise, Lorenzo Natale
年月｜2018-10
venue｜2018 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS), pp. 7103-7110；预印本 arXiv:1809.04898
TRO标签｜[OTHER]
一句话贡献｜提出并发 BT（CBT），引入进度与资源用量保证并行动作安全。
架构标签｜BT / 并发
是否多机器人｜否
是否真机｜仅仿真（机器人场景用例）
证据 URL｜https://arxiv.org/abs/1809.04898 ; https://doi.org/10.1109/IROS.2018.8593504 ; https://dl.acm.org/doi/10.1109/IROS.2018.8593504
核实状态｜一手核实（arXiv abs Journal reference + ACM DL 页码 + DOI）；**用户稿件怀疑其非 T-RO，核实成立**
```
---
```text
标题｜Analysis and Exploitation of Synchronized Parallel Executions in Behavior Trees
作者｜Michele Colledanchise, Lorenzo Natale
年月｜2019-11
venue｜2019 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS), pp. 6399-6406；预印本 arXiv:1908.01539
TRO标签｜[OTHER]
一句话贡献｜定义两种同步技术解决 BT 并行组合的并发问题，提升可预测性。
架构标签｜BT / 并发
是否多机器人｜否
是否真机｜是（R1 机器人实验 + 统计显著数据）
证据 URL｜https://arxiv.org/abs/1908.01539 ; https://doi.org/10.1109/IROS40897.2019.8967812 ; https://dl.acm.org/doi/10.1109/iros40897.2019.8967812
核实状态｜一手核实（arXiv abs + ACM DL + DOI）；arXiv:2110.11813 的 admin note 明示与本文本重叠，是 T-RO 2022 的会议前身
```
---
```text
标题｜Towards Blended Reactive Planning and Acting Using Behavior Trees
作者｜Michele Colledanchise, Diogo Almeida, Petter Ögren
年月｜2019-05
venue｜2019 International Conference on Robotics and Automation (ICRA), pp. 8839-8845
TRO标签｜[OTHER]
一句话贡献｜用反向链规划自动生成并更新 BT，实现规划与执行融合。
架构标签｜BT / 符号规划
是否多机器人｜否
是否真机｜仅仿真（两个机器人场景示例）
证据 URL｜https://doi.org/10.1109/ICRA.2019.8794128 ; http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:40301
核实状态｜一手核实（KTH DiVA + ACM DL + DOI）；早期 CoRR 版本 arXiv:1611.00230
```
---
```text
标题｜Continuous-Time Behavior Trees as Discontinuous Dynamical Systems
作者｜Christopher I. Sprague, Petter Ögren
年月｜2022
venue｜IEEE Control Systems Letters 6:1891-1896
TRO标签｜[OTHER]
一句话贡献｜给出连续时间 BT 的形式化，把 BT 视为不连续动力系统。
架构标签｜BT / 混合系统
是否多机器人｜否
是否真机｜否（理论形式化）
证据 URL｜http://kth.diva-portal.org/smash/person.jsf?pid=authority-person:73882 ; https://doi.org/10.1109/LCSYS.2022.3188703（DOI 待与 IEEE Xplore 复核）
核实状态｜一手核实题录（KTH DiVA 明确 Vol. 6, p. 1891-1896, 2022）；括号内 DOI 为检索线索，**未一手核对，勿直接引用**
```
---
```text
标题｜Adaptive Fault Tolerant Execution of Multi-Robot Missions Using Behavior Trees
作者｜Michele Colledanchise, Alejandro Marzinotto, Dimos V. Dimarogonas, Petter Ögren
年月｜2015-02
venue｜arXiv:1502.02960（仅预印本，无期刊/会议引用）
TRO标签｜[OTHER]
一句话贡献｜提出多机器人任务容错执行，用 BT 回退替换失效机器人。
架构标签｜BT
是否多机器人｜是
是否真机｜仅仿真（分析 + 详细示例）
证据 URL｜https://arxiv.org/abs/1502.02960 ; https://dblp.org/pid/139/3426.html
核实状态｜一手核实（arXiv abs 无 Journal reference / Comments 为空；dblp 记为 [i2] CoRR abs/1502.02960）。**仅 arXiv 预印本，严禁写成已发表于 T-RO 或任何期刊**；内容与 ISR 2016 高度相近，可能为同稿改写
```
---

### E 组：多机器人任务规划的理论根基（12 条）

---
```text
标题｜Behavior-Based Formation Control for Multirobot Teams
作者｜Tucker Balch, Ronald C. Arkin
年月｜1998-12
venue｜IEEE Transactions on Robotics and Automation 14(6):926-939
TRO标签｜[TRO]（T-RA 前身）
一句话贡献｜提出基于 motor schema 的多机器人队形保持反应式行为。
架构标签｜混合系统 / 反应式控制
是否多机器人｜是
是否真机｜是（仿真 + 实验室机器人 + DARPA UGV Demo II）
证据 URL｜https://doi.org/10.1109/70.736776 ; https://www.researchgate.net/publication/3298889_Behavior-based_formation_control_for_multi-robot_Teams
核实状态｜一手核实（IEEE Xplore DOI + PDF 页眉 "VOL. 14, NO. 6, DECEMBER 1998"）；Google Scholar / CiteSeer 误标 1997 或 2002，正式年份应为 **1998**
```
---
```text
标题｜Sold!: Auction Methods for Multirobot Coordination
作者｜Brian P. Gerkey, Maja J. Matarić
年月｜2002-10
venue｜IEEE Transactions on Robotics and Automation 18(5):758-768（Special Issue on Multi-Robot Systems）
TRO标签｜[TRO]（T-RA 前身）
一句话贡献｜提出 MURDOCH 拍卖式分布式任务分配并在真机验证。
架构标签｜拍卖 / 分布式任务分配
是否多机器人｜是
是否真机｜是（Pioneer 移动机器人；紧耦合推箱 + 松耦合长期自主）
证据 URL｜https://robotics.usc.edu/publications/10 ; https://doi.org/10.1109/TRA.2002.803462 ; https://ieeexplore.ieee.org/author/37326383300
核实状态｜一手核实（USC 实验室官方题录 + IEEE Xplore + ADS + DOI）
```
---
```text
标题｜A Formal Analysis and Taxonomy of Task Allocation in Multi-Robot Systems
作者｜Brian P. Gerkey, Maja J. Matarić
年月｜2004-09
venue｜The International Journal of Robotics Research 23(9):939-954
TRO标签｜[OTHER]
一句话贡献｜给出 MRTA 问题的领域无关分类学与组合优化归约。
架构标签｜符号规划 / 组合优化
是否多机器人｜是
是否真机｜否（理论分类学）
证据 URL｜https://robotics.usc.edu/publications/347 ; https://doi.org/10.1177/0278364904045564 ; https://journals.sagepub.com/doi/10.1177/0278364904045564
核实状态｜一手核实（USC 官方题录 + SAGE 出版社 + DOI）；**是 IJRR，不是 T-RO**
```
---
```text
标题｜Market-Based Multirobot Coordination: A Survey and Analysis
作者｜M. Bernardine Dias, Robert Zlot, Nidhi Kalra, Anthony (Tony) Stentz
年月｜2006-07
venue｜Proceedings of the IEEE 94(7):1257-1270（Special Issue on Multi-Robot Systems）
TRO标签｜[OTHER]
一句话贡献｜综述并分析市场机制在多机器人协同中的应用与挑战。
架构标签｜拍卖 / 市场机制
是否多机器人｜是
是否真机｜否（综述）
证据 URL｜https://publications.ri.cmu.edu/market-based-multirobot-coordination-a-survey-and-analysis-2 ; https://doi.org/10.1109/JPROC.2006.876939
核实状态｜一手核实（CMU Robotics Institute 官方题录 + PDF 页眉 + DOI）；**是 Proc. IEEE，不是 T-RO**
```
---
```text
标题｜Abstraction and Control for Groups of Robots
作者｜Calin Belta, Vijay Kumar
年月｜2004-10
venue｜IEEE Transactions on Robotics 20(5):865-875
TRO标签｜[TRO]
一句话贡献｜用低维抽象流形控制大规模机器人群的队形与形状。
架构标签｜混合系统 /  abstractions
是否多机器人｜是
是否真机｜待核实（作者主页另记 5 台 car-like 机器人实验，但该实验对应 ISRR 2005 会议版；T-RO 版实验类型需查正文）
证据 URL｜https://ieeexplore.ieee.org/document/1339386 ; https://doi.org/10.1109/TRO.2004.829498 ; https://calinbelta.com/publications/before-2007
核实状态｜一手核实题录（IEEE Xplore + 作者主页 BibTeX + DOI）；实验类型待核实
```
---
```text
标题｜Temporal Logic Planning and Control of Robotic Swarms by Hierarchical Abstractions
作者｜Marius Kloetzer, Calin Belta
年月｜2007-04
venue｜IEEE Transactions on Robotics 23(2):320-330
TRO标签｜[TRO]
一句话贡献｜用分层抽象把 LTL 群体规约自动映射为可证正确控制律。
架构标签｜LTL / 符号规划 / 混合系统
是否多机器人｜是
是否真机｜否（分层框架 + 仿真示例；摘要明确通信架构为中心式）
证据 URL｜https://doi.org/10.1109/TRO.2006.889492 ; https://dl.acm.org/doi/abs/10.1109/TRO.2006.889492 ; https://dblp.org/pid/34/889 ; https://calinbelta.com/publications/before-2007
核实状态｜一手核实（ACM DL + dblp [j1] + 作者主页 + 作者 PDF 首页 DOI）；页码以 **320-330** 为准（作者简历误记 320-331）
```
---
```text
标题｜Automatic Deployment of Distributed Teams of Robots From Temporal Logic Motion Specifications
作者｜Marius Kloetzer, Calin Belta
年月｜2010-02（Early Access 2009-12-04）
venue｜IEEE Transactions on Robotics 26(1):48-61
TRO标签｜[TRO]
一句话贡献｜由全局时序逻辑规约自动综合分布式通信与控制策略。
架构标签｜LTL / 符号规划 / 分布式
是否多机器人｜是
是否真机｜是（ACM DL 摘要含 "Illustrative simulations and experimental results"）
证据 URL｜https://doi.org/10.1109/TRO.2009.2035776 ; https://dl.acm.org/doi/abs/10.1109/TRO.2009.2035776 ; https://dblp.org/pid/34/889
核实状态｜一手核实（dblp [j3] 明确 2010 + ACM DL Published 2010-02 + DOI）；Google Scholar / CAPES 误标 2009，正式卷期年份应为 **2010**
```
---
```text
标题｜Consensus-Based Decentralized Auctions for Robust Task Allocation
作者｜Han-Lim Choi, Luc Brunet, Jonathan P. How
年月｜2009-08
venue｜IEEE Transactions on Robotics 25(4):912-926
TRO标签｜[TRO]
一句话贡献｜提出 CBAA/CBBA，用一致性拍卖保证无冲突分配收敛。
架构标签｜拍卖 / 分布式任务分配
是否多机器人｜是
是否真机｜仅仿真（数值实验对比）
证据 URL｜https://doi.org/10.1109/TRO.2009.2022423 ; https://pure.kaist.ac.kr/en/publications/consensus-based-decentralized-auctions-for-robust-task-allocation/ ; https://dl.acm.org/doi/10.1109/tro.2009.2022423
核实状态｜一手核实（KAIST PURE + ACM DL + Google Scholar + DOI）
```
---
```text
标题｜Formal Approach to the Deployment of Distributed Robotic Teams
作者｜Yushan Chen, Xu Chu Ding, Alin Stefanescu, Calin Belta
年月｜2012-02（Early Access 2011-09-12）
venue｜IEEE Transactions on Robotics 28(1):158-171
TRO标签｜[TRO]
一句话贡献｜由正则表达式任务规约综合分布式机器人控制与通信策略。
架构标签｜LTL / 符号规划 / 分布式
是否多机器人｜是
是否真机｜是（摘要含 "experimental results in our robotic urban-like environment"）
证据 URL｜https://doi.org/10.1109/TRO.2011.2163434 ; https://dl.acm.org/doi/abs/10.1109/TRO.2011.2163434
核实状态｜一手核实（ACM DL Published 2012-02 + DOI + CAPES/CMES 题录）；Google Scholar 误标 2011，正式卷期年份应为 **2012**
```
---
```text
标题｜Active Visual Planning for Mobile Robot Teams Using Hierarchical POMDPs
作者｜Shiqi Zhang, Mohan Sridharan, Christian Washington
年月｜2013-08
venue｜IEEE Transactions on Robotics 29(4):975-985
TRO标签｜[TRO]
一句话贡献｜用分层 POMDP 与置信共享实现多机器人主动视觉规划。
架构标签｜MDP / POMDP
是否多机器人｜是
是否真机｜是（摘要明确 "evaluated in simulation and on physical robots"）
证据 URL｜https://doi.org/10.1109/TRO.2013.2252252 ; https://acm-prod.literatumonline.com/doi/10.1109/TRO.2013.2252252 ; https://www.researchgate.net/publication/260634931
核实状态｜一手核实（ACM/Wiley DL + PDF 页眉 "Vol. 29, Issue 4, 2013" + DOI）。**这是本线找到的 T-RO 上多机器人 MDP/POMDP 早期代表作**；注意此前检索出现的 "IEEE T-RO, 2000" 系 Academia 页面错标，实为 2013
```
---
```text
标题｜Multi-Agent Plan Reconfiguration Under Local LTL Specifications
作者｜Meng Guo, Dimos V. Dimarogonas
年月｜2015-02
venue｜The International Journal of Robotics Research 34(2):218-235
TRO标签｜[OTHER]
一句话贡献｜局部分布式 LTL 规约下的多智能体在线计划重构。
架构标签｜LTL / 符号规划 / 分布式
是否多机器人｜是
是否真机｜待核实（摘要含 "a case study and an experiment"，实验是否为真机需查正文）
证据 URL｜https://doi.org/10.1177/0278364914546174 ; https://people.kth.se/~dimos/pdfs/IJRR14.pdf ; http://people.kth.se/~kallej/grad_students/guo_phdthesis16.pdf
核实状态｜一手核实题录（SAGE/ACM DL + KTH 作者 PDF + 学位论文自述）；实验类型待核实；**是 IJRR，不是 T-RO**
```
---
```text
标题｜Decentralized Multi-Robot Cooperation With Auctioned POMDPs
作者｜Jesus Capitan, Matthijs T. J. Spaan, Luis Merino, Anibal Ollero
年月｜2013-05
venue｜The International Journal of Robotics Research 32(6):650-671
TRO标签｜[OTHER]
一句话贡献｜用 POMDP 策略拍卖去中心化多机器人 POMDP 协作。
架构标签｜Dec-POMDP / 拍卖
是否多机器人｜是
是否真机｜是（UAV 环境监测为仿真；协同跟踪含真机多机器人实验）
证据 URL｜https://doi.org/10.1177/0278364913483345 ; https://journals.sagepub.com/doi/10.1177/0278364913483345 ; https://st.ewi.tudelft.nl/~mtjspaan/pub/Capitan11msdm.pdf
核实状态｜一手核实（SAGE + ACM DL + TU Delft 作者 PDF）；**是 IJRR，不是 T-RO**
```
---

---

## 三、本线检索覆盖说明

### 3.1 使用了哪些检索源

| 检索源 | 用途 | 本次可用性 |
|---|---|---|
| dblp 期刊目录 / 检索 API（`https://dblp.org/db/journals/trob/index.html`、`/search/publ/api`） | 核实卷/期/页/年份、判断 venue | 主站 `dblp.org` 触发 Anubis 反爬；**`dblp1.uni-trier.de` 镜像 API 首次调用成功**，返回 T-RO BT 论文 6 条命中；`dblp2.uni-trier.de` 返回 401；`dblp.dagstuhl.de` 触发 Anubis。`dblp.org/pid/...` 个人页被网页搜索索引命中，可用作交叉核对 |
| arXiv abs 页（`arxiv.org/abs/...`、`export.arxiv.org`） | 核实 arXiv ID、作者、投稿日期、Journal reference / Comments / Related DOI | 完全可用，是本线判定「预印本 vs 正式发表」的**主证据** |
| IEEE Xplore 题录页（`ieeexplore.ieee.org/document/...`、`/author/...`） | 核实 T-RO / T-RA 卷期页、Early Access | 通过网页搜索索引命中题录片段，可用 |
| ACM Digital Library（`dl.acm.org/doi/...`） | 交叉核对 T-RO / T-RA / ICRA / IROS 卷期页与页码 | 完全可用，本线多条页码以此为准 |
| 出版社 / 机构一手页：KTH DiVA (`diva-portal.org`)、USC Robotics (`robotics.usc.edu`)、CMU RI (`publications.ri.cmu.edu`)、VDE Verlag (`vde-verlag.de`)、AAAI OJS (`ojs.aaai.org`)、Annual Reviews (`dx.doi.org/10.1146/...`)、CRC Press DOI、CaltechAUTHORS、Calin Belta 个人主页、KTH Ögren 出版列表、SAGE / ScienceDirect / Elsevier DOI | 核实作者全名、会议名、页码、年份、专著信息 | 完全可用 |
| Semantic Scholar / Google Scholar 网页搜索、OpenAIRE、OUCI、Mendeley、SciSpace、ResearchGate、CAPES、OSTI、UPenn 机构库、UNSW EPTCS 参考文献页 | 交叉核对发现冲突题录（年份、页码、作者） | 可用；**仅作二手证据**，凡与一手冲突一律以一手为准 |
| WebSearch（网页搜索） | 广撒网定位题录 | 多次并行检索，覆盖上述全部来源 |

### 3.2 T-RO 上 BT 论文大致总量估计

- **可核实的下界**：dblp 检索 `behavior tree venue:IEEE Trans. Robotics`（一次成功的镜像 API 调用）返回 **6 条命中**，其中 venue 真正是 *IEEE Trans. Robotics* 的 **4 篇**：
  1. Colledanchise & Ögren, 33(2):372-389, **2017**
  2. Colledanchise & Natale, 38(4):2557-2576, **2022**
  3. Pezzato et al., 39(2):1050-1069, **2023**
  4. Oruganti Venkata et al. (KT-BT), 39(5):4114-4130, **2023**
  另外 2 条是 *IEEE Trans. Autom. Sci. Eng.* (TASE, 2026) 与 *IEEE Trans. Software Eng.* (TSE, 2023)，**均非 T-RO**（见 3.3）。
- **结论（对新颖性定位最重要）**：**2000–2022 年区间，T-RO 正刊上以行为树为核心主题的论文只有 2 篇**（2017 理论统一、2022 并发）。BT 的形式化、随机性能分析、LTL 综合、并发 / 同步、正确性验证、连续时间形式化等理论链条**几乎全部落在 ICRA / IROS / ISR / RA-L / L-CSS / arXiv**（本线 D 组）。T-RA 时期（1985–2004）**没有** BT 论文——BT 约 2005 年后才从游戏业（Halo 2）引入机器人，因此不存在「T-RA 上的 BT 奠基论文」。
- **合理总量估计**：把「标题含 BT」放宽到「以 BT 为主要方法/对象」并计入 2023–2026 的后续工作，T-RO 正刊上 BT 相关论文估计在 **约 5–10 篇量级**；同一时期 IEEE RA-L 上的 BT 论文明显更多（本线 B 组 2 篇 + Biggar et al. RA-L 2021 + 2023 年 RA-L 多篇）。**这一「T-RO 上 BT 论文稀缺、且 2022 年前无多机器人 BT 正刊论文」的结构性空白，正是扩刊投稿做新颖性定位时最值得强调的事实。**
- **估计的局限（诚实声明）**：dblp 主站在调研期间持续触发 Anubis 反爬，无法做「按年逐卷穷举 T-RO 目次」；上述总量来自一次成功的关键词检索 + 作者主页 / 综述 / 参考文献的交叉核对，**不能视为完备穷举**。建议投稿前用机构订阅的 IEEE Xplore 按 `IEEE Transactions on Robotics` + `behavior tree` 再做一次逐年确认。

### 3.3 哪些条目最可能错标（按风险从高到低）

1. **`Improving the Parallel Execution of Behavior Trees` (arXiv:1809.04898)** —— 用户本地曾疑为 T-RO，**实为 IROS 2018, pp. 7103-7110**。这是本线核实出的最明确错标。
2. **`On the Implementation of Behavior Trees in Robotics` (2021)** —— **IEEE RA-L 6(3):5929-5936**，不是 T-RO。RA-L 与 T-RO 同属 IEEE RAS，最常被混。
3. **Styrud et al., `Design and Evaluation of an Assisted Programming Interface for Behavior Trees in Robotics`** —— dblp 明确为 **IEEE Trans. Autom. Sci. Eng. (TASE) 23:17830-17845, 2026**，DOI `10.1109/TASE.2026.3739112`。**TASE ≠ T-RO**，本线未单列收录，仅作警示。
4. **Ghzouli et al., `Behavior Trees and State Machines in Robotics Applications`** —— **IEEE Trans. Software Eng. (TSE) 49(9):4243-4267, 2023**，DOI `10.1109/TSE.2023.3269081`。不是 T-RO，本线未单列收录，仅作警示。
5. **Biggar & Zamani 2020 / Biggar, Zamani & Shames 2021** —— 均为 **RA-L**（5(2):2341-2348 / 6(3):5397-5404），BT 形式化验证常被误挂到 T-RO 名下。
6. **Gerkey & Matarić `A Formal Analysis and Taxonomy of Task Allocation in Multi-Robot Systems` (2004)** —— **IJRR 23(9):939-954**，不是 T-RO；同作者的 `Sold!` (2002) 才是 T-RA / `[TRO]`。两条极易互相串错。
7. **年份型错标（同一类高频错误）**：`Colledanchise & Ögren 2017`（DOI 含 2016、Early Access 2016-12-19 → 常被写成 2016）、`Handling Concurrency 2022`（arXiv Journal ref 写 2021、DOI 含 2021 → 常被写成 2021）、`Kloetzer & Belta 2010`（DOI 含 2009 → 常被写成 2009）、`Chen et al. 2012`（DOI 含 2011 → 常写成 2011）、`Balch & Arkin 1998`（Scholar/CiteSeer 写 1997 或 2002）。**凡 DOI 号年份与卷期年份不一致，以卷期年份为准，并把 Early Access 单独注明。**
8. **arXiv 预印本型错标**：`arXiv:1502.02960`（多机器人 BT 容错）**无任何期刊/会议引用**，`arXiv:2110.11813` 与 `arXiv:1809.04898` 本身也只是预印本；绝不能把 arXiv ID 当作 T-RO 卷期页。
9. **作者型错标**：`Handling Concurrency in Behavior Trees` 作者是 **Colledanchise & Natale**，不是 Ögren；`Burridge et al. IJRR 1999` 作者是 **Burridge, Rizzi, Koditschek**，不含 Fukuda；`Ögren & Sprague Annual Review 2022` 正式标题是 **"Behavior Trees in Robot Control Systems"**。

### 3.4 检索到、但未单列成条目的补充线索（避免凑数，留待第 2 条线 / 投稿前复核）

- **T-RO/T-RA 上的多机器人编队/协同经典（均 `[TRO]`，仅二手题录，未单列）**：Egerstedt & Hu, `Formation Constrained Multi-Agent Control`, IEEE T-RA 17(6):947-951, 2001, DOI `10.1109/70.976029`；Desai, Ostrowski & Kumar, `Modeling and Control of Formations of Nonholonomic Mobile Robots`, IEEE T-RA 17(6):905-908, 2001；Ögren, Egerstedt & Hu, `A Control Lyapunov Function Approach to Multiagent Coordination`, IEEE T-RA 18(5):847-851, 2002（**连接 BT 奠基人与多机器人协同的关键一条**）；Das, Fierro & Kumar, `A Vision-Based Formation Control Framework`, IEEE T-RA 18(5):813-825, 2002；Lawton, Beard & Young, `A Decentralized Approach to Formation Maneuvers`, IEEE T-RA 19(6):933-941, 2003。检索线索：https://homepage.ntu.edu.tw/~ncslab/StudyGroup/MultiAgentFormation/index.html
- **T-RO 上 LTL/符号规划补充**：Belta, Isler & Pappas, `Discrete Abstractions for Robot Motion Planning and Control in Polygonal Environments`, IEEE T-RO 21(5):864-874, 2005, DOI `10.1109/TRO.2005.851359`（单机，非多机器人）；Ding, Kloetzer, Chen & Belta, `Automatic Deployment of Robotic Teams`, IEEE Robotics & Automation Magazine 18(3):75-86, 2011（`[OTHER]`，Magazine 不是 T-RO）。
- **BT 形式化/验证补充（均 `[OTHER]`/`[RAL]`）**：Biggar, Zamani & Shames, `An Expressiveness Hierarchy of Behavior Trees and Related Architectures`, IEEE RA-L 6(3):5397-5404, 2021, DOI `10.1109/LRA.2021.3074337`（`[RAL]`）；Biggar, Zamani & Shames, `A Principled Analysis of Behavior Trees and Their Generalisations`, arXiv:2008.11906（仅预印本）；Colledanchise, Cicala, Domenichelli, Natale & Tacchella, `Formalizing the Execution Context of Behavior Trees for Runtime Verification of Deliberative Policies`, IROS 2021, pp. 9841-9848, DOI `10.1109/IROS51168.2021.9636129`；Ghzouli et al., `Behavior Trees in Action: A Study of Robotics Applications`, SLE 2020, pp. 196-209, DOI `10.1145/3426425.3426942`。检索线索：https://cgi.cse.unsw.edu.au/~eptcs/references.cgi?FMAS2024.14.html
- **BT 学习/泛化补充**：Colledanchise, Parasuraman & Ögren, `Learning of Behavior Trees for Autonomous Agents`, IEEE Transactions on Games 11(2):183-189, 2019, DOI `10.1109/TG.2018.2816806`（`[OTHER]`，**不是 T-RO**）；Colledanchise & Ögren, `How Behavior Trees Generalize the Teleo-Reactive Paradigm and And-Or-Trees`, IROS 2016, pp. 424-429, DOI `10.1109/IROS.2016.7759089`（`[OTHER]`）。
- **Dec-POMDP 补充**：Amato, Konidaris, Cruz, Maynor, How & Kaelbling, `Planning for Decentralized Control of Multiple Robots Under Uncertainty`, ICRA 2015, pp. 1241-1248, DOI `10.1109/ICRA.2015.7139350`（`[OTHER]`；本线未单列，因 E 组已用 T-RO 2013 的分层 POMDP 与 IJRR 2013 的拍卖 POMDP 覆盖同一根基）。检索线索：https://llpr.ccs.neu.edu/publications.html
- **待核实条目（明确留白，不编造）**：本线**未能**一手确认「多机器人 Dec-POMDP 在 T-RO 上的更早（2000 年代）代表作」；也未找到 T-RO/T-RA 上 1985–2004 年间的 BT 论文。若投稿 related work 需要这两类，建议用 IEEE Xplore 高级检索 `("IEEE Transactions on Robotics" OR "IEEE Transactions on Robotics and Automation") AND ("Dec-POMDP" OR "behavior tree")` 逐年确认，或在文中明确写「未见」。此外 `Sprague & Ögren 2022 (L-CSS)` 的 DOI 与 `Pezzato 2023` / `KT-BT 2023` 的真机实验类型均标注为「待核实」，均已在对应条目注明。

### 3.5 字段与标签图例

- **架构标签**：BT / 符号规划 / LTL / MDP / POMDP / Dec-POMDP / 拍卖 / 市场机制 / 混合系统 / 反应式控制 / 主动推理 / 知识迁移 / 组合优化 / 形式化验证 / 分布式 / abstractions / DTMC 等；本线**无 LLM、无 TAMP 类**条目（这些属于第 2/3 条线）。
- **是否多机器人**：按论文实际建模对象判定；「并发 BT 节点」不等于多机器人，一律记「否」。
- **是否真机**：`是` = 摘要/正文明确含物理机器人实验；`仅仿真` = 明确为仿真/数值实验/用例；`否` = 纯理论、综述、专著；`待核实` = 一手材料不足以判定。
- **核实状态**：`一手核实` = 有 dblp 期刊题录 / arXiv abs / IEEE Xplore / ACM DL / 出版社或作者机构官方页之一为证；`一手核实题录` = 卷期页已确认但实验细节未读；`二手题录` = 仅参考文献列表/聚合站；`待核实` = 明确留白并附检索线索。
- **年月**：以正式卷期年月为准；括号内单列 Early Access / 录用 / arXiv 投稿日期。
