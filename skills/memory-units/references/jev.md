# Jev 决策

Jev 是记忆机制的语义决策层。主 AI 求解与提炼；程序核对精确身份、时间、权限及实际文件。沿当前任务/使用者授权调用外部模型，只发送判断所需材料和可追溯定位，不发送密钥或无关私有资料。已知上下文足够时直接做，不先为“是否调用”再发一个请求。

## 问什么

| 位置 | 判断及原语 |
| --- | --- |
| 找回记忆 | 每条候选独立 Noul：是否有助于当前具体缺口；保留多项可能相关，不用一次 Choice 充当完整清单 |
| 补读 | 对任务、已读原文和实际缺口问 Noul：是否还缺会改变行动的关键条件；标题不能证明已经足够 |
| 收入 | 对可复用用途、作用范围、去向问具体 Choice，包含 unknown/工作区/不写；互斥选项定义清楚 |
| 更新 | 对两段原文及范围/时间问重复、补充、冲突；需要依赖前一结果的问题后发 |
| 拆合与关联 | 对具体独立用途/更新时机或关系作用提问，不让相似度单独决定合并 |
| 维护 | 对实际变化问复核、替代、退出；未知先回证据，不直接归为无价值 |

Noul 的 `noul` 是 P(yes)，没有 confidence。Choice/Score 的 confidence 描述概率分布集中程度，不证明事实真实。Score 使用 2–10 个明确有序等级，返回 0 到等级数减一之间的期望位置。阈值须按动作和实际标注案例验证；没有校准的自动门槛时只用结果辅助排序、补证据与人工/主 AI 复核，不能凭统一 0.8 批量丢候选或覆盖事实。

## 如何调用

随附 `scripts/judge.py`、`jev_client.py`、`jev_protocol.py` 使用标准库访问 TypeSafe 原生 API。无需 Jevify、特定机器安全脚本或另装 SDK；已有可用安全启动器/SDK 可复用，但结果仍须按同一协议校验。默认仅进程环境 `TYPESAFE_API_KEY`，不扫描工作区 `.env`。

先从设备配置/现有启动器选实际模型，必要时查 [官方模型](https://docs.typesafe.ai/models)；以下版本仅是核对时的示例，不限制未来可用版本。把实际候选原文/摘要和条件写入 state，保留 ID、路径、正文指纹和出处。

```json
{
  "model": "jev-1.14.0",
  "decision_context": {
    "policy_version": "relevance-v1",
    "task_id": "实际任务身份",
    "as_of": "2026-12-03",
    "evidence_sha256": "实际证据指纹"
  },
  "state": {
    "task": "查询示例项目是否有确认的安装条件",
    "items": [{"id":"example-1","path":"示例项目.md","text":"尚未核对安装条件，只记录待查事项。"}]
  },
  "questions": {
    "relevant_1": {
      "type": "noul",
      "instructions": "items[0].text 是否提供 task 所需的已经确认的安装条件？待查事项不算确认条件。",
      "criteria": {"true":"有确认条件","false":"没有确认条件或仅待查"}
    },
    "destination_1": {
      "type": "choice",
      "instructions": "对 items[0] 中的未核对现场选择此次归属。仅据给定证据。",
      "criteria": {"workspace":"待查现场留任务工作区","memory":"证据已支持可复用结论","unknown":"缺少决定归属的事实"}
    }
  }
}
```

此示例是虚构的连通/语义试题，不写进知识库。只按提供方当前模型的请求/问题硬限制分批；不另设记忆读取软配额。独立问题共享 state 合批；同批问题看不到彼此答案。相关问题分阶段执行，或明确假设再由代码选适用分支。问题 ID 不向模型传达语义，目标写在 instructions 中。

```text
python scripts/judge.py <request.json> --dry-run
python scripts/judge.py <request.json> --output <私有或授权工作区/result.json> --cache-dir <私有state/jev-cache>
```

真正判过才有 `judgments.*.status=judged`。完整返回 judged；部分有效返回 partial；无有效结果 unjudged。输出保留原生合法 answers、逐项结果、unjudged_ids、errors、请求/实际模型、协议及问题上下文版本。CLI 对 partial/unjudged 返回非零，但完整结果文件仍保留有效项；每个动作只消费自己必需且有效的判断。

校验范围：请求结构/ID/题型/criteria；响应 ID 完整性、额外项、题型、有限概率、Choice 候选、Score 范围、分布与返回模型。错误不是“否”，缺少去向判断不能默认新建。先核原文或修问题定义，再对未判项重试；超时/额度/授权故障给具体缺项并保留现场。

## 缓存与证据

`recall.py` 在本地先排除无关范围。精确版本模型的完整有效响应按候选复用，模型、任务、查询、作用域、日期、候选指纹或策略变化都会重新判断。未命中项合批发送，未判项仍留在结果。私有 `jev-cache/recall-recent.json` 最多保留 512 条候选指纹与分数，不含正文。查看 `cache_hits`、`jev_calls` 和 `judgment.candidate_indices` 区分缓存与本次调用。独立的 `judge.py` 仍使用请求级缓存。

只缓存校验完整的响应；缓存坏文件丢弃重取。证据、任务条件、问题、协议/政策版本进入身份，时间判断必须含 as_of；正文变了就换指纹与请求。固定版本模型可缓存，移动 alias 每次访问提供方以解析当前模型；请求模型与实际模型分开记。API 成功但缓存写失败会保留可用判断，单独报告 cache_error。

判断输出和 API usage 不成为知识正文；保留在设备私有目录或本任务授权共享的研究工作区。除非确需保存新的用户知识，不因每次判断/读取更新 Markdown 日期。

官方依据：[System One](https://docs.typesafe.ai/api/system-one)、[Noul](https://docs.typesafe.ai/primitives/noul)、[Confidence](https://docs.typesafe.ai/confidence)。`jev_client.py` 基于 Jevify MIT 客户端修改，原作者归属保留在 `LICENSE-JEVIFY.txt`。
