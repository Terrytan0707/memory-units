# 宿主接入与 Hook

Skill 定义记忆行为，核心程序可靠读写，Jev 处理语义决策，Hook 只提供宿主切入点。由执行设备处理，不依赖规则作者或最初聊天。

## 无 Hook 的基础用法

按 [搭建](setup.md) 准备 Python、PyYAML、设备绑定与 Jev。AI 在任务开始、出现有价值变化、收尾或维护触发时按 SKILL.md 执行。没有事件能力仍能完整读写；Hook 的作用是及时唤起流程和跟踪已激活操作，不是知识保存权限。

## 可选的原生 Hook

随附 `scripts/hook.py` 使用标准库，接收 native host 的 JSON stdin，返回 JSON stdout；不连接模型、不扫全文、不启动常驻程序。绑定的是实际私有 profile。需要原生会话身份；不同宿主字段不同则先写薄字段映射，不假装所有宿主可直接加载一种 hooks.json。

```text
<绝对Python路径> <绝对skill路径>/scripts/hook.py --config <私有profile> event
```

由 AI 按当前宿主官方 schema 将这个命令接到实际支持的事件：

| 事件 | 行为 |
| --- | --- |
| UserPromptSubmit | 记录真实会话/轮次；给短入口和本轮 token；未变化规则在同会话复用，不读入整个知识库 |
| SessionStart / compact | 给实际入口，让任务按需恢复规则 |
| SubagentStart | 只读提示，不把父 token 发给子任务 |
| Stop | 无候选/操作直接结束；只核对已激活的候选和真实未决操作，失败留具体待办 |

普通任务无需主动提交“无变化”。真正出现候选时才跟踪：

```text
python scripts/hook.py --config <profile> activate --token <真实当轮token> --reason <实际新增候选>
python scripts/hook.py --config <profile> activate --token <同一token> --reason <计划用途> --operation-id <实际memory.py操作ID>
python scripts/memory.py --config <profile> apply <对应plan.json> --apply
```

操作 ID 已跟踪时 Stop 会核对私有保存结果。无需收入可 `review --disposition none/excluded --reason <实际判断>`；保存故障 `review --disposition deferred --reason <实际未完成内容>` 后在用户回复简述真正缺项。不得用 none 跳过已经存在的写操作。

宿主真实事件通过其 stdin 提供 `hook_event_name / session_id` 和可用的 `turn_id / subagent_id` 等；不要用编造事件获取 token。Stop 最多提醒一次本次实际未决项，再保留待办正常结束，防止无限重试。新轮次提醒前轮实际未决状态，不清空旧记录。父任务统一收入，子任务只返回结论；子任务不得借父 token 消掉父未决项。

可选 PostToolUse 仅在宿主实际支持、且发生相关文件变化时标记索引待刷新；核心每次操作也会检查变化，所以不必为每个工具结束安装新模型调用。压缩前/交接只保存工作区必要现场。具体定时维护复用已有调度，见 [维护](maintenance.md)。

## 复用已有 Codex 插件

若已安装并启用 codex-obsidian-memory 的 Star Core 适配，沿插件现有 Hook/启动器使用同一 profile，**不要再挂第二套相同事件**。新版适配器将文件写入交 `memory.py`，生命周期交本 Skill 的 `hook.py`；旧 submit/attest/review 只是兼容接口。标准上游插件没有这个本地适配时，不能只因同名便宣称支持；基础 Skill 或宿主原生 Hook 可直接使用。

```text
python scripts/memory_runtime.py status
python scripts/memory_runtime.py bind-codex --profile <实际profile> --vault <已有知识目录> --entry <实际入口> --workspace <工作区> --memory-python <含PyYAML的Python>
<同一绑定命令> --apply
```

绑定命令从实际 `CODEX_HOME`/当前用户发现配置，核对启用状态及安装路径；多份缓存歧义时从宿主解析当前路径并提供 `--plugin-root`，不能随便挑一版。绑定会保存实际 entry、Skill 路径与执行 Python，保留原 enabled/自定义 local_state 和其他字段；它不安装插件、不更改全局 AGENTS、不启动同步。既有活跃任务先完成，私有状态迁移单独办理。

配置的 writer 指当前实际设备，queue 是当前私有兼容操作记录目录；提交立即就地执行并读回。旧远程请求按其真实状态收尾，不能改旧 writer/token 来制造成功。只升级当前设备不能宣称其他设备已安装。

安装配置与运行成功分开看：源码 → 管理器部署 → 当前安装定义 → 宿主发现/真实事件。Windows 插件启动器应在启动 shell 内解析 PLUGIN_ROOT，避免把其他 shell 的变量语法原样传给 PowerShell。修改 Hook 命令后走宿主正常审阅与信任；不编辑信任摘要。

## 故障定位

没有本轮 token：核对真实事件、执行用户、CODEX_HOME/profile、命令、Python 和 sessions/turns。已授权的保存仍可用核心 apply 就地完成；自动触发故障单独处理，不转成等另一台电脑。

测试合成事件只证明程序分支。真实验证必须观察新用户任务的宿主事件及其结果；本轮加载了旧定义时等宿主正常重载/下一条自然任务，不假报即时生效。[Codex 官方 Hooks](https://learn.chatgpt.com/docs/hooks) 是能力参考，实际安装版本与支持事件为准。
