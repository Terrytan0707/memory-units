# 让 AI 帮使用者搭建

目标：使用者给出本 Skill 和知识位置，AI 准备依赖、绑定真实目录并完成小型验证。以下路径参数由当前环境发现或使用者选择，示例中的占位名称不是依赖。

## 先发现，再补缺项

1. 定位本 `SKILL.md` 所在目录、当前宿主、操作系统、可用 Python。读取已有知识入口及实际设备配置；原目录、ID、同步选择和私有状态优先复用。
2. 只补无法发现的知识文件夹、实际入口、任务工作区，以及是否已有 Jev 安全调用入口。新用户首次可一次问清这些缺项；有现成配置时直接接续。
3. 检查下表。新建环境优先使用设备私有目录中的 venv；已有可用环境就复用。不要把某人的用户名、Python 缓存目录、盘符、DPAPI 文件名、插件版本路径当成前提。

| 组件 | 必需性与准备方法 | 验证 |
| --- | --- | --- |
| 支持 Skill/文本指令与文件工具的 AI | 必需。让宿主发现整个 `memory-units` 文件夹，或直接让 AI 读取其中 SKILL.md | 能读入口及调用文件工具 |
| Python 3.11+，含 venv、pip | 配套程序必需。先找 `python3` / `python` / Windows `py -3`，核对实际版本；缺少时按当前系统使用 python.org、系统包管理器或组织已有安装源 | `<选定Python> --version`；venv Python 能运行 |
| PyYAML 6.0.2 至 7 之前 | 唯一第三方 Python 依赖，来自 `requirements.txt`，用于安全解析完整 YAML；通常有 wheel，无需编译器 | `<选定Python> -c "import yaml; print(yaml.__version__)"` |
| Jev / TypeSafe | 仅外部语义判断需要，本地检索、检查和写入无需账号；联网可访问 `https://api.typesafe.ai`、TLS 根证书有效、账号有可用模型和额度。客户端随 Skill 提供，使用标准库 | `judge.py` 小型真实请求，完整 typed answers |
| `TYPESAFE_API_KEY` | 由现有安全启动器或当前进程环境提供，勿放知识、工作区、Skill、profile、命令文本或日志 | 检查是否存在，不输出值；沿现有安全入口实际调用 |
| Markdown 文件夹与工作区 | 必需，任意合法可访问路径。既有知识库需实际入口；空目录可初始化 | `memory.py status` / `check` |
| 原生 Hook 能力 | 自动事件可选；没有就由 Skill 在任务内执行，见 [接入](integrations.md) | 观察真实任务的事件，不用模拟通过代替 |
| Obsidian、文件同步、Git、Skills Manager | 按使用者选择；都不是核心运行依赖。已有管理器时沿其更新/部署以保留来源记录 | 检查实际文件/宿主发现情况 |
| PowerShell | 仅使用 Windows PowerShell 启动器/现有 Codex 插件时需要；核心 Python 在 Windows/macOS/Linux 上相同 | 相应命令退出状态 |

标准 Python 缺 venv/pip 时按该系统安装对应组件，受管理设备沿组织安装方式。网络受限可在有网环境下载匹配 Python/系统架构的 PyYAML wheel 后离线安装。依赖失败先给具体缺项，已有 Markdown 仍可直接读取；未配置 Jev 不冒充语义判断成功。

## 准备运行环境

安装或升级时从正式发行页获取完整 ZIP，先检查内容和版本，再解压到临时目录。保护已有配置、私有状态和本地改动。用独立临时 profile 将 `assets/example` 绑定到 `atlas.md`，依次执行 `check`、`context Atlas`、`maintain`。验证通过后按宿主管理方式部署完整目录。安装不授权连接真实库、迁移标签或清理笔记。

下列命令用实值代入后由 AI 执行。`<...>` 只表示待发现/选择的参数，不能原样执行。

```text
<系统Python> -m venv <设备私有目录>/venv
<venvPython> -m pip install -r <skill>/requirements.txt
<venvPython> <skill>/scripts/memory.py status
```

venv Python 在 Windows 为 `venv/Scripts/python.exe`，macOS/Linux 为 `venv/bin/python`；直接用该可执行文件，不必激活 shell。状态/配置不要放可能整体同步的知识库或工作区。记录实值只进该设备 profile。

## 新库与既有库

先预览，再在已授权的搭建任务中应用：

```text
<python> <skill>/scripts/memory.py --config <私有profile.json> init --vault <知识目录> --entry <实际入口.md> --workspace <工作区> --local-state <私有状态目录> --model <实际Jev模型>
<同一命令> --apply
<python> <skill>/scripts/memory.py --config <同一profile.json> status
<python> <skill>/scripts/memory.py --config <同一profile.json> check
```

空目录仅生成首页、短 AGENTS 和本库存放约定，主题与记忆目录按实际写入才建立。既有文件夹必须指定真实入口，保留原结构，不灌入模板或示例偏好。自定义入口可以带空格和子目录；命令路径按当前 shell 正确引用。

profile 最少包含 `vault / entry / local_state`，可包含 `workspace / jev_model / memory_units_version`。默认配置定位：显式 `--config`，否则 `MEMORY_UNITS_PROFILE`，否则已有 `STARCORE_KB_PROFILE`，否则 Windows LOCALAPPDATA 或 POSIX `~/.config` 下的 `memory-units/profile.json`。已有 Codex 绑定则直接用那一份，见 [接入](integrations.md)，不再建立互相覆盖的配置。

## 验证后交付

1. 用新临时目录运行随附离线测试：`<python> -B -m unittest discover -s <skill>/tests -v`。测试不连接 API、不改真实库。
2. 用户需要并授权外部语义判断时，核对模型官方可用性，沿已授权安全入口运行 [Jev 示例](jev.md) 的真实小请求，保留实际模型/逐项状态。不要用 mock 或 `--dry-run` 宣称真实 API 可用。
3. 在使用者授权的实际库完成入口读取、一个实际标题/别名和一条自然问法检索，回到原文核对；需要保存的新知识按实际写入读回。不把测试偏好和虚构资源写进用户库。
4. 需要自动事件才接 Hook，检查宿主真正支持的配置与版本，保留既有安装。按正常审阅/信任流程观察真实事件；不伪造事件、凭据或信任摘要。宿主要求用户手动信任时，先完成可执行配置，再说明唯一剩下的操作。
5. 最后交付入口路径、实际 Python/profile、已验证能力和实际缺项。只把用户知识放知识库；环境路径是设备配置，不能变成通用规则。

安装本 Skill 只需完整目录；宿主支持的 Skill 目录或显式读取均可。复制源码、管理器部署、宿主发现与本轮实际加载分别核对。跨设备安装各自绑定，见 [同步](devices-and-sync.md)。
