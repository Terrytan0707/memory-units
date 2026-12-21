# Memory Units

[简体中文](README.md) · **English** · [Download v0.3.0](https://github.com/Terrytan0707/memory-units/releases/tag/v0.3.0)

**Start a new chat without explaining the project all over again.** Memory Units lets an AI agent find, check, and update the Markdown notes you keep between sessions.

Suppose your Atlas folder contains the current plan and several older proposals. Try asking your agent this question.

> Use $memory-units to pick up Atlas. What is ready, what must stay untouched, and what should I test next?

With the [sample note](skills/memory-units/assets/example/atlas.md), the agent can tell you that release candidate 3 is ready, all source images must be kept, and offline export still needs testing. The archived 1.0 note stays out of the default context. You can still look it up when you need the history.

## What can I ask it to do?

| Problem | Try asking | What happens |
| --- | --- | --- |
| Each new chat starts from scratch | “Resume Atlas. Start with constraints and open tasks.” | The agent gets short excerpts with file and section references. It can open the full note when needed. |
| Old plans conflict with current decisions | “Use the current requirements, then check why they changed.” | Archived material and unsorted notes stay out of routine search. The agent can look up earlier evidence separately. |
| Yesterday’s edit made an old version number look current | “Which versions should I verify?” | Review uses verification dates and due dates. Editing a note alone cannot renew a fact. |
| Each session adds another summary | “Export passed. Update the original note and keep the source-image rule.” | Preview changes, catch repeated bodies within a scope and common log entries, check for intervening edits, then read back the saved file. |
| Ranking a large collection gets expensive | “Narrow the results locally before semantic ranking.” | Optional Jev ranking can reuse prior judgments under matching conditions and send only candidates that need evaluation. |

## What you need

- An agent that supports skills or can work with files and run commands. You can also use the CLI directly.
- Python 3.11+ and PyYAML. Use an existing Markdown folder or start with an empty one. The core runs without Obsidian, a database, or a cloud account.

## Install and connect

### Ask an AI agent to install it

Paste this into an assistant with local file and terminal access. It will test the installation on sample notes first.

```text
Please install Memory Units. Identify this assistant's skills directory and download the
stable memory-units-v*.zip from https://github.com/Terrytan0707/memory-units/releases/latest.
Inspect the archive, SKILL.md and references/setup.md. Preserve existing settings and local
edits. Use Python 3.11+ and a dedicated virtual environment to install the dependencies in
requirements.txt. Place the entire memory-units folder in the skills directory.
Use a temporary profile for assets/example with atlas.md as the entry. Run check and
context Atlas. Report the version, install path, how to load the skill and the test results.
Then ask for my notes folder and entry page. Leave real notes untouched, keep data local
and do not schedule background tasks.
```

### Install manually

1. Download `memory-units-v0.3.0.zip` from the release above. Extract the entire `memory-units` folder into your agent’s skills directory, such as `~/.codex/skills/memory-units`. You can also copy [skills/memory-units](skills/memory-units) from the repository.
2. In a new chat, give the agent the path to your notes and the entry page. Replace the example names with yours.

> Use $memory-units to connect my “Notes” folder with “Home.md” as the entry page. Check Python and dependencies, preview the configuration, and test the sample. Preserve my layout and keep all data local.

For an existing collection, specify the actual entry page. The tool installs starter notes only in empty folders. To upgrade, replace the skill folder and keep your profile and private state. The next read rebuilds the old index.

## Try it locally in a minute

Use a virtual environment in the root of a full repository checkout. The first `init` previews the setup. The second creates an isolated profile. These commands use only the bundled sample and require no API key.

```sh
python -m pip install -r skills/memory-units/requirements.txt
python skills/memory-units/scripts/memory.py --config .demo/atlas.json init --vault skills/memory-units/assets/example --entry atlas.md
python skills/memory-units/scripts/memory.py --config .demo/atlas.json init --vault skills/memory-units/assets/example --entry atlas.md --apply
python skills/memory-units/scripts/memory.py --config .demo/atlas.json context Atlas
python skills/memory-units/scripts/memory.py --config .demo/atlas.json search Atlas --include-history
python skills/memory-units/scripts/memory.py --config .demo/atlas.json review
```

Expect `context` to cite only the current page, `search --include-history` to find both versions, and `review` to return `ok`. Run `check` separately for duplicate IDs, Wiki links, and headings. Create a separate profile for your own notes.

## Limits and privacy

- **Excerpts are selective.** Defaults are three pages, four excerpts per page, and 1,200 characters across headings and excerpts. Use `read --section` to check permissions, exceptions, and consequential decisions. Unmarked older notes can still appear.
- **Verification needs evidence.** Set `dynamic: true`, `verified_at`, and optionally `review_after_days` in YAML front matter. Use `review_after_days: 7` for a one-week interval. A due date prompts a check. The skill cannot log into your systems and infer the latest version on its own.
- **You control what leaves the device.** Core commands run locally. Optional Jev / TypeSafe ranking sends the task, query, candidate paths, summaries, and related metadata. Inspect the request with `recall.py --dry-run` before supplying `TYPESAFE_API_KEY` through a secure environment. Keep keys, notes, and private profiles out of Git.
- **Maintenance runs on demand.** Writes review affected pages. Full reviews are manual and host hooks are optional. The skill never schedules background jobs or deletes notes automatically.

Detailed guides are in Chinese.

[Skill instructions](skills/memory-units/SKILL.md) · [Setup](skills/memory-units/references/setup.md) · [CLI](skills/memory-units/references/commands.md) · [Maintenance](skills/memory-units/references/maintenance.md) · [Jev](skills/memory-units/references/jev.md) · [Hooks](skills/memory-units/references/integrations.md) · [Sync](skills/memory-units/references/devices-and-sync.md)

## Offline tests

```sh
python -B -m unittest discover -s skills/memory-units/tests -v
python -B -m unittest discover -s tests -v
```

## License

[MIT](LICENSE). `jev_client.py` is adapted from Alex Volkov’s Jevify and retains its [original license](skills/memory-units/LICENSE-JEVIFY.txt).
