# Memory Units · 记忆元

**简体中文** · [English](README.en.md) · [下载 v0.3.1](https://github.com/Terrytan0707/memory-units/releases/tag/v0.3.1)

**换一个对话，AI 还能从上次确认的地方继续。** Memory Units 把你的 Markdown 笔记变成 AI 可以按任务检索、核对和更新的长期记忆。

## 让 AI 帮你安装

把这段话复制给能操作本机文件和终端的 AI。无需手动下载或解压。

```text
请帮我安装或升级记忆元 Skill，从这里下载最新正式版
https://github.com/Terrytan0707/memory-units/releases/latest
按 SKILL.md 和 references/setup.md 找到技能目录，安装依赖，保留已有配置和本地改动。
用临时配置接入 assets/example 的 atlas.md，运行 check、context Atlas 和 maintain。
只用示例验证，不改真实笔记、不上传资料、不设定时任务。
告诉我版本、安装位置、如何启用和测试结果，再问我想接入哪个笔记目录和首页。
```

## 接着做上次的项目

假设你在做 Atlas 项目，文件夹里有一份当前说明和几版旧方案。可以这样问。

> 用 $memory-units 接着做 Atlas。告诉我最新进度、哪些东西不能改、下一步要验什么。

用仓库里的[示例笔记](skills/memory-units/assets/example/atlas.md)，AI 能从当前页找到三件事，第 3 个候选版本可测试，必须保留源图，下一步验证离线导出。归档里的 1.0 版不会默认混进来。需要回顾旧方案时再明确追溯。

## 你想做什么

| 遇到的问题 | 可以这样说 | 它会怎么做 |
| --- | --- | --- |
| 每次开新对话都要重讲项目 | “接着做 Atlas，先看限制和待办。” | 先读少量相关原文，附上文件和章节，必要时再展开。 |
| 旧方案和当前要求互相矛盾 | “按当前要求做，再查一下为什么改。” | 默认排除归档和待归资料，需要追溯时单独查旧依据。 |
| 笔记昨天改过，版本却没验证 | “哪些版本号应该重查？” | 按核验日期和复核条件列出待核项，编辑日期不会让旧事实重新生效。 |
| 每次收尾又多一份总结 | “导出已验收，更新原页，保留源图约束。” | 预览修改，检查同范围重复正文和新增流水。写前核对原文是否变化，写后读回。 |
| 库大了，检索成本变高 | “先在本地筛选，需要时再做语义排序。” | 本地先筛，启用 Jev 后可复用相同条件下已判断的候选，仅发送需要重判的部分。 |

## 让 AI 整理已有笔记

> 用 $memory-units 先检查知识库。标出可能过期的事实、重复笔记和范围不明的旧标签。先给建议，别移动文件。下次只复查变化和未解决的问题。

- **避免串用规则。** 例如 Atlas 项目的限制只在 Atlas 生效。旧 `general` 标签可按主题、项目或设备迁移，多种解释时先保留原值。
- **减少重复检查。** 首次检查后保存本机检查点。下次仍会核对文件指纹和链接，重点复查有改动、到期或上次未解决的笔记。核实来源后原位更新有效结论，保留例外。
- **可以找回旧稿。** 经你授权后，AI 可将符合条件的重复页或明确被替代的旧页逐一移入本机 `local_state/pending-delete/`，保留相对路径。仍有引用、来源未核实或文件已变化时先停下。清理前另查外部引用和正在编辑的文件。

[查看维护命令和恢复方法](skills/memory-units/references/maintenance.md)

## 需要准备什么

- 支持 Skill 或能读写文件、执行命令的 AI 助手。命令行也可独立使用。
- Python 3.11+ 和 PyYAML。可以使用已有 Markdown 文件夹，或从空文件夹开始。Obsidian、数据库和云账号都不是必需项。

## 手动安装

1. 下载上方发布页中的 `memory-units-v0.3.1.zip`。将整个 `memory-units` 文件夹解压到宿主技能目录，例如 `~/.codex/skills/memory-units`。也可复制仓库中的 [skills/memory-units](skills/memory-units)。
2. 在新对话里告诉助手笔记位置和入口。换成你的实际路径。

> 用 $memory-units 接入我的笔记目录「我的笔记」，首页是「首页.md」。先检查 Python 和依赖，预览配置，用示例验证。保留现有目录，不要向外部服务发送资料。

已有库指定真实入口。只有空目录才会创建模板。升级时保留原配置和私有状态，替换整个 Skill 目录。旧索引会在下次读取时重建。

## 一分钟本地试用

在完整仓库根目录运行，建议使用虚拟环境。第一次 `init` 预览，第二次创建隔离配置。命令只使用随附示例，不需要密钥。

```sh
python -m pip install -r skills/memory-units/requirements.txt
python skills/memory-units/scripts/memory.py --config .demo/atlas.json init --vault skills/memory-units/assets/example --entry atlas.md
python skills/memory-units/scripts/memory.py --config .demo/atlas.json init --vault skills/memory-units/assets/example --entry atlas.md --apply
python skills/memory-units/scripts/memory.py --config .demo/atlas.json context Atlas
python skills/memory-units/scripts/memory.py --config .demo/atlas.json search Atlas --include-history
python skills/memory-units/scripts/memory.py --config .demo/atlas.json maintain
```

预期结果是 `context` 只引用当前页，`search --include-history` 同时找到旧版，`maintain` 返回 `ok`。用 `check` 可另查重复 ID、Wiki 链接和章节。示例绑定仅供试用，请为自己的库单独创建配置。

## 什么时候需要核实

- **摘录有上限。** 默认最多 3 页、每页 4 条，标题和摘录共 1200 字符。涉及授权、例外或重要操作时，用 `read --section` 读原文。未标记的旧资料仍可能命中。
- **到期提示需要依据。** 在页面的 YAML 头部设置 `dynamic: true`、`verified_at` 和可选的 `review_after_days`。例如核实后 7 天需要复查，就填 `review_after_days: 7`。到期会提示核对，不会自行登录服务器或猜测最新版本。
- **你控制写入和外发。** 核心命令在本地运行。可选 Jev / TypeSafe 排序会发送任务、查询、候选路径、摘要及相关元数据。先用 `recall.py --dry-run` 检查请求，确认允许后再通过安全环境提供 `TYPESAFE_API_KEY`。不要提交密钥、笔记或私有配置。
- **按需维护。** 写入后检查受影响页面。全库检查手动运行，Hook 可选。Skill 不创建定时任务，也不自动删除笔记。

[Skill 入口](skills/memory-units/SKILL.md) · [接入](skills/memory-units/references/setup.md) · [命令](skills/memory-units/references/commands.md) · [维护](skills/memory-units/references/maintenance.md) · [Jev](skills/memory-units/references/jev.md) · [Hook](skills/memory-units/references/integrations.md) · [同步](skills/memory-units/references/devices-and-sync.md)

## 离线测试

```sh
python -B -m unittest discover -s skills/memory-units/tests -v
python -B -m unittest discover -s tests -v
```

## 许可

[MIT](LICENSE)。`jev_client.py` 改编自 Alex Volkov 的 Jevify，保留[原作者许可](skills/memory-units/LICENSE-JEVIFY.txt)。
