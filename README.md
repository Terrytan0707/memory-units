# Memory Units · 记忆元

让 AI 从 Markdown 笔记里找到当前任务需要的知识，并在事实改变时更新原文。

A portable agent skill for local Markdown memory. Search by scope, follow links, and preview edits before writing. The core runs offline with Python 3.11+ and PyYAML.

## 适合做什么

- **按需读取**。通过标题、别名、项目范围和小节定位内容。已标记为历史、候选、待核或超出有效期的页面默认退出常规检索。
- **原位更新**。用稳定 ID 定位原文，写入前检查内容是否已变化，写入后读回。可重复执行同一操作而不重放旧正文。
- **检查知识库**。识别重复 ID、失效链接、歧义和元信息错误。事实是否仍然有效，需要对照实际来源确认。

## 安装 Skill

[下载最新 Skill 安装包](https://github.com/Terrytan0707/memory-units/releases/latest)，解压后将 `memory-units` 文件夹放入技能目录。也可以从仓库中复制整个 [skills/memory-units](skills/memory-units) 到宿主的技能目录，例如 `~/.codex/skills/memory-units`。也可以直接让有文件工具的 AI 读取 [SKILL.md](skills/memory-units/SKILL.md)。

> 使用 $memory-units 接入我的 Markdown 知识库。先确认已有入口，预览配置，用隔离样例验证检索和写回。未经允许不要把内容发给外部服务。

## 本地试用

在仓库根目录使用 Python 3.11 或更高版本，建议先启用虚拟环境。以下命令在独立的 `.demo` 目录创建示例库。第一条 `init` 只预览。

```sh
python -m pip install -r skills/memory-units/requirements.txt
python skills/memory-units/scripts/memory.py --config .demo/profile.json init --vault .demo/notes --workspace .demo/work
python skills/memory-units/scripts/memory.py --config .demo/profile.json init --vault .demo/notes --workspace .demo/work --apply
python skills/memory-units/scripts/memory.py --config .demo/profile.json check
python skills/memory-units/scripts/memory.py --config .demo/profile.json search "知识首页"
```

已有知识库请使用独立配置，并通过 `--entry` 指定真实首页。先阅读[接入步骤](skills/memory-units/references/setup.md)和[读写命令](skills/memory-units/references/commands.md)。

## 数据边界

`memory.py` 使用本地文件，无需账号。可选的语义排序和判断经 Jev / TypeSafe 发送任务、查询和候选资料，如路径、摘要和关联。启用前确认资料可外发，按[模型接入](skills/memory-units/references/jev.md)配置。不要提交 API 密钥、知识库、运行状态或个人配置。

[宿主 Hook](skills/memory-units/references/integrations.md)按需启用。Skill 不自行创建定时任务。多设备编辑请先看[同步与冲突](skills/memory-units/references/devices-and-sync.md)。

## 离线测试

```sh
python -B -m unittest discover -s skills/memory-units/tests -v
python -B -m unittest discover -s tests -v
```

## 许可

[MIT](LICENSE)。`skills/memory-units/scripts/jev_client.py` 改编自 Alex Volkov 的 Jevify，保留[原作者许可](skills/memory-units/LICENSE-JEVIFY.txt)。
