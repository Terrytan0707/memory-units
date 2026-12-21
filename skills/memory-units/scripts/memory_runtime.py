"""Optional Codex binding. The portable memory engine does not require Codex."""
from __future__ import annotations
import argparse
import ast
import json
import os
from pathlib import Path
import socket
import sys
import tomllib
from memory import VERSION, atomic_text, local_lock, target, validate_profile


def home():
    return Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex'))).resolve()


def default_profile():
    return Path(os.environ.get('STARCORE_KB_PROFILE', str(home() / 'obsidian-memory/starcore-profile.json')))


def installed_adapter(plugin_root=None):
    config_path = home() / 'config.toml'
    config = tomllib.loads(config_path.read_text(encoding='utf-8-sig')) if config_path.is_file() else {}
    enabled = config.get('plugins', {}).get('codex-obsidian-memory@codex-obsidian-memory', {}).get('enabled') is True
    if not enabled:
        return {'status': 'not-enabled', 'reason': 'The Codex plugin is not enabled in this user configuration'}
    if plugin_root:
        candidates = [Path(plugin_root).resolve()]
    else:
        base = home() / 'plugins/cache/codex-obsidian-memory/codex-obsidian-memory'
        candidates = [p for p in base.glob('*') if (p / 'scripts/starcore_adapter.py').is_file()]
    # A cache containing several versions is ambiguous; never guess by lexicographic maximum.
    if len(candidates) != 1:
        return {'status': 'ambiguous' if candidates else 'missing', 'reason': 'Resolve the enabled installed plugin path from the host and provide --plugin-root', 'candidates': [str(p) for p in candidates]}
    root = candidates[0]
    if not (root / 'scripts/starcore_adapter.py').is_file() or not (root / 'hooks/hooks.json').is_file():
        return {'status': 'missing', 'reason': 'Selected path lacks the required adapter and Hook definition'}
    tree = ast.parse((root / 'scripts/starcore_adapter.py').read_text(encoding='utf-8-sig'))
    protocols = [n.value.value for n in tree.body if isinstance(n, ast.Assign) and
                 any(isinstance(t, ast.Name) and t.id == 'MEMORY_UNITS_ADAPTER_PROTOCOL' for t in n.targets) and
                 isinstance(n.value, ast.Constant)]
    if protocols != [2]:
        return {'status': 'needs-update', 'plugin_root': str(root), 'reason': 'The enabled adapter does not implement the shared memory-units core protocol; use base mode or upgrade this adapter first'}
    return {'status': 'configured', 'plugin_root': str(root), 'loaded': 'requires-observed-host-event'}


def prepare(profile_path, vault=None, entry=None, local_state=None, workspace=None, memory_python=None):
    profile_path = Path(profile_path).resolve()
    before = profile_path.read_bytes() if profile_path.is_file() else None
    previous = json.loads(before.decode('utf-8-sig')) if before is not None else {}
    if not isinstance(previous, dict):
        raise ValueError('Existing profile is not a JSON object')
    selected = vault or previous.get('vault')
    if not selected:
        raise ValueError('Provide the chosen knowledge folder with --vault')
    selected = Path(selected).expanduser().resolve()
    if previous.get('vault') and Path(previous['vault']).resolve() != selected:
        raise ValueError('Existing profile selects another folder; explicitly plan migration')
    actual_entry = entry or previous.get('entry') or '00_知识首页.md'
    state = Path(local_state or previous.get('local_state') or home() / 'obsidian-memory/starcore-local').expanduser().resolve()
    if previous.get('local_state') and state != Path(previous['local_state']).resolve():
        raise ValueError('Private state migration is a separate operation: finish active work and preserve old sessions first')
    desired = {**previous, 'enabled': previous.get('enabled', True), 'vault': str(selected), 'entry': actual_entry,
               'local_state': str(state), 'queue': str(state / 'writeback'),
               'writer': os.environ.get('COMPUTERNAME', socket.gethostname()).upper(),
               'memory_mode': 'device-local', 'memory_units_version': VERSION,
               'memory_units_skill': str(Path(__file__).resolve().parent.parent),
               'memory_python': str(Path(memory_python or previous.get('memory_python') or sys.executable).resolve()),
               'stage': 'Device-local save/readback; reuse the user-selected file synchronization.'}
    if workspace or previous.get('workspace'):
        desired['workspace'] = str(Path(workspace or previous['workspace']).expanduser().resolve())
    validate_profile(desired)
    if not target(desired, actual_entry).is_file():
        raise ValueError('The selected Markdown entry must exist inside the knowledge folder')
    changes = {key: {'before': previous.get(key), 'after': desired[key]} for key in desired if previous.get(key) != desired[key]}
    return before, desired, changes


def bind(profile_path, vault=None, entry=None, local_state=None, apply=False, workspace=None, memory_python=None):
    path = Path(profile_path).resolve()
    with local_lock(path.with_suffix('.lock')):
        before, desired, changes = prepare(path, vault, entry, local_state, workspace, memory_python)
        if apply and changes:
            if (path.read_bytes() if path.is_file() else None) != before:
                raise ValueError('Profile changed; re-read before applying')
            atomic_text(path, json.dumps(desired, ensure_ascii=False, indent=2) + '\n')
            if json.loads(path.read_text(encoding='utf-8')) != desired:
                raise ValueError('Profile readback mismatch')
    # Only expose fields this tool owns, never arbitrary preexisting private fields.
    public = ('enabled', 'vault', 'entry', 'local_state', 'queue', 'writer', 'memory_mode', 'memory_units_version', 'memory_units_skill', 'memory_python', 'workspace')
    return {'status': 'applied' if apply else 'preview', 'profile': str(path),
            'changes': {k: v for k, v in changes.items() if k in public},
            'bindings': {key: desired.get(key) for key in public}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('status', 'bind-codex'))
    parser.add_argument('--profile', type=Path, default=default_profile())
    parser.add_argument('--vault', type=Path)
    parser.add_argument('--entry')
    parser.add_argument('--local-state', type=Path)
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--memory-python', type=Path)
    parser.add_argument('--plugin-root', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        integration = installed_adapter(args.plugin_root)
        if args.command == 'status':
            profile = json.loads(args.profile.read_text(encoding='utf-8-sig')) if args.profile.is_file() else {}
            result = {'profile': str(args.profile), 'integration': integration,
                      **{key: profile.get(key) for key in ('enabled', 'vault', 'entry', 'writer', 'local_state', 'memory_mode', 'memory_units_version')}}
        else:
            if args.apply and integration['status'] != 'configured':
                raise ValueError(integration['reason'] + '; the base Skill runs without this adapter')
            result = bind(args.profile, args.vault, args.entry, args.local_state, args.apply, args.workspace, args.memory_python)
            result['integration'] = integration
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'error', 'reason': str(exc)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
