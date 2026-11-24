# 第 3 条线：行为树 × 多机器人直接工作（2020–2026，跨 venue）＋ BT 生成/学习/形式化验证 ＋ 评测基准与框架 ＋ T-RO 反应式/失败恢复交叉

调研日期：2026-11-10。口径：`[TRO]` = 正式发表在 IEEE Transactions on Robotics（Early Access 另注）；`[RAL]` = IEEE Robotics and Automation Letters，**不是 T-RO**；`[OTHER]` = ICRA/IROS/CASE/CCTA/TASE/ISR/AAAI/IJCAI/arXiv/期刊/学位论文等。

字段格式：`标题｜作者｜年月｜venue（卷(期):页码 / 会议 / arXiv:ID）｜TRO标签｜一句话贡献（中文 40 字内）｜架构标签｜是否多机器人｜是否真机（是/否/仅仿真）｜证据 URL｜核实状态`。逐条以 `---` 分隔；带「补充：」的行是核验备注，不构成字段。

共 38 条：`[TRO]` 4 条、`[RAL]` 4 条、`[OTHER]` 30 条。2026 年条目一律标「待核实」并注明 v1/v2 版本漂移风险。

---

## A 组｜BT × 多机器人直接工作（逐条核实真实 venue）

The Advantages of Using Behavior Trees in Multi-Robot Systems｜Michele Colledanchise, Alejandro Marzinotto, Dimos V. Dimarogonas, Petter Ögren｜2016-06｜ISR 2016（47th International Symposium on Robotics）, Munich, pp. 23–30（题录页码不一：VDE 作 8 页、Google Scholar 作 1–8）；IEEE Xplore doc 7558452｜[OTHER]｜把单机 BT 扩展为多机器人 BT，用 fallback 与冗余提升容错及并行性｜单机BT→多机扩展/容错｜是｜否（理论分析＋示例）｜https://ieeexplore.ieee.org/document/7558452/ ; https://www.vde-verlag.de/proceedings-en/454231004.html ; https://kth.diva-portal.org/smash/person.jsf?pid=authority-person%3A32325｜一手核实
补充：VDE 与 IEEE Xplore 官方题名拼作 "Mult-Robot Systems"，KTH DiVA / Google Scholar 作 "Multi-Robot Systems"；三源作者、摘要、会议一致。

---

Adaptive Fault Tolerant Execution of Multi-Robot Missions using Behavior Trees｜Michele Colledanchise, Alejandro Marzinotto, Dimos V. Dimarogonas, Petter Ögren｜2015-02｜arXiv:1502.02960（预印本，v1）｜[OTHER]｜同 A1：多机器人 BT 的任务分配与并行化，量化轻微/重大故障影响｜单机BT→多机扩展/容错｜是｜否（分析＋详例）｜https://arxiv.org/abs/1502.02960｜一手核实
补充：与 A1 同四作者、摘要近乎逐句相同，实为同一工作的预印本版与 ISR 2016 会议版（题名改），**勿计为两篇独立工作**；见「疑似错标清单」。

---

Distributed Behavior Trees for Heterogeneous Robot Teams｜Georg Heppner, Nils Berg, David Oberacker, Niklas Spielbauer, Arne Roennau, Rüdiger Dillmann｜2023-08｜2023 IEEE 19th Int. Conf. on Automation Science and Engineering (CASE), Auckland, pp. 1–8, DOI 10.1109/CASE56687.2023.10260300；arXiv:2309.08253｜[OTHER]｜提出可分布式执行的 BT，内置代价计算、子树分发与数据连线，开源 ros_bt_py｜分布式BT/子树分发｜是｜仅仿真｜https://arxiv.org/abs/2309.08253 ; https://doi.org/10.1109/CASE56687.2023.10260300｜一手核实
补充：CASE ≠ T-RO；摘要仅称 "experimental verification of its capabilities"，未见明确真机部署，保守标仅仿真。

---

Behavior Tree Capabilities for Dynamic Multi-Robot Task Allocation with Heterogeneous Robot Teams｜Georg Heppner, David Oberacker, Arne Roennau, Rüdiger Dillmann｜2024-02（arXiv）/ 2024-05（ICRA）｜ICRA 2024, DOI 10.1109/ICRA57147.2024.10610515；arXiv:2402.02833｜[OTHER]｜BT 能力建模＋运行时拍卖，把任务动态分配给最适合的异构机器人｜拍卖式动态任务分配＋BT｜是｜仅仿真（三台异构机器人 find-and-decontaminate）｜https://arxiv.org/abs/2402.02833 ; https://doi.org/10.1109/ICRA57147.2024.10610515｜一手核实
补充：回答用户「后续是否正式发表」——**是，ICRA 2024**（arXiv Comments 明写 "To be published in ... ICRA 2024"，IEEE Xplore 作者页亦收录）；仍属 [OTHER]，非 T-RO、非 RA-L。

---

Reactive Multi-agent Coordination using Auction-based Task Allocation and Behavior Trees｜Niklas Dahlquist, Björn Lindqvist, Akshit Saradagi, George Nikolakopoulos｜2023-08｜2023 IEEE Conf. on Control Technology and Applications (CCTA), pp. 829–834, DOI 10.1109/CCTA54093.2023.10252961；arXiv:2304.01976｜[OTHER]｜中央拍卖＋BT 管理多阶段任务，支持新任务到达时的反应式重路由｜集中拍卖＋分布式BT执行｜是｜是（多台 TurtleBot3 实验室环境）｜https://arxiv.org/abs/2304.01976 ; https://ltu.diva-portal.org/smash/record.jsf?pid=diva2%3A1828045｜一手核实
补充：CCTA ≠ T-RO；arXiv ID 为 2304.01976（2304.01902 是检索页 prevnext 链接中的另一编号，勿混用）。

---

LLM-MARS: Large Language Model for Behavior Tree Generation and NLP-enhanced Dialogue in Multi-Agent Robot Systems｜Artem Lykov, Maria Dronova, Nikolay Naglov, Mikhail Litvinov, Sergei Satsevich, Artem Bazhenov, Vladimir Berman, Aleksei Shcherbak, Dzmitry Tsetserukou｜2023-12｜arXiv:2312.09348（Comments: "submitted to IEEE for possible publication"，未见正式卷期页）｜[OTHER]｜微调 Falcon 7B＋LoRA 生成 BT 并支持人机对话，双机器人 Eurobot 实测｜LLM生成BT/多智能体｜是｜是（两台机器人 Eurobot 2023，复合指令准确率 79.28%）｜https://arxiv.org/abs/2312.09348｜一手核实（正式发表待核实）
补充：arXiv admin note 指明与 arXiv:2305.19352 存在 text overlap；"submitted to IEEE" 不等于已发表。

---

LLM-BRAIn: AI-driven Fast Generation of Robot Behaviour Tree based on Large Language Model｜Artem Lykov, Dzmitry Tsetserukou｜2023-05｜arXiv:2305.19352（预印本，v1）｜[OTHER]｜微调 Alpaca 7B，从自然语言指令生成结构逻辑正确的单机 BT｜LLM生成BT｜否（单机）｜是（板载微机部署）｜https://arxiv.org/abs/2305.19352｜一手核实
补充：与 LLM-MARS 同组、存在文本重叠；是「LLM 生成 BT」的源头工作，但**不是多机器人**论文。

---

MRBTP: Efficient Multi-Robot Behavior Tree Planning and Collaboration｜Yishuai Cai, Xinglin Chen, Zhongxuan Cai, Yunxin Mao, Minglong Li, Wenjing Yang, Ji Wang｜2025-02｜AAAI 2025（39th AAAI）, Article No. 1621, pp. 14548–14557, DOI 10.1609/aaai.v39i14.33594（**Oral, Top 4.6%**）；arXiv:2502.18072｜[OTHER]｜跨树扩展生成多机器人 BT，具可靠性/完备性证明，可选 LLM 预规划子树｜去中心化多机器人BT规划｜是｜仅仿真（MiniGrid 仓库＋VirtualHome 家庭服务）｜https://arxiv.org/abs/2502.18072 ; https://ojs.aaai.org/index.php/AAAI/article/view/33594 ; https://doi.org/10.1609/aaai.v39i14.33594｜一手核实
补充：**用户本人论文（第一作者 Yishuai Cai，NUDT）**；AAAI ≠ T-RO。第一作者与本地工作目录 mrbtp-demo 对应，属本线新颖性定位的锚点。

---

Task Planning with Belief Behavior Trees｜Evgenii Safronov, Michele Colledanchise, Lorenzo Natale｜2020-08（arXiv）/ 2020-10（IROS）｜IROS 2020, pp. 6870–6877；arXiv:2008.09393｜[OTHER]｜扩展 BT 语义处理条件与动作不确定性，自动综合部分可观测策略｜信念BT/规划式生成｜否（单机）｜是（真实机器人场景＋仿真）｜https://arxiv.org/abs/2008.09393 ; https://doi.org/10.1109/TRO.2022.3226144（Pezzato 参考文献给出页码）｜一手核实
补充：用户简称「Belief Behavior Trees / BBT」为方法名，真实题名如上；IROS ≠ T-RO；**不是多机器人**工作。

---

Handling Concurrency in Behavior Trees｜Michele Colledanchise, Lorenzo Natale｜2021-10（arXiv）/ 2022（正式卷）｜IEEE Transactions on Robotics 38(4):2557–2576, DOI 10.1109/TRO.2021.3125863；arXiv:2110.11813｜[TRO]｜定义两个新 BT 节点解决并行组合并发冲突，并给出执行性能度量｜并发语义/形式化｜否（单机）｜是（仿真统计＋真实机器人）｜https://arxiv.org/abs/2110.11813 ; https://dblp.org/pid/139/3426.html ; https://doi.org/10.1109/TRO.2021.3125863｜一手核实
补充：本线少数真正的 **[TRO]** 之一；正式卷期为 **2022 年 38(4)**，arXiv 首投 2021，DOI 带 2021 字样，常被误记成 2023。

---

Bridging Probabilistic Inference and Behavior Trees: An Interactive Framework for Adaptive Multi-Robot Cooperation（方法名 IIBT）｜Chaoran Wang, Jingyuan Sun, Yanhui Zhang, Changju Wu｜2025-12｜arXiv:2512.04404（Comments: "is submitted RAS Journal"，未见正式卷期页）｜[OTHER]｜IIBT 节点把主动推断/自由能融入 BT，分布式多机器人在线联合规划执行｜主动推断＋分布式BT｜是｜是（多机器人迷宫导航＋协作操作，仿真＋真机）｜https://arxiv.org/abs/2512.04404｜一手核实
补充：**arXiv 2512.04404 确实存在**（2025-12-04）；用户所写「IIBT」是论文提出的方法名，真实题名如上；"submitted RAS Journal" ≠ 正式发表，更 ≠ T-RO。称 BT 节点数降低 70%+。

---

Higher Order Reasoning for Collaborative Communicationless Mobile Robot Operations｜Jonathan Reasoner, Nicola Bezzo｜2026-05｜arXiv:2605.21901（v1）｜[OTHER]｜高阶信念粒子＋动态认知规划，BT 选动作实现无通信隐式协作｜认知规划＋BT执行｜是｜是（仿真＋物理实验）｜https://arxiv.org/abs/2605.21901｜待核实（2026；v1/v2 版本漂移风险，后续若改名或正式发表需重核）
补充：**arXiv 2605.21901 确实存在**（2026-05-21 提交），并非「不存在/疑似错标」；BT 在文中用于动作选择（"select actions via a behavior tree"），主线是高阶认知规划，属交叉而非纯 BT 多机器人论文。按纪律 2026 条目一律待核实。

---

From Perception to Symbolic Task Planning: Vision-Language Guided Human-Robot Collaborative Structured Assembly｜Yanyi Chen, Min Deng｜v1 2026-01-02 / v2 2026-10-13｜arXiv:2601.00978；Journal ref: IEEE Transactions on Automation Science and Engineering (TASE) 2026, DOI 10.1109/TASE.2026.3739177｜[OTHER]｜VLM 感知→符号状态＋最小改动重规划，协作 coalition 映射为 BT 子树｜VLM感知＋人机/多机重规划＋coalition BT｜是（含协作 coalition）｜仅仿真（任务级规划仿真，无物理执行）｜https://arxiv.org/abs/2601.00978 ; https://arxiv.org/abs/2601.00978v1 ; https://ar5iv.arxiv.org/html/2601.00978 ; https://doi.org/10.1109/TASE.2026.3739177｜待核实（2026；v1/v2 版本漂移风险）
补充：**arXiv 2601.00978 确实存在**，v1/v2 题名一致；全文 Fig.12–13 确有 Co-Pick / Co-Install 协作 BT 子树（含同步节点），但这是**论文内部动作名**，不是题名也不是项目全称。TASE 属 [OTHER]，**不是 T-RO、不是 RA-L**；见「疑似错标清单」。

---

A Unified Architecture for Dynamic Role Allocation and Collaborative Task Planning in Mixed Human-Robot Teams｜Edoardo Lamon, Fabio Fusaro, Elena De Momi, Arash Ajoudani｜2023-01（v1）/ 2023-09（v2）｜arXiv:2301.08038（Comments: "2nd round review at Transaction on Robotics"；未见正式卷期页）｜[OTHER]｜BT 负责反应式动作调度，MILP 动态分配个体/协作角色给人机混合团队｜BT调度＋MILP角色分配｜是（人机混合多 agent）｜是（AR 界面＋主观可用性评估，含实际部署）｜https://arxiv.org/abs/2301.08038｜一手核实（正式发表待核实）
补充：用户所指「BT+MILP 角色分配 arXiv:2301.08038」核实无误；但 arXiv comment 的 "Transaction on Robotics" 只是**投稿在审（第 2 轮）**，检索未见 T-RO 卷期页，**严禁据此打 [TRO]**。

---

KT-BT: A Framework for Knowledge Transfer Through Behavior Trees in Multirobot Systems｜Sanjay Sarma Oruganti Venkata, Ramviyas Parasuraman, Ramana Pidaparti｜2023-07（在线）/ 2023-10（卷）｜IEEE Transactions on Robotics 39(5):4114–4130, DOI 10.1109/TRO.2023.3290449；arXiv:2209.02886｜[TRO]｜stringBT 语法编码知识，query-response-update 在多机器人间迁移 BT 行为｜分布式知识共享BT｜是｜仅仿真（多机器人搜救仿真）｜https://doi.org/10.1109/TRO.2023.3290449 ; https://arxiv.org/abs/2209.02886 ; https://herolab.org/publications?tgid=16｜一手核实
补充：**用户单列的「KT-BT / 知识迁移行为树」与「T-RO 2023 39(5):4114-4130 附近那篇 BT 论文」是同一篇**，勿重复计数；出版商页、作者组页、OpenAIRE 三源一致。注意部分题录（herolab）把卷号误写为 30，正确为 39(5)。

---

Design of a Framework for Multi-Agent Team Cooperation using Behavior Trees｜Simone Gualtieri（硕士学位论文，Università di Pisa；导师 Lucia Pallottino 等）｜2026｜学位论文（Pisa University, 2026；OATD 索引 2026-09）｜[OTHER]｜分布式多 agent BT 协作框架，含意图共享、冲突消解与部分重规划｜分布式BT＋意图共享/部分重规划｜是｜否（未明确真机）｜https://oatd.org/oatd/record?record=oai\:etd.adm.unipi.it\:etd-06302026-145405｜待核实（2026；二手题录＋版本漂移风险）
补充：属 2026 多机器人/分布式 BT 补充条目；OATD 聚合题录，未逐页核对实验平台，标二手题录＋待核实。

---

## B 组｜BT 自动生成与学习（BT Expansion、语法进化/RL、LTLf→BT、LLM 生成、最优规划与剪枝）

BT Expansion: a Sound and Complete Algorithm for Behavior Planning of Intelligent Robots with Behavior Trees｜Zhongxuan Cai, Minglong Li, Wanrong Huang, Wenjing Yang｜2021-02｜AAAI 2021（35th AAAI）, 35(7):6058–6065, DOI 10.1609/aaai.v35i7.16755｜[OTHER]｜STRIPS 式规划＋BT 状态空间建模，证明可靠且完备的 BT 自动综合｜规划式BT生成（单机）｜否｜仅仿真（KUKA Youbot/CoppeliaSim＋随机测试集）｜https://cdn.aaai.org/ojs/16755/16755-13-20249-1-2-20210518.pdf ; https://doi.org/10.1609/aaai.v35i7.16755｜一手核实
补充：MRBTP 的单机前身（同一 NUDT 团队，Zhongxuan Cai 亦为 MRBTP 作者）；以「树规模」为核心指标（100 literals 时约 41 节点 vs 基线 605+）。

---

HBTP: Heuristic Behavior Tree Planning with Large Language Model Reasoning（v1 题名 Efficient Behavior Tree Planning with Commonsense Pruning and Heuristic）｜Yishuai Cai, Xinglin Chen, Yunxin Mao, Minglong Li, Shaowu Yang, Wenjing Yang, Ji Wang（v5）｜v1 2024-06 / v5 2025-03｜arXiv:2406.00965（v1–v5）｜[OTHER]｜LLM 生成启发式路径引导 BT 规划，动作空间剪枝＋反思反馈｜LLM启发式＋规划式BT生成｜否｜仅仿真（四个数据集）｜https://arxiv.org/abs/2406.00965 ; https://arxiv.org/abs/2406.00965v1｜一手核实
补充：用户所指「BT 最优规划与启发式剪枝（arXiv:2406.00965 等）」核实无误。**版本漂移实例**：v1 题名 "Efficient Behavior Tree Planning with Commonsense Pruning and Heuristic"、方法名 HOBTEA；v5 更名 HBTP，作者名单亦有变化，引用必须标版本；见「疑似错标清单」。

---

Integrating Intent Understanding and Optimal Behavior Planning for Behavior Tree Generation from Human Instructions｜Xinglin Chen, Yishuai Cai, Yunxin Mao, Minglong Li, Wenjing Yang, Weixia Xu, Ji Wang｜2024-05（v1）/ 2024-06（v2）｜arXiv:2405.07474；IJCAI 2024（GitHub 项目页标注，OpenReview 记 "CoRR 2024"，确切卷期页待核实）｜[OTHER]｜LLM 把自然语言转一阶逻辑目标，OBTEA 生成最小代价 BT｜LLM意图理解＋最优BT规划｜否｜仅仿真（RoboWaiter 数字孪生，ChinaSoft 2023 展示）｜https://arxiv.org/abs/2405.07474 ; https://openreview.net/forum?id=uGqp41nF6L ; https://dids-ei.github.io/Project/LLM-OBTEA/｜一手核实（IJCAI 2024 卷期页待核实）
补充：用户团队（NUDT）单机 BT 生成工作；OBTEA 是 BT Expansion 的最优版扩展。

---

Learning Swarm Behaviors Using Grammatical Evolution and Behavior Trees｜Aadesh Neupane, Michael A. Goodrich｜2019-08｜IJCAI 2019（28th）, pp. 513–520, DOI 10.24963/IJCAI.2019/73｜[OTHER]｜BT-based BNF 语法＋多 agent 语法进化，演化觅食/搬运/巢维护群体行为｜语法进化学习BT｜是（swarm）｜仅仿真｜https://www.ijcai.org/proceedings/2019/0073.pdf ; https://mlanthology.org/ijcai/2019/neupane2019ijcai-learning｜一手核实
补充：KT-BT 与 BT 综述均引用；作者明言「应在物理机器人上验证，本文仅仿真」。

---

Autonomous Acquisition of Behavior Trees for Robot Control｜Bikramjit Banerjee｜2018-10｜IROS 2018, pp. 3460–3467, DOI 10.1109/IROS.2018.8594083｜[OTHER]｜以自主学习自动获取机器人控制 BT，减少手工设计｜学习式BT生成/RL｜否｜否（未核实真机，保守标注）｜https://doi.org/10.1109/IROS.2018.8594083｜二手题录
补充：题录来自 BT Expansion、MRBTP 参考文献（两源一致）；未直接访问出版商页，标二手题录。

---

Combining Context Awareness and Planning to Learn Behavior Trees from Demonstration｜Oscar Gustavsson, Matteo Iovino, Jonathan Styrud, Christian Smith｜2022-08｜RO-MAN 2022（31st IEEE）, pp. 1153–1160｜[OTHER]｜结合上下文感知与规划，从人类示范学习 BT｜示范学习BT｜否｜否（未核实真机，保守标注）｜https://kth.diva-portal.org/smash/person.jsf?pid=authority-person:85516｜二手题录
补充：KTH DiVA 机构库题录；BT 学习（Learning BTs）方向的代表条目之一。

---

Designing Behavior Trees from Goal-Oriented LTLf Formulas（正式出版版题名 Plan Generation via Behavior Trees Obtained from Goal-Oriented LTLf Formulas）｜Aadesh Neupane, Eric G. Mercer, Michael A. Goodrich｜2023-07（v1）/ 2023-12（v2）｜arXiv:2307.06399；ARMS 2023 workshop @ AAMAS 2023（Most Visionary Paper）；Springer AAMAS 2023 Workshops Best and Visionary Papers, pp. 97–122, DOI 10.1007/978-3-031-56255-6_6｜[OTHER]｜把 LTLf 达成目标映射为 PPA 结构 BT，保证成功迹满足公式｜LTLf→BT综合｜否（Fetch 单机）｜仅仿真（key-door 任务）｜https://arxiv.org/abs/2307.06399 ; https://arxiv.org/html/2307.06399 ; https://doi.org/10.1007/978-3-031-56255-6_6｜一手核实
补充：arXiv 题名与 Springer 正式出版题名**不同**，引用时需二选一并注明；见「疑似错标清单」。

---

Synthesis of Correct-by-Construction Behavior Trees｜Michele Colledanchise, Richard M. Murray, Petter Ögren｜2017-09｜IROS 2017, pp. 6039–6046, DOI 10.1109/IROS.2017.8206502｜[OTHER]｜从 LTL 规约多项式时间综合正确构造（correct-by-construction）BT｜形式化综合/正确性｜否｜否（理论工作）｜https://doi.org/10.1109/IROS.2017.8206502｜二手题录
补充：题录由 CASE 2023 参考文献、LTLf→BT 参考文献、BT Expansion 参考文献三处一致给出；未直接访问 IROS 出版页。

---

Towards Blended Reactive Planning and Acting using Behavior Trees｜Michele Colledanchise, David Almeida, Petter Ögren｜2019-05｜ICRA 2019, pp. 8839–8845, DOI 10.1109/ICRA.2019.8794128｜[OTHER]｜形式化分析 BT 混合规划执行的四类优势：动作逆转、外部协作、冗余、运行时扩展｜反应式BT规划｜否｜否（未核实真机，保守标注）｜https://doi.org/10.1109/ICRA.2019.8794128｜二手题录
补充：BT Expansion 与 Pezzato T-RO 2023 共同的理论前作；BT Expansion 的实验基线即此文方法。

---

## C 组｜BT 形式化验证 / 正确性 / 收敛性 / 并发语义

A Framework for Formal Verification of Behavior Trees With Linear Temporal Logic｜Oliver Biggar, Mohammad Zamani｜2020-04｜IEEE Robotics and Automation Letters 5(2):2341–2348, DOI 10.1109/LRA.2020.2970634｜[RAL]｜用 LTL 形式化表达 BT，给出可靠且不破坏模块化的验证算法｜形式化验证｜否｜否（理论＋示例）｜https://doi.org/10.1109/LRA.2020.2970634 ; https://ui.adsabs.harvard.edu/abs/2020IRAL....5.2341B/abstract｜一手核实
补充：**RA-L ≠ T-RO**，本线最易被错标为 T-RO 的条目之一。

---

An Expressiveness Hierarchy of Behavior Trees and Related Architectures｜Oliver Biggar, Mohammad Zamani, Iman Shames｜2021｜IEEE Robotics and Automation Letters 6(3):5397–5404, DOI 10.1109/LRA.2021.3074337｜[RAL]｜建立 BT 与 FSM、决策树、teleo-reactive 等架构的表达能力层级｜形式化语义/表达力｜否｜否（理论工作）｜https://doi.org/10.1109/LRA.2021.3074337｜二手题录
补充：题录来自 FMAS 2024 参考文献页；**[RAL]**，非 T-RO。

---

A principled analysis of Behavior Trees and their generalisations｜Oliver Biggar, Mohammad Zamani, Iman Shames｜2020-08｜arXiv:2008.11906｜[OTHER]｜对 BT 及其泛化架构给出原理性形式分析与语义刻画｜形式化语义｜否｜否（理论工作）｜https://arxiv.org/abs/2008.11906｜二手题录
补充：题录来自 FMAS 2024 参考文献页；是 C1/C2 的理论前身。

---

Formalizing the Execution Context of Behavior Trees for Runtime Verification of Deliberative Policies｜Michele Colledanchise, Giuseppe Cicala, Daniele E. Domenichelli, Lorenzo Natale, Armando Tacchella｜2021｜IROS 2021, pp. 9841–9848, DOI 10.1109/IROS51168.2021.9636129；arXiv:2106.12474｜[OTHER]｜形式化 BT 执行上下文，对慎思策略做运行时验证与监控｜运行时验证/长时任务监控｜否｜否（未核实真机）｜https://doi.org/10.1109/IROS51168.2021.9636129 ; https://dblp.org/pid/139/3426.html｜一手核实
补充：dblp 与 FMAS 参考文献两源一致；同组还有 "A Toolchain to Design, Execute, and Monitor Robots Behaviors"（arXiv:2106.15211），属长时监控工具链。

---

How Behavior Trees Modularize Hybrid Control Systems and Generalize Sequential Behavior Compositions, the Subsumption Architecture, and Decision Trees｜Michele Colledanchise, Petter Ögren｜2017-04｜IEEE Transactions on Robotics 33(2):372–389, DOI 10.1109/TRO.2016.2633567｜[TRO]｜形式化证明 BT 模块化混合控制系统，并泛化子sumption、决策树等经典架构｜BT理论基础/收敛性｜否｜否（理论工作）｜https://doi.org/10.1109/TRO.2016.2633567 ; https://dblp.org/pid/139/3426.html｜一手核实
补充：**[TRO]**；BT 模块化与稳定性证明的奠基论文，被 BT Expansion、Pezzato、IJCAI 2019、CASE 2023 等反复引用。

---

On the Implementation of Behavior Trees in Robotics｜Michele Colledanchise, Lorenzo Natale｜2021｜IEEE Robotics and Automation Letters 6(3):5929–5936；arXiv:2106.15227｜[RAL]｜给出 BT 实现层的形式化语义与工程实现要点｜BT实现语义｜否｜否（未核实真机）｜https://dblp.org/pid/139/3426.html ; https://arxiv.org/abs/2106.15227｜一手核实
补充：dblp 明确 6(3):5929–5936 (2021)；**[RAL]**，非 T-RO。

---

Autonomous Navigation With Online Replanning and Recovery Behaviors for Wheeled-Legged Robots Using Behavior Trees｜Alessio De Luca, Luca Muratore, Nikos G. Tsagarakis｜2023｜IEEE Robotics and Automation Letters 8(10):6803–6810, DOI 10.1109/LRA.2023.3313052｜[RAL]｜BT 实现轮腿机器人在线重规划与动作失败恢复行为｜反应式执行/失败恢复｜否｜是（轮腿机器人平台）｜https://doi.org/10.1109/LRA.2023.3313052｜二手题录
补充：这是与「反应式执行、动作失败恢复」最贴近的 **RA-L** 论文，**极易被错标为 T-RO**；题录来自 FMAS 2024 参考文献页。

---

## D 组｜T-RO 反应式执行/失败恢复交叉 ＋ 评测基准与框架/指标口径

Active Inference and Behavior Trees for Reactive Action Planning and Execution in Robotics｜Corrado Pezzato, Carlos Hernández Corbato, Stefan Bonhof, Martijn Wisse｜2023-01（在线）/ 2023-04（卷）｜IEEE Transactions on Robotics 39(2):1050–1069, DOI 10.1109/TRO.2022.3226144｜[TRO]｜主动推断＋BT 在线选动作，给出收敛性与鲁棒性证明，抗意外扰动｜反应式执行/收敛性/失败恢复｜否（两台移动机械臂各执行相似任务，非协作团队）｜是（两台移动机械臂，仿真＋真实零售环境）｜https://doi.org/10.1109/TRO.2022.3226144 ; https://dlnext.acm.org/doi/abs/10.1109/TRO.2022.3226144｜一手核实
补充：**T-RO 上与「反应式行为规划 / 失败恢复」交叉最贴近的一篇**；主动推断＋BT 的思路正是 A11（IIBT, arXiv:2512.04404）向多机器人延伸的源头，建议在 related work 中并列讨论。注意其 DOI 带 2022 字样、正式卷为 2023 39(2)。

---

Comparison between Behavior Trees and Finite State Machines｜Matteo Iovino, Julian Förster, Pietro Falco, Jen Jen Chung, Roland Siegwart, Christian Smith｜2024-05｜arXiv:2405.16137；Comments: "Submitted to IEEE Transactions on Robotics (T-RO)"，未见正式卷期页｜[OTHER]｜提出反应性/模块化/可读性/设计四类指标，仿真＋真机比较 BT 与 FSM｜评测指标/反应性｜否｜是（真机验证）｜https://arxiv.org/abs/2405.16137 ; https://www.ieee-ras.org/?p=22491/｜一手核实（正式发表待核实）
补充：IEEE RAS 网页有该文的 "Note to Practitioners" 介绍，但 arXiv comment 仍是「已投稿 T-RO」；**无卷期页证据，严禁打 [TRO]**，见「疑似错标清单」。与 D6 存在 text overlap（arXiv admin note）。

---

PARTNR: A Benchmark for Planning and Reasoning in Embodied Multi-agent Tasks｜Matthew Chang 等 20 人（FAIR, Meta；作者按字母序，含 Gunjan Chhablani, Alexander Clegg, Xavier Puig, Akshara Rai, Roozbeh Mottaghi 等）｜2024-10/11｜arXiv:2411.00081｜[OTHER]｜10 万条自然语言人机协作家务任务，评测规划/感知/执行与错误恢复｜评测基准（Habitat 仿真）｜是（人机/多 agent 协作）｜仅仿真（60 房屋、5819 物体、Habitat）｜https://arxiv.org/abs/2411.00081 ; https://arxiv.org/pdf/2411.00081｜一手核实
补充：四类任务（无约束/空间/时序/异构能力）；指标口径含任务完成率、步数、协调与错误恢复；报告 LLM+人需 1.5× 双人步数、1.1× 单人步数。

---

Advances and Innovations in the Multi-Agent Robotic System (MARS) Challenge｜Li Kang, Heng Zhou, Xiufeng Song 等 44 人（arXiv 全名单略）｜2026-01｜arXiv:2601.18733（v1）；MARS Challenge @ NeurIPS 2025 Workshop on SpaVLE｜[OTHER]｜MARS Challenge 规划/控制双赛道，用 VIKI-Bench＋ManiSkill3＋RoboCasa 评测多机协作｜评测基准/竞赛｜是｜仅仿真（含真实场景指标设计）｜https://arxiv.org/abs/2601.18733 ; https://arxiv.org/html/2601.18733 ; https://mars-eai.github.io/MARS-Challenge-Webpage/｜待核实（2026；v1/v2 版本漂移风险）
补充：指标口径——Planning：机器人选择 10%＋计划质量 90%（逐步精确匹配、初始动作前缀正确性、动作类型一致性、步数）；Control：4 类 2/3/4 臂协作任务，每任务 100 次平均成功率；推理限单张 RTX 4090。LLM-MARS（A6）被列为该挑战早期 BT 生成范式。

---

A survey of Behavior Trees in robotics and AI｜Matteo Iovino, Edvards Scukins, Jonathan Styrud, Petter Ögren, Christian Smith｜2022-08｜Robotics and Autonomous Systems 154:104096, DOI 10.1016/j.robot.2022.104096；arXiv:2005.05842｜[OTHER]｜按方法/应用/贡献系统梳理 BT 研究，列出开放研究挑战｜综述（含学习与形式化分类）｜否｜否（综述，不适用）｜https://doi.org/10.1016/j.robot.2022.104096 ; https://kth.diva-portal.org/smash/person.jsf?pid=authority-person:85516 ; https://arxiv.org/abs/2005.05842｜一手核实
补充：related work 的框架性引用；KTH DiVA、出版商 DOI、Scholar 三源一致。

---

On the programming effort required to generate Behavior Trees and Finite State Machines for robotic applications｜Matteo Iovino, Julian Förster, Pietro Falco, Jen Jen Chung, Roland Siegwart, Christian Smith｜2022-09｜arXiv:2209.07392（"submitted to IEEE"；与 arXiv:2405.16137 存在 text overlap）｜[OTHER]｜用圈复杂度/编辑距离量化 BT 相对 FSM 的编程与维护成本｜评测指标/模块化｜否｜仅仿真（移动机械臂取物任务）｜https://arxiv.org/abs/2209.07392 ; https://arxiv.org/abs/2405.16137（admin note）｜二手题录
补充：与 D2 为同一系列工作的前期版本，D2 arXiv admin note 明确标注 text overlap；指标口径可复用（CC、ED、编辑操作计算复杂度）。

---

## 本线检索覆盖说明

**检索与核验方式（截至 2026-11-10）**
- 用户点名的 12 个 arXiv ID 全部逐一访问 `https://arxiv.org/abs/<ID>` 一手核实存在性、真实题名、作者、提交/修订日期、Comments 与 Journal-ref：`2402.02833`、`2312.09348`、`2305.19352`、`2502.18072`、`2008.09393`、`2110.11813`、`2512.04404`、`2605.21901`、`2601.00978`、`2301.08038`、`1502.02960`、`2406.00965`。**结果：12 个 ID 全部真实存在，无一「未检索到」**；其中 `2601.00978` 与 `2406.00965` 另访问 v1 页核对版本漂移，`2601.00978` 另访问 ar5iv 全文核对 Co-Pick/Co-Install 措辞。
- 交叉核验源：arXiv abs/HTML 全文、IEEE Xplore（含 staging 题录页）、ACM DL / AAAI OJS / Springer / VDE VERLAG 出版商页、dblp（Colledanchise 作者页）、KTH DiVA、Luleå 理工大学 DiVA、herolab 作者组页、OpenAIRE、Semantic Scholar / Google Scholar、OATD 学位论文库、GitHub 官方仓库与项目页。
- 反查链路：由 BT Expansion / MRBTP / Pezzato T-RO / FMAS 2024 参考文献页反向补齐形式化验证、LTLf→BT、BT 学习、RA-L 失败恢复等条目，并对每条回源确认卷(期):页码或 DOI。

**覆盖与统计**
- 共 38 条：`[TRO]` 4（A10 Handling Concurrency 38(4):2557-2576 2022；A15 KT-BT 39(5):4114-4130 2023；C5 Colledanchise & Ögren 33(2):372-389 2017；D1 Pezzato 39(2):1050-1069 2023）、`[RAL]` 4（C1、C2、C6、C7）、`[OTHER]` 30。
- 多机器人条目 16 条；标注「是（真机）」的 11 条（A5 CCTA、A6 LLM-MARS、A7 LLM-BRAIn 板载、A9 BBT、A10 T-RO、A11 IIBT、A12 2605.21901、A14 BT+MILP、C7 De Luca、D1 Pezzato、D2 BT vs FSM，按各条实际字段计）；「仅仿真」与「否」占多数，反映多机器人 BT 领域仍以仿真评测为主。
- 时间跨度 2015–2026；2023–2026 条目 20 条，符合「尤其关注最近工作」的要求。

**指标口径汇总（供 related work 与新颖性定位引用）**
- 规划/执行效率：BT 树规模（节点数）、规划时间（planning time / makespan）、动作空间剪枝比、求解规模（如 50 动作 / 20 agent 在 1 s 内）。
- 任务层：成功率 / 任务完成率、任务完成时间、步数、并行度、通信量或网络开销、机器人利用率。
- 知识/协作：知识扩散度、群体功能异质性、通信半径与机会数（KT-BT）；意图共享与冲突消解（MRBTP、2026 Pisa 论文）。
- 基准专用：PARTNR（100k 任务 / 60 房屋 / 步数倍率）；MARS Challenge（机器人选择 10%＋计划质量 90%、每任务 100 次平均成功率）；BT vs FSM（反应性、模块化、可读性、设计；圈复杂度 CC、编辑距离 ED）。
- 仿真/框架平台：`ros_bt_py`（CASE 2023 / ICRA 2024，A3/A4）、MiniGrid+VirtualHome+RoboWaiter（MRBTP、LLM-OBTEA）、CoppeliaSim/KUKA Youbot（BT Expansion）、Habitat（PARTNR）、ManiSkill3+RoboCasa+VIKI-Bench（MARS Challenge）、BehaviorTree.CPP 类工具链（C4 同组的 monitor/toolchain）。

**局限与保留**
- IEEE Xplore 部分全文页需订阅，改用 staging 题录页、DOI、机构库与出版商镜像三源交叉；dblp 直连被 Anubis 反爬拦截，改用其被其他页面引用的题录与 Scholar 记录。
- 标「二手题录」的 9 条（B5、B6、B8、B9、C2、C3、C7、D6 等）未逐页核对真机/页码细节，投稿引用前建议再回 IEEE Xplore/Springer 复核。
- **2026 年条目（A12、A13、A16、D4）一律标「待核实」**：均为 v1/早期版本，存在题名、方法名、作者名单与正式 venue 漂移风险；`2601.00978` 已发生 v1→v2 修订（2026-10-13），`2406.00965` 已发生 v1→v5 更名，均为实证。
- MARS Challenge 一作组 44 人，本清单仅列前三并注明「等 44 人」，未逐人核验，符合「严禁编造作者」要求。
- 未覆盖：BT 在 ROS2 实时性、游戏 AI 原生 BT、纯 RL/进化 BT 的 2025–2026 新预印本全量扫描；本线按「用户点名条目＋直接相关补充」穷举，非全域普查。

---

## 疑似错标清单（本线为错标高发区，逐条给出结论）

1. **`[TRO]` 认定的常见错误**：本线真正 `[TRO]` 只有 4 条（A10、A15、C5、D1）。以下全部**不是 T-RO**：RA-L 4 条（C1 Biggar & Zamani 2020 5(2):2341-2348；C2 Expressiveness Hierarchy 2021 6(3):5397-5404；C6 On the Implementation 2021 6(3):5929-5936；C7 De Luca 2023 8(10):6803-6810）；CASE 2023、CCTA 2023、ICRA 2024、IROS 2020/2017/2021/2018、ISR 2016、AAAI 2021/2025、IJCAI 2019/2024、TASE 2026、RAS 2022、arXiv 预印本，均为 `[OTHER]`。**尤其 C7「在线重规划与恢复行为」最易被误说成 T-RO，实为 RA-L 8(10)。**

2. **「arXiv comment 提到 T-RO」≠ 已发表 T-RO**：A14 `arXiv:2301.08038` 的 Comments 是 "2nd round review at Transaction on Robotics"（投稿第 2 轮在审）；D2 `arXiv:2405.16137` 的 Comments 是 "Submitted to IEEE Transactions on Robotics (T-RO)"，且 IEEE RAS 网页只有介绍、无卷期页；A11 `arXiv:2512.04404` 是 "is submitted RAS Journal"；A6 `arXiv:2312.09348` 是 "submitted to IEEE for possible publication"。四条均**检索不到正式卷期页**，一律 `[OTHER]`＋「正式发表待核实」。

3. **`2402.02833` 后续发表结论**：不是「仍为预印本」，已正式发表于 **ICRA 2024**（DOI 10.1109/ICRA57147.2024.10610515）；但 ICRA 仍属 `[OTHER]`，不是 T-RO、不是 RA-L。

4. **用户怀疑不存在的 2025–2026 arXiv 编号，实测全部存在**：`2512.04404`（2025-12-04）、`2601.00978`（2026-01-02）、`2605.21901`（2026-05-21）均经 arxiv.org/abs 一手核实存在，不得写「未检索到」；另补 `2601.18733`（2026-01-26，MARS Challenge）。错标点在于**题名/主题与用户描述不符**，而非编号虚构。

5. **「Co-Pick/Co-Install coalition BT」= 项目内部动作名，非题名**：用户所指 `arXiv:2601.00978` 真实题名为 "From Perception to Symbolic Task Planning: Vision-Language Guided Human-Robot Collaborative Structured Assembly"（Yanyi Chen, Min Deng），v1/v2 题名一致；全文 Fig.12–13 确有 Co-Pick / Co-Install 协作 BT 子树与同步节点，属技术细节。正式 venue 是 **TASE 2026**（DOI 10.1109/TASE.2026.3739177），**TASE ≠ T-RO**。

6. **「IIBT」= 方法名，非题名**：`arXiv:2512.04404` 真实题名 "Bridging Probabilistic Inference and Behavior Trees: An Interactive Framework for Adaptive Multi-Robot Cooperation"，IIBT = Interactive Inference Behavior Tree；"submitted RAS Journal" 非 T-RO。

7. **「Belief Behavior Trees / BBT」**：`arXiv:2008.09393` 真实题名 "Task Planning with Belief Behavior Trees"（Safronov, Colledanchise, Natale），IROS 2020 pp.6870-6877；**单机、部分可观测任务规划，不是多机器人**，勿计入多机 BT 直接工作。

8. **「Handling Concurrency in Behavior Trees」年份/卷期**：`arXiv:2110.11813` 首投 2021-10，正式发表为 **IEEE T-RO 38(4):2557–2576 (2022)**，DOI 10.1109/TRO.2021.3125863；用户若写 2023 或 2021 卷期均需更正。dblp、Scholar、出版商三源一致。

9. **「KT-BT」与「T-RO 2023 39(5):4114-4130 那篇」是同一篇**：真实题名 "KT-BT: A Framework for Knowledge Transfer Through Behavior Trees in Multirobot Systems"，Sanjay Sarma Oruganti Venkata / Parasuraman / Pidaparti，DOI 10.1109/TRO.2023.3290449，arXiv:2209.02886；**合并为一条，勿重复计数**。部分题录（herolab）把卷号误写成 30，正确为 39(5)。

10. **一稿两题名（勿算两篇独立工作）**：`arXiv:1502.02960` "Adaptive Fault Tolerant Execution of Multi-Robot Missions using Behavior Trees" 与 ISR 2016 "The Advantages of Using Behavior Trees in Multi-Robot Systems" 同四作者、摘要近乎逐句相同，是同一工作的预印本版与会议版；且 VDE/IEEE Xplore 官方题名拼作 "**Mult**-Robot Systems"（漏 i），KTH/Google Scholar 作 "Multi-Robot Systems"。

11. **同一 arXiv ID 的版本漂移（引用必须标版本）**：`arXiv:2406.00965` v1（2024-06-03）题名 "Efficient Behavior Tree Planning with Commonsense Pruning and Heuristic"、方法名 HOBTEA、9 位作者；v5（2025-03-07）更名 "HBTP: Heuristic Behavior Tree Planning with Large Language Model Reasoning"、7 位作者。用户提示的「v1/v2 方法名可能不同」在本条得到实证。

12. **arXiv 题名 ≠ 正式出版题名**：`arXiv:2307.06399` "Designing Behavior Trees from Goal-Oriented LTLf Formulas" 的 Springer 正式版题名为 "Plan Generation via Behavior Trees Obtained from Goal-Oriented LTLf Formulas"（AAMAS 2023 Workshops, pp.97-122）；引用需注明所用版本。

13. **文本重叠，非完全独立工作**：`arXiv:2312.09348`（LLM-MARS）被 arXiv admin note 标注与 `arXiv:2305.19352`（LLM-BRAIn）text overlap；`arXiv:2405.16137` 被标注与 `arXiv:2209.07392` text overlap。related work 中宜作「同组系列工作」处理。

14. **用户本人论文的标签**：`MRBTP`（arXiv:2502.18072）是 **AAAI 2025 Oral（Top 4.6%）, pp.14548-14557**，属 `[OTHER]`，不是 T-RO 扩刊本身；其单机前身为 AAAI 2021 BT Expansion 与 IJCAI 2024 LLM-OBTEA，宜在投稿中作为「本组前期工作」明确定位。

15. **编号邻近误用**：CCTA 2023 那条的正确 arXiv ID 是 `2304.01976`，检索页里出现的 `2304.01902` 是 prevnext 相邻编号，非本文；`arXiv:2309.08253` 是 CASE 2023 分布式 BT 的预印本，勿与 ICRA 2024 `2402.02833` 混淆（同一 FZI 团队的两篇不同工作）。

16. **2026 条目统一风险提示**：A12 `2605.21901`、A13 `2601.00978`、A16（2026 Pisa 学位论文）、D4 `2601.18733` 均标「待核实」——预印本可能改名、改方法名、补作者或转正式 venue；`2601.00978` 已由 v1 修订到 v2（2026-10-13），A13 与 TASE 卷期页仍需在投稿前复核。
