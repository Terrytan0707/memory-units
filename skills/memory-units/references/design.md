# 设计依据与取舍

本实现借鉴记忆机制，不宣称文件和生物神经元逐个等价。脑内记忆痕迹分布于细胞集合；这里的记忆元是软件中可独立唤起、带条件与关联的知识单位。

长期知识留 Markdown，短期经历留工作区，工作记忆是当前任务选择的组合；程序性记忆（肌肉记忆的类比）由稳定 Skill、Hook 和可复用脚本承接。

| 启发 | 工程落点 |
| --- | --- |
| 工作记忆维持目标与必要材料 | 当前任务记录缺口和所选证据；足够即停，不让全库常驻上下文 |
| 快速经历与渐进巩固 | 工作区留现场，在确认、验证或维护触发时收入可复用知识 |
| 线索唤起和关联激活 | 稳定身份、标题、真实别名、词法/已有 RAG 与有类型的可读链接组合 |
| 再次使用时更新知识 | 来源、范围、有效时间分别记录；纠正修原页，历史退出默认当前使用 |
| 选择性遗忘 | 无用过程不收入；被替代知识保留必要历史，重要低频知识仍可检索 |

参考：[记忆痕迹，Science 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7577560/)、[互补学习系统，1995](https://pubmed.ncbi.nlm.nih.gov/7624455/)、[工作记忆，2012](https://www.annualreviews.org/content/journals/10.1146/annurev-psych-120710-100422)、[检索线索实验，1975](https://alicekim.ca/WisemanTulving1975.pdf)、[遗忘的适应性作用，2017](https://pubmed.ncbi.nlm.nih.gov/28641107/)。部分旧论文只依据可得摘要/作者公开副本，不以脑机制承诺本实现效果。

## 从开源借什么

| 项目/论文 | 借鉴与边界 |
| --- | --- |
| [Basic Memory](https://github.com/basicmachines-co/basic-memory/blob/main/NOTE-FORMAT.md) | Markdown 真源、可读关系、派生索引可重建；当前无需部署其 MCP 服务 |
| [A-MEM，2025](https://arxiv.org/abs/2502.12110) | 独立单元、关联与渐进组织；不让模型随相似性改写事实 |
| [HippoRAG 2，ICML 2025](https://proceedings.mlr.press/v267/gutierrez25a.html) | 直接事实查询与关联查询兼容；真实需求证明收益才增强图检索 |
| [Graphiti](https://github.com/getzep/graphiti) | 来源与事实有效时间分开；当前无需图数据库 |
| [LangGraph Memory](https://docs.langchain.com/oss/python/concepts/memory) | 任务状态与跨任务知识按范围分开；不要求重写 agent 框架 |
| [Letta Code](https://github.com/letta-ai/letta-code) | 显式记忆编辑和宿主事件边界；不要求常驻服务 |
| [Mem0](https://github.com/mem0ai/mem0) | 多信号及时间意识；当前版本与早期更新策略有变化，不采用无选择累积，不把平台性能数字当作本实现实测 |
| [Microsoft GraphRAG](https://github.com/microsoft/graphrag) | 图与汇总适合特定大资料任务；当前不引入昂贵的全库图抽取 |
| [LongMemEval](https://github.com/xiaowu0162/LongMemEval)、[V2](https://github.com/xiaowu0162/LongMemEval-V2) | 借更新、时间、多会话、工作流和未知拒答场景做测试，不引入其大型评测依赖 |

以上是截至 2026-12-03 核对的机制与选择，链接未来可能变更。默认实现为本地文件程序 + 可选宿主 Hook + Jev，不要求装表中任何项目。词法漏召回先补真实别名/关系/查询改写；仍有实际瓶颈才复用 embedding/RAG，避免为小库部署整套图服务。

## 怎样评价

随附离线测试和 `tests/scenarios.json` 使用虚构夹具，验证自然问法/别名、作用域、时间、关系组合、无答案、更新幂等、坏 API 与外部变更。预期来自夹具事实，和 Jev 输出分开。真实验证另在授权任务中运行，记录关键事实召回、错误范围、旧事实误用、未知拒答、重复收入、主模型实际读取量、Jev 次数和端到端时间；没有实测就不给准确率或节省比例。不同环境的阈值按实际标注任务校准。
