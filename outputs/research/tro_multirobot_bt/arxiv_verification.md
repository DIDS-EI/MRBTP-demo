# arXiv 一手核验（官方 Atom API，2026-11-10）

请求 15 个 ID，API 返回 15 条。
字段：首次提交 published / 最近更新 updated / comments（常含投稿状态）/ journal_ref（期刊卷期，若已发表）。

| arXiv ID | 是否检索到 | 标题 | 作者 | submitted | updated | comments | journal_ref |
|---|---|---|---|---|---|---|---|
| 2110.11813v1 | 是 | Handling Concurrency in Behavior Trees | Michele Colledanchise; Lorenzo Natale | 2021-10-22 | 2021-10-22 | preprint version accepted to be published in IEEE Transaction on Robotics. arXiv admin note: text overlap with arXiv:1908.01539 | IEEE Transactions on Robotics, 2021 |
| 1809.04898v1 | 是 | Improving the Parallel Execution of Behavior Trees | Michele Colledanchise; Lorenzo Natale | 2018-09-13 | 2018-09-13 | — | 2018 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS) |
| 2008.09393v1 | 是 | Task Planning with Belief Behavior Trees | Evgenii Safronov; Michele Colledanchise; Lorenzo Natale | 2020-08-21 | 2020-08-21 | Acccepted to 2020 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS) | — |
| 2301.08038v2 | 是 | A Unified Architecture for Dynamic Role Allocation and Collaborative Task Planning in Mixed Human-Robot Teams | Edoardo Lamon; Fabio Fusaro; Elena De Momi; Arash Ajoudani | 2023-01-19 | 2023-09-25 | 18 pages, 20 figures, 2nd round review at Transaction on Robotics | — |
| 2405.16137v1 | 是 | Comparison between Behavior Trees and Finite State Machines | Matteo Iovino; Julian Förster; Pietro Falco; Jen Jen Chung; Roland Siegwart; Christian Smith | 2024-05-25 | 2024-05-25 | Submitted to IEEE Transactions on Robotics (T-RO). arXiv admin note: text overlap with arXiv:2209.07392 | — |
| 2406.00965v5 | 是 | HBTP: Heuristic Behavior Tree Planning with Large Language Model Reasoning | Yishuai Cai; Xinglin Chen; Yunxin Mao; Minglong Li; Shaowu Yang; Wenjing Yang; Ji Wang | 2024-06-03 | 2025-03-07 | — | — |
| 2402.02833v1 | 是 | Behavior Tree Capabilities for Dynamic Multi-Robot Task Allocation with Heterogeneous Robot Teams | Georg Heppner; David Oberacker; Arne Roennau; Rüdiger Dillmann | 2024-02-05 | 2024-02-05 | To be published in the Proceedings of the IEEE International Conference on Robotics and Automation 2024 (IEEE ICRA 2024) | — |
| 2502.18072v1 | 是 | MRBTP: Efficient Multi-Robot Behavior Tree Planning and Collaboration | Yishuai Cai; Xinglin Chen; Zhongxuan Cai; Yunxin Mao; Minglong Li; Wenjing Yang; Ji Wang | 2025-02-25 | 2025-02-25 | — | — |
| 2512.04404v1 | 是 | Bridging Probabilistic Inference and Behavior Trees: An Interactive Framework for Adaptive Multi-Robot Cooperation | Chaoran Wang; Jingyuan Sun; Yanhui Zhang; Changju Wu | 2025-12-04 | 2025-12-04 | 34 pages, is submitted RAS Journal | — |
| 2601.00978v2 | 是 | From Perception to Symbolic Task Planning: Vision-Language Guided Human-Robot Collaborative Structured Assembly | Yanyi Chen; Min Deng | 2026-01-02 | 2026-10-13 | — | Published in IEEE Transactions on Automation Science and Engineering, 2026 |
| 2605.21901v1 | 是 | Higher Order Reasoning for Collaborative Communicationless Mobile Robot Operations | Jonathan Reasoner; Nicola Bezzo | 2026-05-21 | 2026-05-21 | — | — |
| 1502.02960v1 | 是 | Adaptive Fault Tolerant Execution of Multi-Robot Missions using Behavior Trees | Michele Colledanchise; Alejandro Marzinotto; Dimos V. Dimarogonas; Petter Ögren | 2015-02-10 | 2015-02-10 | — | — |
| 2312.09348v1 | 是 | LLM-MARS: Large Language Model for Behavior Tree Generation and NLP-enhanced Dialogue in Multi-Agent Robot Systems | Artem Lykov; Maria Dronova; Nikolay Naglov; Mikhail Litvinov; Sergei Satsevich; Artem Bazhenov; Vladimir Berman; Aleksei Shcherbak; Dzmitry Tsetserukou | 2023-12-14 | 2023-12-14 | 2023 IEEE. This work has been submitted to IEEE for possible publication. arXiv admin note: text overlap with arXiv:2305.19352 | — |
| 2305.19352v1 | 是 | LLM-BRAIn: AI-driven Fast Generation of Robot Behaviour Tree based on Large Language Model | Artem Lykov; Dzmitry Tsetserukou | 2023-05-30 | 2023-05-30 | 10 pages, 5 figures | — |
| 2309.08253v1 | 是 | Distributed Behavior Trees for Heterogeneous Robot Teams | Georg Heppner; Nils Berg; David Oberacker; Niklas Spielbauer; Arne Roennau; Rüdiger Dillmann | 2023-09-15 | 2023-09-15 | To be published in the Proceedings of the IEEE 19th International Conference on Automation Science and Engineering (IEEE CASE 2023) | 10.1109/CASE56687.2023 |

## 判定要点

- `journal_ref` 为空 + comments 只写「submitted / accepted / to appear」→ 不能标为已发表于 T-RO。
- `published` 与 `updated` 不同 → 存在 v1/v2 版本漂移，方法名与题名可能改动。
- 本表由 arXiv 官方 API 生成，属一手元数据；但「comments 里作者自称被某刊录用」仍需出版社题录二次确认。
