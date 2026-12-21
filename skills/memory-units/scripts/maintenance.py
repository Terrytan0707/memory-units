"""On-demand maintenance. Markdown is authoritative; all state stays local."""
from datetime import date
from pathlib import Path
import hashlib
import json
import os
import re
import stat
import uuid
from urllib.parse import unquote

import memory as core
from unit_policy import body_key, cold_reason, review_reason

MEMORY = {'memory', '记忆元'}
ROUTES = {'navigation', '导航', '主题入口', '项目索引'}
REPLACED = {'superseded', '已替代'}
PROTECTED = {'original', '原件', '原始资料', '备份', 'backup', 'backups', 'rollback',
             '回退', '回滚', 'source', 'sources', 'templates', '模板', '附件', 'assets'}


def digest(value):
    return core.fingerprint(json.dumps(value, ensure_ascii=False, sort_keys=True))


def regular(profile, name):
    """Reject link traversal even if both ends resolve inside the vault."""
    root = Path(profile['vault']).resolve()
    expected = core.target(profile, name)
    path = root
    for part in Path(name).parts:
        path /= part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Linked path: ' + name)
    if path != expected or not path.is_file() or info.st_nlink != 1:
        raise ValueError('Require a regular, unlinked note: ' + name)
    return path


def protected(profile, page):
    name, meta = page['path'], page['meta']
    folders = {re.sub(r'^\d+[\s_.-]+', '', p.casefold()) for p in Path(name).parts[:-1]}
    return (cold_reason(profile, name, meta) or folders & PROTECTED or
            any(meta.get(key) for key in ('protected', 'original', 'backup', 'pinned', 'locked')))


def suggest(meta):
    """Only explicit fields suggest scope. Never infer a global preference."""
    choices = []
    for key in ('device', 'project', 'object'):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            choices.append(key + ':' + value.strip())
    if choices:
        return choices[0] if len(choices) == 1 else None
    topics = meta.get('topics', [])
    if len(topics) == 1 and topics[0].strip() and meta.get('type') not in ('project', '项目入口'):
        return 'object:' + topics[0].strip()
    return None


def scopes(profile, decisions=None):
    index, info = core.refresh(profile)
    pages, candidates = {}, {}
    for p in index['pages']:
        meta, name = p['meta'], p['path']
        if (meta.get('scope') != 'general' or protected(profile, p) or
                meta.get('type') not in MEMORY | ROUTES | {'项目入口', 'project'}):
            continue
        pages[name] = p
        candidates[name] = {'sha256': p['sha256'], 'scope': suggest(meta)}
    if decisions is None:
        return {'status': 'needs-review' if info['errors'] else 'preview',
                'decisions': candidates, 'errors': info['errors']}
    if info['errors'] or not isinstance(decisions, dict) or not decisions:
        raise ValueError('Resolve indexing errors and supply reviewed decisions')
    ops = []
    for name, choice in sorted(decisions.items()):
        if name not in pages or not isinstance(choice, dict) or choice.get('sha256') != pages[name]['sha256']:
            raise ValueError('Unknown, changed or protected note: ' + name)
        scope = choice.get('scope')
        if not isinstance(scope, str) or not re.fullmatch(r'(object|project|device):[^\r\n]+', scope) or not scope.split(':', 1)[1].strip():
            raise ValueError('Confirm an object, project or device for ' + name)
        scope = scope.split(':', 1)[0] + ':' + scope.split(':', 1)[1].strip()
        p = pages[name]
        original = regular(profile, name).read_text(encoding='utf-8-sig')
        if core.fingerprint(original) != p['sha256']:
            raise ValueError('Changed note: ' + name)
        meta, body = core.parse_page(original)
        front = original[:len(original) - len(body)]
        line = 'scope: ' + json.dumps(scope, ensure_ascii=False)
        front, count = re.subn(r'''(?m)^scope:[ \t]*(?:general|"general"|'general')([ \t]*(?:#.*)?)$''',
                               lambda m: line + m[1], front)
        after = front + body
        if count != 1 or core.parse_page(after) != ({**meta, 'scope': scope}, body):
            raise ValueError('Review nonstandard YAML manually: ' + name)
        ops.append({'path': name, 'id': p['id'], 'before_sha256': p['sha256'],
                    'after': after, 'evidence': [line], 'scope_only': True})
    return {'operation_id': 'scope-' + digest(ops)[:24],
            'reason': 'Migrate reviewed legacy scopes only', 'operations': ops}


def maintain(profile, full=False, accept=None):
    """Independent checkpoint: ordinary search/refresh must not consume changes."""
    core.validate_profile(profile)
    state = Path(profile['local_state'])
    checkpoint = state / 'maintenance.json'
    with core.local_lock(state / 'memory.lock'):
        index, info = core.refresh(profile)
        today = date.today().isoformat()
        binding = [index['vault'], profile.get('exclude_dirs', []), core.VERSION]
        old = core.load_json(checkpoint) if checkpoint.exists() else {}
        if old.get('binding') != binding:
            old = {}
        before = old.get('files', {})
        files = {p['path']: p['sha256'] for p in index['pages']}
        changed = {n for n in files if files[n] != before.get(n)}
        due = {p['path'] for p in index['pages']
               if core.temporal(p['meta'], today) == 'valid_until' or review_reason(p['meta'], today)}
        selected = set(files) if full else changed | due | (set(old.get('pending', [])) & files.keys())
        findings = core.review_pages(profile, index['pages'], today, selected)
        checks = core.check_index(index, info)
        findings.extend(checks['warnings'])
        pending = sorted({n for f in findings for n in f.get('paths', [f.get('path')]) if n})
        snapshot = {'binding': binding, 'files': files, 'pending': pending}
        token = digest([snapshot, today, checks['errors']])
        if accept is not None:
            if token != accept or checks['errors']:
                raise ValueError('Stale checkpoint or index/link errors; review again')
            core.save_json(checkpoint, snapshot)
        return {'status': 'needs-review' if findings or checks['errors'] else 'ok',
                'changed': sorted(changed), 'removed': sorted(set(before) - set(files)),
                'reviewed': len(selected), 'findings': findings, 'errors': checks['errors'],
                'token': token, 'accepted': accept is not None}


def ensure_unreferenced(index, page):
    """Conservative for Markdown links and metadata; external consumers need human review."""
    keys = [Path(page['path']).stem, page['id'], page['title'], *page['meta'].get('aliases', [])]
    for other in index['pages']:
        if other is page:
            continue
        for link in other['links']:
            if page in core.resolve(index, link['target']):
                raise ValueError('Inbound Wiki link: ' + other['path'])
        text = unquote(other['body']).casefold().replace('\\', '/')
        fields = json.dumps(other['meta'], ensure_ascii=False).casefold()
        for key in filter(None, keys):
            label = key.casefold()
            if (label + '.md' in text or json.dumps(label, ensure_ascii=False) in fields or
                    re.search(r'(?:\]\(|\]:\s*|<|\[\[)(?:[^)\]\n]*/)?' + re.escape(label) + r'(?=[#?)>\]|])', text)):
                raise ValueError('Possible reference: ' + other['path'])


def quarantine(profile, name, keep, confirm=None):
    """Preview one move. A fresh token binds both notes, all dependencies and destination."""
    core.validate_profile(profile)
    state = Path(profile['local_state']).resolve()
    with core.local_lock(state / 'memory.lock'):
        index, info = core.refresh(profile)
        if core.check_index(index, info)['errors']:
            raise ValueError('Resolve link and index errors before moving notes')
        pages = {p['path']: p for p in index['pages']}
        if name == keep or name not in pages or keep not in pages:
            raise ValueError('Choose two distinct, exact indexed paths')
        old, new = pages[name], pages[keep]
        a, b = old['meta'], new['meta']
        today = date.today().isoformat()
        for p in (old, new):
            if (not p['id'] or protected(profile, p) or p['meta'].get('type') not in MEMORY or
                    p['meta'].get('kind') in ROUTES):
                raise ValueError('Only ordinary memory notes can be moved or kept')
        src, keeper = regular(profile, name), regular(profile, keep)
        if (src == core.target(profile, profile.get('entry', '00_知识首页.md')) or
                src.name.casefold() in {'agents.md', 'readme.md', 'index.md', 'skill.md'} or
                a.get('scope') != b.get('scope') or not str(a.get('scope')).startswith(('object:', 'device:', 'project:'))):
            raise ValueError('Protected entry or incompatible scope')
        if (b.get('status') not in ('current', 'active', '现行') or not body_key(new) or
                core.temporal(b, today) or review_reason(b, today)):
            raise ValueError('Keeper must be current and verified when required')
        identical = (old['body'].strip() == new['body'].strip() and
                     {k: v for k, v in a.items() if k not in ('id', 'updated', 'created')} ==
                     {k: v for k, v in b.items() if k not in ('id', 'updated', 'created')})
        superseded = (a.get('status') in REPLACED and a.get('superseded_by') == new['id'])
        if not (identical or superseded):
            raise ValueError('Require an exact duplicate or explicit superseded_by ID')
        ensure_unreferenced(index, old)
        folder = state / 'pending-delete'
        if folder.resolve() != folder or (folder.exists() and not folder.is_dir()):
            raise ValueError('Unsafe pending folder')
        if folder.is_symlink():
            raise ValueError('Linked pending folder')
        raw = {p['path']: hashlib.sha256(f.read_bytes()).hexdigest()
               for p, f in ((old, src), (new, keeper))}
        token = digest([str(folder), index['vault'], today, name, keep, raw,
                        [(p['path'], p['sha256']) for p in index['pages']]])
        result = {'status': 'preview', 'path': name, 'keep': keep, 'token': token,
                  'reason': 'duplicate' if identical else 'superseded', 'pending': str(folder)}
        if confirm is None:
            return result
        if confirm != token:
            raise ValueError('Changed preview; inspect again')
        batch = folder / uuid.uuid4().hex
        batch.mkdir(parents=True, exist_ok=False)
        dest = batch / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.resolve() != dest or dest.exists() or dest.is_symlink() or not dest.is_relative_to(batch):
            raise ValueError('Unsafe destination')
        latest, latest_info = core.refresh(profile)
        if latest_info['errors'] or latest['pages'] != index['pages']:
            raise ValueError('The vault changed during confirmation')
        for p in (new, old):
            path = regular(profile, p['path'])
            data = path.read_bytes()
            text = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
            if core.fingerprint(text) != p['sha256'] or hashlib.sha256(data).hexdigest() != raw[p['path']]:
                raise ValueError('Changed note: ' + p['path'])
        src.rename(dest)  # Same filesystem only. No copy-and-delete fallback.
        if hashlib.sha256(dest.read_bytes()).hexdigest() != raw[name]:
            raise ValueError('Check moved file at ' + str(dest))
        return {**result, 'status': 'moved', 'destination': str(dest)}
