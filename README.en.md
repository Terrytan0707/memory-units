# Memory Units

[简体中文](README.md) · **English**

Give an AI agent a searchable collection of Markdown notes. It can read the sections a task needs and update the original notes when facts change. The core runs locally with Python 3.11+ and PyYAML.

## What it does

- **Find relevant notes.** Search by title, alias, or project scope and read individual sections. By default, search skips pages marked as historical, provisional, pending review, or outside their validity period. Unmarked older notes can still appear.
- **Update notes in place.** Identify a page by its stable ID, preview edits, check for intervening changes, and read back the saved text. Retrying the same operation does not replay an earlier edit.
- **Check the collection.** Find duplicate IDs, broken or ambiguous links, and missing headings. Confirm time-sensitive facts against their original sources.

## Install the skill

Download `memory-units-v*.zip` from the [latest release](https://github.com/Terrytan0707/memory-units/releases/latest). Extract the entire `memory-units` folder into your agent’s skills directory, such as `~/.codex/skills/memory-units`. You can also copy [skills/memory-units](skills/memory-units) from this repository.

Try this prompt in your agent.

> Use $memory-units to connect my Markdown notes. Identify the existing entry page, preview the configuration, and test retrieval and updates on isolated examples. Ask before sending any content to an external service.

## Try it locally

Run these commands from the root of a full repository checkout, preferably in a virtual environment. The first `init` previews the setup. Adding `--apply` creates a sample collection under `.demo`.

```sh
python -m pip install -r skills/memory-units/requirements.txt
python skills/memory-units/scripts/memory.py --config .demo/profile.json init --vault .demo/notes --workspace .demo/work
python skills/memory-units/scripts/memory.py --config .demo/profile.json init --vault .demo/notes --workspace .demo/work --apply
python skills/memory-units/scripts/memory.py --config .demo/profile.json check
python skills/memory-units/scripts/memory.py --config .demo/profile.json search "知识首页"
python skills/memory-units/scripts/memory.py --config .demo/profile.json read "00_知识首页.md"
```

A fresh collection should pass the check with three pages and zero errors. The last command reads the sample home page. The bundled starter notes use Chinese filenames, so keep the filenames in the example as written. For existing notes, use a separate profile and pass the relative path to your own home page with `--entry`.

## Privacy and runtime

`memory.py` searches, checks, and updates local files without an account. Optional semantic ranking via Jev / TypeSafe sends your task, query, and candidate metadata such as paths, summaries, and relationships to an external service. Confirm that you may share this data before configuring `TYPESAFE_API_KEY`. Keep keys, personal profiles, notes, and runtime state out of Git.

Host hooks are optional. The skill does not schedule background jobs.

The detailed guides are in Chinese.

[Skill instructions](skills/memory-units/SKILL.md) · [Setup](skills/memory-units/references/setup.md) · [CLI commands](skills/memory-units/references/commands.md) · [Jev](skills/memory-units/references/jev.md) · [Hooks](skills/memory-units/references/integrations.md) · [Sync and conflicts](skills/memory-units/references/devices-and-sync.md)

## Offline tests

```sh
python -B -m unittest discover -s skills/memory-units/tests -v
python -B -m unittest discover -s tests -v
```

## License

[MIT](LICENSE). `skills/memory-units/scripts/jev_client.py` is adapted from Alex Volkov’s Jevify and retains its [original license](skills/memory-units/LICENSE-JEVIFY.txt).
