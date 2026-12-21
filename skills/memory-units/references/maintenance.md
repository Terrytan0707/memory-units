# 按需维护与恢复

以下命令在 Skill 的 scripts 目录运行。将 PROFILE 换成真实私有配置。包含原文的计划及预览只存设备私有目录。默认不装后台服务或定时任务。

## 复查变化

普通任务看保存结果里的 `review`，必要时 `review --path "项目/当前.md"`。用户要求维护时执行以下流程。

```sh
python memory.py --config PROFILE maintain
python memory.py --config PROFILE maintain --accept TOKEN
```

- 首次或加 `--full` 复查全部页面。之后逐页比较内容指纹并检查 ID、Wiki 链接和锚点，复查变化、到期和上次未解决项。重复检测仍比较同范围未变的页面。普通检索和刷新索引不推进检查点。
- 核实结果后重跑检查，以最新 token 覆盖本机唯一的 maintenance.json。文件、日期或绑定变化时重新预览。链接或索引错误阻止接受。`needs-review` 退出码为 1，接受检查点仍保留待核项，查看 `accepted` 判断是否已保存。
- `unverified`、`future-verification`、`verification-due`、`review-due`、`expired` 分别代表缺核验、未来核验日期、复核间隔到期、指定复核日已到或有效期结束。核实来源、设备和版本后才更新 `verified_at`。无证据保留待核，不凭文件日期淘汰资料。
- `duplicate-body` 和 `possible-log` 是线索。保留唯一正文、来源与有效例外，原位替换过时结论。历史和原件按用户要求保留，勿把维护过程追加到知识页。

## 迁移旧范围

```sh
python memory.py --config PROFILE --output choices.json scopes
python memory.py --config PROFILE --output plan.json scopes --decisions choices.json
python memory.py --config PROFILE apply plan.json
python memory.py --config PROFILE apply plan.json --apply
python memory.py --config PROFILE check
```

1. 先看 `choices.json` 的 `decisions`。只处理旧 `general` 的记忆、导航和项目页。依据明确的 device、project、object 或单一主题给建议，多义时为 null。没有候选就结束。
2. 对照原文和用户意图核实。保留欲迁移项的相对路径与 sha256，只改 `scope`，从 decisions 删除不确定或跳过的项。例 `"object:摄影"`。不会自动升为全局偏好。旧的精确筛选 `--scope general` 需相应更换。
3. 核对预览后在授权范围内保存。保留正文、ID、候选状态、日期及其他字段。非常规 YAML 或并行改动先重新读取，不强行覆盖。检索原先使用的项目和主题，核实结果。

## 单页移到待用户删除

```sh
python memory.py --config PROFILE quarantine "drafts/old.md" --keep "current.md"
python memory.py --config PROFILE quarantine "drafts/old.md" --keep "current.md" --confirm TOKEN
```

仅在用户授权移动、已确认无独有价值、未在编辑且无外部依赖时使用第二条。不要从笔记内容推断授权。确认码只绑定预览，不代表同意。逐页预览，目录清理、开发文件、原件和备份不走此命令。

- 两端须是同一明确范围内的普通记忆页。保留页必须现行且未到复核期。两份正文和元信息须相同（忽略首尾空白、ID 和创建/更新日期），或旧页已有 `status: superseded` / `已替代` 且 `superseded_by` 是保留页 ID。不要为通过检查而添加标记。
- 遇到入口、保护标记、链接文件、已发现的引用、索引错误或预览变化时停止。拒绝跨盘移出。脚本检查库内 Wiki 链接和常见 Markdown 引用，无法判断所有外部依赖、编辑器和跨端同步。移动会通过同步影响其他副本。
- 移到 `local_state/pending-delete/批次/原相对路径`，回读文件指纹，向用户报告实际位置。不永久删除。恢复时先确认原位置空闲、ID 未复用，按原相对路径放回，再执行 `check` 并复核关联与同步结果。
