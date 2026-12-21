# Memory Units · 记忆元

**简体中文** · [English](README.en.md)

让 AI 从 Markdown 笔记里找到当前任务需要的知识，事实变化时直接更新原文。核心工具在本地运行，只需 Python 3.11+ 和 PyYAML。

## 它能做什么

- **按需读取**。用标题、别名和项目范围检索，按小节读取。默认跳过已标为历史、候选、待核或不在有效期内的页面。未标记的旧资料仍可能命中。
- **原位更新**。用稳定 ID 定位页面，预览修改，写入前检查原文是否变化，写后读回。重复提交同一操作不会重放旧正文。
- **检查知识库**。发现重复 ID、断链、歧义和缺失的章节。事实是否仍有效，需要对照实际来源确认。

## 安装 Skill

[下载最新版本](https://github.com/Terrytan0707/memory-units/releases/latest)中的 `memory-units-v*.zip`，解压后将整个 `memory-units` 文件夹放入宿主的技能目录，例如 `~/.codex/skills/memory-units`。也可以直接复制仓库的 [skills/memory-units](skills/memory-units) 文件夹。

安装后可以这样让 AI 接入知识库。

> 使用 $memory-units 接入我的 Markdown 知识库。先确认已有入口，预览配置，用隔离样例验证检索和写回。未经允许不要把内容发给外部服务。

## 本地试用

在完整仓库根目录运行，建议先启用虚拟环境。第一条 `init` 只预览，加上 `--apply` 才会在 `.demo` 中创建示例库。

```sh
python -m pip install -r skills/memory-units/requirements.txt
python skills/memory-units/scripts/memory.py --config .demo/profile.json init --vault .demo/notes --workspace .demo/work
python skills/memory-units/scripts/memory.py --config .demo/profile.json init --vault .demo/notes --workspace .demo/work --apply
python skills/memory-units/scripts/memory.py --config .demo/profile.json check
python skills/memory-units/scripts/memory.py --config .demo/profile.json search "知识首页"
python skills/memory-units/scripts/memory.py --config .demo/profile.json read "00_知识首页.md"
```

首次运行应看到 3 个页面、0 个错误，最后一条命令会读出知识首页。接入已有知识库时，请使用独立的配置文件并通过 `--entry` 指定实际首页的相对路径。

## 隐私与运行方式

`memory.py` 在本地检索、检查和写入，无需账号。启用 Jev / TypeSafe 语义排序后，外部服务会收到任务、查询和候选资料的路径、摘要及关联。先确认这些信息可以外发，再配置 `TYPESAFE_API_KEY`。请勿提交密钥、个人配置、知识库或运行状态。

宿主 Hook 按需启用。Skill 不自行创建定时任务。

[Skill 入口](skills/memory-units/SKILL.md) · [接入步骤](skills/memory-units/references/setup.md) · [读写命令](skills/memory-units/references/commands.md) · [Jev](skills/memory-units/references/jev.md) · [Hook](skills/memory-units/references/integrations.md) · [同步与冲突](skills/memory-units/references/devices-and-sync.md)

## 离线测试

```sh
python -B -m unittest discover -s skills/memory-units/tests -v
python -B -m unittest discover -s tests -v
```

## 许可

[MIT](LICENSE)。`skills/memory-units/scripts/jev_client.py` 改编自 Alex Volkov 的 Jevify，保留[原作者许可](skills/memory-units/LICENSE-JEVIFY.txt)。
