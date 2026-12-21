# 程序接口

使用实际选定 Python，脚本路径相对本 Skill。核心命令不调用模型、不启动后台、不安装插件；AI 按 Skill 在语义决策位置调用 `judge.py`。

```text
python scripts/memory.py --config <profile.json> status
python scripts/memory.py --config <profile.json> --output <工作区/candidates.json> search "如何在新设备接入记忆元和Hook" --as-of 2026-12-03
python scripts/memory.py --config <profile.json> read <稳定ID或相对路径或明确别名>
python scripts/memory.py --config <profile.json> read <路径> --section "安装条件" --as-of <当前任务日期>
python scripts/memory.py --config <profile.json> check
python scripts/memory.py --config <profile.json> refresh
python scripts/memory.py new-id
```

`--config / --output` 是子命令之前的全局参数。UTF-8 JSON 输出；`--output` 写完整结果，只打印简短数量与路径，适合让程序准备 Jev 输入而不把所有候选灌入主模型。当前任务日期由宿主上下文给出；未指定 as-of 时程序用执行设备日历并返回实际日期。

## 精简上下文与按需复核

```sh
python scripts/memory.py --config profile.json context "Atlas" --limit 3 --budget 1200
python scripts/memory.py --config profile.json review --path "atlas.md"
python scripts/memory.py --config profile.json search "Atlas" --include-history
```

`context` 默认最多 3 页、每页 4 条完整原文，标题与摘录合计最多 1200 个字符，不含 JSON 和路径。优先取结论、约束与未完成事项，跳过代码围栏、勾选完成项和可识别的历史小节。过长的行可能被跳过，结果为空不等于没有资料。根据 `more`、`not_shown` 和正文行号按需展开。摘录不能替代完整前提。

搜索默认排除历史及候选状态、过期和待复核事实、来源记录、原始资料、待归资料和归档目录。目录匹配完整名称，也识别 `20_原始资料` 等数字前缀及 `raw`、`inbox`、`archive`。在本机 profile 增加 `"exclude_dirs": ["草稿"]` 可补充目录名。筛选是检索策略，不是访问控制。需要追溯用 `search --include-history` 或精确读取。

`context` 与 `recall.py` 默认跳过按需页和标记为导航的页面。查询正好等于项目名并有对应 `project:项目名` 时优先限定该项目。要补查跨项目和全局约束请用 `search`。被要求复核的匹配项另列在 `review_required`。完整复核用 `review`，见[维护](maintenance.md)。

## 候选较多时

使用随附 recall.py 直接在程序内准备候选、调用 Jev 并保存排序，避免主 AI 先读完大列表再筛：

```text
python scripts/recall.py "如何在新设备接入记忆元和Hook" --task "当前要在另一设备接入已有知识库，缺少接入步骤" --config <profile> --as-of <任务日期> --output <工作区/recall.json>
```

该命令只读知识，模型来自 --model 或 profile.jev_model；凭据沿现有安全环境。每项候选独立 Noul，输入含摘要、路径、范围、状态与原文指纹；完整结果在文件，只打印状态、数量和 suggested_first_read。可先读该提示对应原文，按任务缺口再补读；提示只是排序第一项，不能当作完整答案，也不应把整个结果文件直接载入主模型。所有有效概率与未判候选都保留，默认不设自动排除门槛；AI 根据任务缺口先读最有用的原文，验证条件后决定是否继续，不能把排名当事实。找全任务先本地 search，处理全部候选及未判项，不把排序首项当全部答案。服务硬限制需要分批时按当前模型限制拆独立候选，不能把整批失败当空结果。

`--dry-run` 只生成请求，不使用模型。请先检查请求是否允许外发。`recall.py --include-history` 会把追溯资料、按需页和导航也纳入可外发范围，默认不要开启。

## 查找和读取

先稳定 ID/相对路径/归一化标题/实际别名，再英文词与中文连续词片段。词法分数只排候选，不证明相关性。默认候选不包含候选、待核、历史、失效或已替代生命周期及有效期之外的页；`--include-history` 追溯这些材料。`on_demand` 仍可被搜索，只不常驻载入。读明确路径时返回原文与 withheld_reason，AI 按实际任务和时间使用，不把历史当当前事实。

`--scope` 是精确作用域筛选；未限定时输出原 scope，由 Jev 结合任务判断。实际项目规则通常还需同用适用的全局规则；不要靠 scope 字面相等推断所有关系。旧 `general` 不自动成为用户全局偏好。

`read --section` 返回该标题块和条件/来源等必要相邻块、元信息、内容指纹、出入关系；出现歧义就返回 ambiguous，不猜同名页。确有关系缺口时才沿实际目标继续 read；主 AI 记录已经读取的稳定 ID/指纹避免环路。没有答案返回缺项，不推出“现实中不存在”。

每次检索/读取先扫描文件内容指纹，复用未变页面的派生索引；同步、外部编辑、改名、删除会使索引更新。缓存只在 local_state，可删除后 refresh。扫描由程序读盘，不等于把整库加载到模型。大库有实际性能瓶颈才接现有 RAG 候选；RAG 结果必须带真实路径/ID/原文位置，最终仍读取当前 Markdown。

## 写入计划

AI 先完成用途/范围/已有正文匹配及 Jev 判断，再依据实际读取结果产生计划。`operation_id` 为同一逻辑操作的稳定 ID，重试复用；新修改用新 ID。`before_sha256` 来自实际 read；新页为 JSON null。无需 Hook token 就能执行用户已授权保存。

```json
{
  "operation_id": "task-example-01",
  "reason": "用户确认一条以后复用的项目约定",
  "operations": [{
    "path": "10_知识/20_项目/示例项目.md",
    "id": "mem-example",
    "role": "memory",
    "before_sha256": null,
    "after": "---\nid: mem-example\ntype: 记忆元\nscope: project:示例项目\nstatus: 现行\nupdated: '2026-12-03'\n---\n# 示例项目约定\n\n这里填写已经确认的知识、条件及来源。\n",
    "evidence": ["这里填写已经确认的知识、条件及来源。"]
  }]
}
```

这是虚构接口示例，不作为用户事实。真实新 ID 用 `new-id`。源文本和判断材料留工作区；对新增事实给真实依据。plan 中字符串里的 `\n` 是 JSON 转义，程序解码后才是 Markdown 换行；不要从 shell 插值拼接有用户文本的命令。

```text
python scripts/memory.py --config <profile> apply <plan.json>
python scripts/memory.py --config <profile> apply <plan.json> --apply
```

第一条预检，第二条才修改。现行记忆元及项目页会检查同范围重复正文、重复长段、显式新增变更日志和日期式尾部追加。判定为重复时，先回到提示的页面更新唯一正文。确有必要的历史原件按实际类型和归档位置保存。语义相似和动态事实仍需核实。所有页先校验路径、稳定身份、元信息和引用。只支持知识文件夹内非隐藏 `.md`，拒绝越界、绝对路径、符号链接逃逸、重复 ID 和模糊引用；同一页的修改先合为一项。新记忆元 `role=memory`；纯链接导航 `navigation`；现有路由、项目/原始资料按用途保留，`id` 与实际元信息一致，可为 null。不要通过 role 规避知识正文规则。

程序按页核对前提、原子替换、实际读回，逐页保存进展并刷新索引。结果包括 `no_change / saved / partial / conflict / deferred`，附各页状态、实际证据和当前读回；多文件不是整体事务。局部成功后只补未完成页。索引写失败与正文保存成功分开返回，修复私有目录后 refresh。

**成功操作重试不回放旧正文**：返回原保存结果，并单独核对当前原文/证据；后续合法编辑不把原成功改成执行失败。相同 operation_id 配不同计划会被拒绝。若新事实替代旧事实，应按新操作处理，不能复用旧结果作当前事实证明。

`conflict` 先读当前文件并合并，经核对形成新计划。`partial` 先检查每页，保留成功部分。私有锁只保护共用同一 state 的本地进程；写前检查与原子替换不能保护异步镜像的离线双写，见 [同步](devices-and-sync.md)。删除/移动原文没有自动命令：确有授权再协调当前引用、ID 与恢复来源，不能通过索引文件代替修改 Markdown。

`check` 报 YAML、重复 ID、断链/歧义与兼容警告，不等于证明事实正确或模型决策正确。代码围栏内的演示链接不作为真实引用。

## 维护入口

`maintain` 核对变化与到期项，`scopes` 生成范围建议，`quarantine` 预览单项移出。参数、权限和恢复步骤见[维护](maintenance.md)。
