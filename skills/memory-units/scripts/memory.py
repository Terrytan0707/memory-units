"""Portable Markdown memory operations. Python 3.11+; PyYAML 6 for safe YAML.

Markdown is authoritative. This process runs on demand, never as a daemon.
"""
from __future__ import annotations
import argparse
import contextlib
from datetime import date, datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sys
import uuid

from collections import Counter
from unit_policy import (HISTORY, LOG, body_key, cold_reason, content_lines, day,
                         excerpts, guard_update, live, review_reason)

VERSION = '0.3.1'
INDEX_VERSION = 3
HISTORICAL = {'历史', '失效', '已替代', 'retired', 'superseded', 'historical'}
NOT_CURRENT = HISTORICAL | {'候选', '待核', 'candidate', 'pending-review', 'archived', 'archive', '归档', '已归档', '待归', '停用', '已停用'}


def fingerprint(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('w', encoding='utf-8', newline='') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_json(path, data):
    atomic_text(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


@contextlib.contextmanager
def local_lock(path):
    """Only coordinates processes sharing THIS private state, not sync mirrors."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as stream:
        if stream.tell() == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def default_config():
    explicit = os.environ.get('MEMORY_UNITS_PROFILE') or os.environ.get('STARCORE_KB_PROFILE')
    if explicit:
        return Path(explicit).expanduser()
    base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.config')))
    return base / 'memory-units/profile.json'


def target(profile, relative):
    root = Path(profile['vault']).expanduser().resolve()
    if not isinstance(relative, str):
        raise ValueError('Path must be a relative Markdown path')
    normalized = relative.replace('\\', '/')
    parts = normalized.split('/')
    if (not normalized or ':' in normalized or normalized.startswith('/') or
            any(p in {'', '.', '..'} or p.startswith('.') for p in parts)):
        raise ValueError('Hidden, absolute and escaping paths are not allowed')
    path = (root / normalized).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != '.md':
        raise ValueError('Target must stay inside the knowledge folder and end in .md')
    return path


def validate_profile(profile):
    if not isinstance(profile, dict) or not profile.get('vault') or not profile.get('local_state'):
        raise ValueError('Config requires vault and private local_state; run init or bind-codex')
    root = Path(profile['vault']).expanduser().resolve()
    state = Path(profile['local_state']).expanduser().resolve()
    if state == root or state.is_relative_to(root) or root.is_relative_to(state):
        raise ValueError('Private runtime state and knowledge folder must be separate trees')
    if profile.get('workspace'):
        work = Path(profile['workspace']).expanduser().resolve()
        if state == work or state.is_relative_to(work):
            raise ValueError('Private state must be outside the potentially synced workspace')
    return profile


def parse_page(text):
    """Use a real safe YAML parser; never silently approximate YAML with regex."""
    try:
        import yaml
    except ImportError as exc:
        raise ValueError('Missing PyYAML. Use the selected Python: -m pip install -r <skill>/requirements.txt') from exc
    lines = text.lstrip('\ufeff').splitlines(keepends=True)
    meta, body = {}, text.lstrip('\ufeff')
    if lines and lines[0].strip() == '---':
        end = next((i for i in range(1, len(lines)) if lines[i].strip() in {'---', '...'}), None)
        if end is None:
            raise ValueError('Unclosed YAML frontmatter')
        try:
            # Reject duplicate keys instead of silently discarding an identity/scope.
            class UniqueLoader(yaml.SafeLoader):
                pass
            def mapping(loader, node, deep=False):
                loader.flatten_mapping(node)
                result = {}
                for key_node, val_node in node.value:
                    key = loader.construct_object(key_node, deep=deep)
                    if key in result:
                        raise ValueError('Duplicate YAML field: ' + str(key))
                    result[key] = loader.construct_object(val_node, deep=deep)
                return result
            UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
            meta = yaml.load(''.join(lines[1:end]), Loader=UniqueLoader) or {}
        except yaml.YAMLError as exc:
            raise ValueError('Invalid YAML frontmatter') from exc
        if not isinstance(meta, dict):
            raise ValueError('Frontmatter must be a mapping')
        body = ''.join(lines[end + 1:])
    # JSON serialization of YAML dates is explicit; they remain ISO calendar facts.
    meta = json.loads(json.dumps(meta, ensure_ascii=False, default=lambda x: x.isoformat() if isinstance(x, (date, datetime)) else str(x)))
    return meta, body


def norm(text):
    return ''.join(re.findall(r'[a-z0-9\u3400-\u9fff]+', str(text).casefold()))


def terms(text):
    result = set(re.findall(r'[a-z0-9][a-z0-9_.+-]*', str(text).casefold()))
    for run in re.findall(r'[\u3400-\u9fff]+', str(text)):
        result.add(run)
        result.update(run[i:i+2] for i in range(len(run)-1))
    return result


def links(body):
    result, relation_section = [], False
    fence = None
    for lineno, line in enumerate(body.splitlines(), 1):
        fenced = re.match(r'^\s*(`{3,}|~{3,})', line)
        if fenced:
            marker = fenced.group(1)[0]
            fence = None if fence == marker else marker if fence is None else fence
            continue
        if fence:
            continue
        heading = re.match(r'^#{1,6}\s+(.+)', line)
        if heading:
            relation_section = heading.group(1).strip().casefold() in {'关联', '关系', 'relations'}
        for match in re.finditer(r'\[\[([^\]|]+)(?:\|[^\]]*)?\]\]', line):
            reference, _, anchor = match.group(1).partition('#')
            reference = reference.rstrip('\\')  # Markdown tables escape the alias separator as \|.
            label = re.sub(r'^\s*[-*+]\s*', '', line[:match.start()]).strip() if relation_section else ''
            result.append({'target': reference, 'anchor': anchor, 'relation': label,
                           'body_line': lineno})
    return result


def heading_spans(body):
    result, fence = [], None
    for i, line in enumerate(body.splitlines(keepends=True)):
        marker = re.match(r'^\s*(`{3,}|~{3,})', line)
        if marker:
            kind = marker.group(1)[0]
            fence = None if fence == kind else kind if fence is None else fence
        elif not fence and (match := re.match(r'^(#{1,6})\s+(.+?)\s*#*\s*$', line)):
            result.append((i, len(match.group(1)), match.group(2).strip()))
    return result


def has_anchor(body, anchor):
    anchor = anchor.rstrip('\\')
    if not anchor:
        return True
    if anchor.startswith('^'):
        return bool(re.search(r'(?:^|\s)' + re.escape(anchor) + r'\s*$', body, re.M))
    return any(norm(title) == norm(anchor) for _, _, title in heading_spans(body))


def validate_page(text, path, role=None):
    meta, body = parse_page(text)
    role = role or ('memory' if meta.get('type') in {'记忆元', 'memory'} else 'other')
    if role == 'memory':
        for key in ('id', 'type', 'scope', 'status', 'updated'):
            if not isinstance(meta.get(key), str) or not meta[key].strip():
                raise ValueError(f'{path}: memory needs nonempty {key}')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]*', meta['id']):
            raise ValueError(f'{path}: invalid stable ID')
        if not re.search(r'^#\s+\S', body, re.M):
            raise ValueError(f'{path}: memory needs a title describing its use')
    if role == 'navigation':
        for line in body.splitlines():
            # A navigation body contains links, optional bullets and headings only.
            residual = re.sub(r'\[\[[^\]]+\]\]|\[[^\]]*\]\([^)]+\)', '', line)
            if line.strip() and not line.startswith('#') and residual.strip(' \t-*+'):
                raise ValueError(f'{path}: navigation body must contain links only')
    for key in ('aliases', 'topics'):
        if key in meta and (not isinstance(meta[key], list) or not all(isinstance(v, str) for v in meta[key])):
            raise ValueError(f'{path}: {key} must be a list of strings')
    if 'dynamic' in meta and type(meta['dynamic']) is not bool:
        raise ValueError(f'{path}: dynamic must be true or false')
    if 'review_after_days' in meta and (type(meta['review_after_days']) is not int or meta['review_after_days'] < 1):
        raise ValueError(f'{path}: review_after_days must be a positive integer')
    for key in ('updated', 'verified_at', 'valid_from', 'valid_until', 'review_on'):
        if key in meta:
            try:
                datetime.fromisoformat(str(meta[key]).replace('Z', '+00:00'))
            except ValueError as exc:
                raise ValueError(f'{path}: invalid ISO {key}') from exc
    return meta, body


def refresh(profile):
    validate_profile(profile)
    root, state = Path(profile['vault']).resolve(), Path(profile['local_state'])
    index_file = state / 'index.json'
    try:
        previous = load_json(index_file)
        if previous.get('version') != INDEX_VERSION or previous.get('vault') != str(root):
            previous = {}
        elif not isinstance(previous.get('pages'), list) or not all(isinstance(p, dict) and
                all(k in p for k in ('path', 'id', 'title', 'meta', 'summary', 'body', 'links', 'sha256'))
                for p in previous['pages']):
            previous = {}
    except (OSError, ValueError, TypeError, AttributeError):
        previous = {}
    old = {p['path']: p for p in previous.get('pages', [])}
    pages, errors, changed = [], [], []
    for path in sorted(root.rglob('*.md')):
        relative = path.relative_to(root).as_posix()
        if any(part.startswith('.') for part in Path(relative).parts) or not path.resolve().is_relative_to(root):
            continue
        try:
            text = path.read_text(encoding='utf-8-sig')
            sha = fingerprint(text)
            if relative in old and old[relative].get('sha256') == sha:
                pages.append(old[relative])
                continue
            meta, body = validate_page(text, relative)
            heading = re.search(r'^#\s+(.+)', body, re.M)
            title = heading.group(1).strip() if heading else path.stem
            summary = next((l.strip() for l in body.splitlines() if l.strip() and not l.startswith('#')), '')
            pages.append({'path': relative, 'id': meta.get('id'), 'title': title,
                          'meta': meta, 'summary': summary, 'body': body,
                          'links': links(body), 'sha256': sha})
            changed.append(relative)
        except (OSError, ValueError, TypeError) as exc:
            errors.append({'path': relative, 'reason': str(exc)})
    removed = sorted(set(old) - {p['path'] for p in pages} - {p['path'] for p in errors})
    result = {'version': INDEX_VERSION, 'vault': str(root), 'pages': pages, 'errors': errors}
    save_json(index_file, result)
    return result, {'changed': changed, 'removed': removed, 'pages': len(pages), 'errors': errors}


def resolve(index, reference):
    reference = reference.replace('\\', '/')
    if reference.startswith('#') or not reference:
        return []
    ref = reference.removesuffix('.md')
    exact = [p for p in index['pages'] if p.get('id') == reference or p['path'].removesuffix('.md') == ref]
    if exact:
        return exact
    return [p for p in index['pages'] if (norm(Path(p['path']).stem) == norm(ref) or
            norm(p['title']) == norm(ref) or any(norm(a) == norm(ref) for a in p['meta'].get('aliases', [])))]


def temporal(meta, as_of):
    """Return a reason to withhold default current use; never infer truth from age."""
    moment = datetime.fromisoformat(str(as_of).replace('Z', '+00:00')).date()
    if str(meta.get('status', '')).strip().casefold() in NOT_CURRENT:
        return 'lifecycle:' + meta['status']
    for field, direction in (('valid_from', 'before'), ('valid_until', 'after')):
        if meta.get(field):
            point = datetime.fromisoformat(str(meta[field]).replace('Z', '+00:00')).date()
            if (direction == 'before' and moment < point) or (direction == 'after' and moment >= point):
                return field
    return None


def withheld_reason(profile, page, as_of):
    return (temporal(page['meta'], as_of) or cold_reason(profile, page['path'], page['meta'])
            or review_reason(page['meta'], as_of))


def search(profile, query, scope=None, include_history=False, as_of=None, *, _index=None, automatic=False):
    index, info = refresh(profile) if _index is None else _index
    as_of = as_of or date.today().isoformat()
    day(as_of)
    exact = {p['path'] for p in resolve(index, query)}
    qterms, qnorm = terms(query), norm(query)
    eligible, review = [], []
    # Don't fall back to other projects if the requested project is due for review.
    if automatic and not scope and not include_history:
        match = 'project:' + query.strip().casefold()
        scope = next((p['meta']['scope'] for p in index['pages']
                      if str(p['meta'].get('scope')).casefold() == match), None)
    for page in index['pages']:
        meta = page['meta']
        if scope and meta.get('scope') != scope:
            continue
        navigation = meta.get('kind') in ('导航', 'navigation') or meta.get('type') in ('导航', 'navigation')
        on_demand = meta.get('on_demand', meta.get('retrieval') == 'on_demand')
        if automatic and not include_history and (navigation or on_demand):
            continue
        reason = withheld_reason(profile, page, as_of)
        if reason and not include_history:
            if reason in {'unverified', 'review-due', 'future-verification', 'verification-due'}:
                if (scope and query.casefold().strip() == str(scope).removeprefix('project:').casefold()) or page['path'] in exact or qterms & terms(page['title'] + ' ' + page['path'] + ' ' + page['body'] + ' ' + ' '.join(meta.get('aliases', []))):
                    review.append({'path': page['path'], 'reason': reason})
            continue
        title = ' '.join([page['path'], page['title'], *meta.get('aliases', [])])
        title_terms = terms(title)
        hits = qterms & (title_terms | terms(page['body']))
        eligible.append((page, reason, title, title_terms, navigation, on_demand, sorted(hits)))
    freq = Counter(term for *_, hits in eligible for term in hits)
    candidates = []
    for page, reason, title, title_terms, navigation, on_demand, hits in eligible:
        meta = page['meta']
        score = (10000 if page['path'] in exact else 0) + sum((8 if t in title_terms else 1) *
                 (1 + math.log((1 + len(eligible)) / (1 + freq[t]))) for t in hits)
        if automatic and scope and norm(query) == norm(str(scope).removeprefix('project:')):
            score += 5
        if qnorm and qnorm in norm(title):
            score += 50
        if score:
            parts, _ = excerpts(page['body'], qterms, terms, 400)
            summary = parts[0]['text'] if parts else ''
            candidates.append({k: page[k] for k in ('path', 'id', 'title', 'sha256')} | {
                'summary': summary,
                'navigation': navigation,
                'scope': meta.get('scope'), 'status': meta.get('status'),
                'kind': meta.get('kind'), 'score': score, 'matched': hits,
                'on_demand': on_demand, 'withheld_reason': reason,
                'relations': [r for r in page['links'] if r['relation']]})
    candidates.sort(key=lambda p: (-p['score'], p['path']))
    return {'status': 'candidates', 'query': query, 'as_of': as_of, 'candidates': candidates,
            'review_required': review, 'index_errors': info['errors'], 'complete': not info['errors']}


def context(profile, query, scope=None, as_of=None, limit=3, budget=1200):
    if limit < 1 or budget < 1:
        raise ValueError('limit and budget must be positive')
    index, info = refresh(profile)
    found = search(profile, query, scope, as_of=as_of, _index=(index, info), automatic=True)
    pages = {p['path']: p for p in index['pages']}
    matches = found['candidates']
    notes = []
    for pos, candidate in enumerate(matches):
        if len(notes) == limit or budget <= 0:
            break
        page = pages[candidate['path']]
        remaining = max(1, budget // min(limit - len(notes), len(matches) - pos))
        parts, more = excerpts(page['body'], terms(query), terms, remaining)
        if not parts:
            continue
        budget -= sum(len(p['text']) + len(p['heading']) for p in parts)
        notes.append({'path': page['path'], 'id': page['id'], 'scope': page['meta'].get('scope'),
                      'verified_at': page['meta'].get('verified_at'), 'excerpts': parts, 'more': more})
    return {'status': 'context' if found['complete'] else 'incomplete-index',
            'notes': notes, 'not_shown': len(found['candidates']) - len(notes),
            'review_required': found['review_required'], 'index_errors': found['index_errors']}


def review_pages(profile, pages, as_of, paths=None):
    """Return actionable findings, without saving an audit log or changing Markdown."""
    issues, groups = [], {}
    for p in pages:
        name, meta = p['path'], p['meta']
        lifecycle = temporal(meta, as_of)
        if cold_reason(profile, name, meta):
            continue
        if lifecycle:
            if lifecycle == 'valid_until' and (paths is None or name in paths):
                issues.append({'path': name, 'reason': 'expired'})
            continue
        key = body_key(p)
        if key and live(meta):
            groups.setdefault((str(meta.get('scope')), key), []).append(name)
        if paths is not None and name not in paths:
            continue
        reason = review_reason(meta, as_of)
        if reason:
            issues.append({'path': name, 'reason': reason})
        if live(meta) and (any(HISTORY.match(title) for _, _, title in heading_spans(p['body']))
                           or sum(bool(LOG.match(s)) for s in content_lines(p['body'])) >= 3):
            issues.append({'path': name, 'reason': 'possible-log'})
    for names in groups.values():
        if len(names) > 1 and (paths is None or paths.intersection(names)):
            issues.append({'paths': names, 'reason': 'duplicate-body'})
    return issues


def review(profile, paths=None, as_of=None):
    index, info = refresh(profile)
    selected = set(paths) if paths else None
    if selected and selected - {p['path'] for p in index['pages']}:
        raise ValueError('Use exact indexed paths for --path')
    when = as_of or date.today().isoformat()
    day(when)
    findings = review_pages(profile, index['pages'], when, selected)
    return {'status': 'needs-review' if findings or info['errors'] else 'ok',
            'findings': findings, 'index_errors': info['errors']}


def read(profile, reference, section=None, as_of=None):
    index, info = refresh(profile)
    matches = resolve(index, reference)
    if len(matches) != 1:
        return {'status': 'missing' if not matches else 'ambiguous',
                'matches': [p['path'] for p in matches], 'index_errors': info['errors']}
    page = matches[0]
    body = page['body']
    if section:
        lines = body.splitlines(keepends=True)
        headings = heading_spans(body)
        def subtree(start, level):
            end = next((i for i, other, _ in headings if i > start and other <= level), len(lines))
            return ''.join(lines[start:end])
        selected = [subtree(i, level) for i, level, title in headings if title == section]
        if not selected:
            return {'status': 'missing-section', 'path': page['path'], 'section': section}
        necessary = [subtree(i, level) for i, level, title in headings
                     if re.search(r'条件|适用|依据|来源|时效|有效|condition|source|valid', title, re.I)]
        body = '\n'.join(dict.fromkeys(selected + necessary))
    outgoing = []
    for link in page['links']:
        outgoing.append({**link, 'resolved': [p['path'] for p in resolve(index, link['target'])]})
    backlinks = [{'path': p['path'], **link} for p in index['pages'] for link in p['links']
                 if page['path'] in [r['path'] for r in resolve(index, link['target'])]]
    moment = as_of or date.today().isoformat()
    return {'status': 'read', 'path': page['path'], 'id': page['id'], 'meta': page['meta'],
            'sha256': page['sha256'], 'body': body, 'as_of': moment,
            'withheld_reason': withheld_reason(profile, page, moment), 'relations': outgoing, 'backlinks': backlinks}


def check(profile):
    return check_index(*refresh(profile))


def check_index(index, info):
    errors, warnings, ids = list(info['errors']), [], {}
    for page in index['pages']:
        if page['id']:
            if page['id'] in ids:
                errors.append({'path': page['path'], 'reason': 'duplicate_id', 'other': ids[page['id']]})
            ids[page['id']] = page['path']
        if page['meta'].get('scope') == 'general':
            warnings.append({'path': page['path'], 'reason': 'legacy_general_not_global_preference'})
        for link in page['links']:
            matches = resolve(index, link['target']) if link['target'] else [page]
            if link['target'] and len(matches) != 1:
                errors.append({'path': page['path'], 'reason': 'broken_link' if not matches else 'ambiguous_link', **link})
            elif len(matches) == 1 and not has_anchor(matches[0]['body'], link['anchor']):
                errors.append({'path': page['path'], 'reason': 'broken_anchor', **link})
    return {'status': 'ok' if not errors else 'needs-review', 'pages': len(index['pages']), 'errors': errors, 'warnings': warnings}


def verify_saved(profile, result):
    observations = []
    for item in result.get('pages', []):
        if item.get('status') not in {'saved', 'no_change'}:
            continue
        path = target(profile, item['path'])
        current = path.read_text(encoding='utf-8-sig') if path.is_file() else None
        observations.append({'path': item['path'], 'present': current is not None,
                             'exact': current is not None and fingerprint(current) == item['sha256'],
                             'evidence_present': current is not None and all(e in current for e in item['evidence'])})
    return observations


def apply_plan(profile, plan, apply=False):
    validate_profile(profile)
    opid = plan.get('operation_id', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', opid):
        raise ValueError('operation_id needs a stable safe identifier')
    operations = plan.get('operations')
    if not isinstance(operations, list) or not operations or not isinstance(plan.get('reason'), str) or not plan['reason'].strip():
        raise ValueError('Plan requires a reason and nonempty operations')
    state = Path(profile['local_state'])
    receipt_path = state / 'operations' / (opid + '.json')
    signature = fingerprint(json.dumps(plan, sort_keys=True, ensure_ascii=False, allow_nan=False))
    with local_lock(state / 'memory.lock'):
        previous = load_json(receipt_path) if receipt_path.is_file() else None
        if previous and previous.get('plan_sha256') != signature:
            raise ValueError('operation_id was already used for a different plan')
        if previous and previous.get('status') in {'saved', 'no_change'}:
            return {**previous, 'replayed': False, 'current_readback': verify_saved(profile, previous)}
        index, _ = refresh(profile)
        prepared, paths = [], set()
        prior_pages = {p['path']: p for p in (previous or {}).get('pages', []) if p.get('status') in {'saved', 'no_change'}}
        for operation in operations:
            path = target(profile, operation['path'])
            if operation.get('scope_only'):
                from maintenance import regular
                regular(profile, operation['path'])
            relative = path.relative_to(Path(profile['vault']).resolve()).as_posix()
            if relative in paths:
                raise ValueError('Combine changes to the same path in one operation')
            paths.add(relative)
            after, evidence = operation.get('after'), operation.get('evidence')
            if not isinstance(after, str) or not isinstance(evidence, list) or not evidence or not all(isinstance(e, str) and e.strip() and e in after for e in evidence):
                raise ValueError('after needs actual text and nonempty literal evidence fragments')
            if 'before_sha256' not in operation:
                raise ValueError('Specify before_sha256 (null for a new page) from an actual read')
            meta, _ = validate_page(after, relative, operation.get('role'))
            if operation.get('id') != meta.get('id'):
                raise ValueError('Plan ID must match resulting page ID, including null for routing/source pages')
            original = path.read_text(encoding='utf-8-sig') if path.is_file() else None
            original_meta = parse_page(original)[0] if original is not None else {}
            if operation.get('scope_only') and original is not None and fingerprint(original) == operation['before_sha256']:
                if (original_meta.get('scope') != 'general' or
                        not re.fullmatch(r'(?:device|object|project):[^\r\n]+', meta.get('scope', '')) or
                        parse_page(after) != ({**original_meta, 'scope': meta['scope']}, parse_page(original)[1])):
                    raise ValueError('Scope migration must preserve all other fields and content')
            if original_meta.get('id') and original_meta['id'] != meta.get('id'):
                raise ValueError('Existing stable ID must be preserved')
            collisions = [p['path'] for p in index['pages'] if meta.get('id') and p['id'] == meta['id'] and p['path'] != relative]
            if collisions:
                raise ValueError('Stable ID belongs to a different page: ' + ', '.join(collisions))
            prepared.append({'path': relative, 'target': path, 'after': after, 'meta': meta,
                             'before_sha256': operation['before_sha256'], 'original': original,
                             'evidence': evidence, 'prior': prior_pages.get(relative)})
        # Validate changed references against the complete proposed batch before writing.
        proposed = {'pages': [p for p in index['pages'] if p['path'] not in paths] + [
            {'path': p['path'], 'id': p['meta'].get('id'),
             'title': next((title for _, level, title in heading_spans(parse_page(p['after'])[1]) if level == 1), Path(p['path']).stem),
             'body': parse_page(p['after'])[1], 'meta': p['meta']} for p in prepared]}
        batch_ids = [p['id'] for p in proposed['pages'] if p.get('id')]
        if len(batch_ids) != len(set(batch_ids)):
            raise ValueError('Batch contains duplicate stable IDs')
        proposed_by_path = {p['path']: p for p in proposed['pages']}
        today = date.today().isoformat()
        # Apply the same safeguards in preview and write, including forward references.
        for item in prepared:
            page = proposed_by_path[item['path']]
            meta = page['meta']
            if (item['prior'] or not live(meta) or cold_reason(profile, item['path'], meta)
                    or str(meta.get('status', '')).strip().casefold() in NOT_CURRENT):
                continue
            previous_body = parse_page(item['original'] or '')[1]
            key = body_key(page)
            if previous_body == page['body']:
                continue
            guard_update(previous_body, page)
            if key and key != body_key({'body': previous_body}):
                for other in proposed['pages']:
                    if (other is not page and other['meta'].get('scope') == meta.get('scope')
                            and not cold_reason(profile, other['path'], other['meta'])
                            and not temporal(other['meta'], today) and key == body_key(other)):
                        raise ValueError(f"{item['path']}: same body in this scope: {other['path']}")
        for item in prepared:
            for link in links(parse_page(item['after'])[1]):
                matches = resolve(proposed, link['target']) if link['target'] else [next(p for p in proposed['pages'] if p['path'] == item['path'])]
                if link['target'] and len(matches) != 1:
                    raise ValueError(f"{item['path']}: unresolved or ambiguous link {link['target']}")
                if len(matches) == 1 and not has_anchor(matches[0]['body'], link['anchor']):
                    raise ValueError(f"{item['path']}: missing target heading/block {link['anchor']}")
        pages = []
        for item in prepared:
            if item['prior']:
                pages.append(item['prior'])
                continue
            original_hash = fingerprint(item['original']) if item['original'] is not None else None
            if original_hash != item['before_sha256'] and item['original'] != item['after']:
                pages.append({'path': item['path'], 'status': 'conflict', 'reason': 'original_changed'})
                continue
            if not apply:
                pages.append({'path': item['path'], 'status': 'would_save' if item['original'] != item['after'] else 'no_change'})
                continue
            try:
                # Precondition again immediately before replacement; external writers/sync still need coordination.
                now = item['target'].read_text(encoding='utf-8-sig') if item['target'].is_file() else None
                if now != item['original']:
                    pages.append({'path': item['path'], 'status': 'conflict', 'reason': 'changed_during_apply'})
                    continue
                if now != item['after']:
                    output = item['after']
                    if now is not None:
                        raw = item['target'].read_bytes()
                        if raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n') != now:
                            raise ValueError('Changed during save')
                        if b'\r\n' in raw and b'\n' not in raw.replace(b'\r\n', b''):
                            output = output.replace('\r\n', '\n').replace('\n', '\r\n')
                        if raw.startswith(b'\xef\xbb\xbf'):
                            output = '\ufeff' + output
                    atomic_text(item['target'], output)
                actual = item['target'].read_text(encoding='utf-8-sig')
                if actual != item['after']:
                    raise ValueError('readback_mismatch')
                pages.append({'path': item['path'], 'status': 'saved' if now != actual else 'no_change',
                              'sha256': fingerprint(actual), 'evidence': item['evidence']})
            except (OSError, ValueError) as exc:
                pages.append({'path': item['path'], 'status': 'deferred', 'reason': str(exc)})
            # Persist partial progress after each file; retries never replay a completed page.
            save_json(receipt_path, {'operation_id': opid, 'plan_sha256': signature, 'status': 'partial', 'pages': pages})
        failed = [p for p in pages if p['status'] in {'conflict', 'deferred'}]
        succeeded = [p for p in pages if p['status'] in {'saved', 'no_change'}]
        status = ('preview' if not apply and not failed else 'partial' if failed and succeeded else
                  'conflict' if failed and any(p['status'] == 'conflict' for p in failed) else
                  'deferred' if failed else 'saved' if any(p['status'] == 'saved' for p in pages) else 'no_change')
        result = {'operation_id': opid, 'plan_sha256': signature, 'status': status, 'pages': pages}
        if apply:
            result['review'] = review_pages(profile, proposed['pages'], today,
                                            {p['path'] for p in succeeded})
            save_json(receipt_path, result)
            try:
                _, info = refresh(profile)
                result['index'] = info
            except (OSError, ValueError) as exc:
                result['index_error'] = str(exc)  # Saved Markdown is still saved.
            result['current_readback'] = verify_saved(profile, result)
        return result


def initialize(config, vault=None, entry=None, workspace=None, local_state=None, model=None, apply=False):
    config = Path(config).expanduser().resolve()
    before = config.read_bytes() if config.is_file() else None
    previous = json.loads(before.decode('utf-8-sig')) if before else {}
    selected = Path(vault or previous.get('vault', '')).expanduser().resolve() if (vault or previous.get('vault')) else None
    if selected is None:
        raise ValueError('Provide the chosen knowledge folder with --vault')
    if previous.get('vault') and Path(previous['vault']).resolve() != selected:
        raise ValueError('Existing config selects another knowledge folder; choose a separate config or explicitly migrate')
    profile = {**previous, 'vault': str(selected), 'entry': entry or previous.get('entry') or '00_知识首页.md',
               'local_state': str(Path(local_state or previous.get('local_state') or config.parent / 'runtime').expanduser().resolve()),
               'memory_units_version': VERSION}
    if workspace or previous.get('workspace'):
        profile['workspace'] = str(Path(workspace or previous['workspace']).expanduser().resolve())
    if model:
        profile['jev_model'] = model
    validate_profile(profile)
    entry_path = target(profile, profile['entry'])
    # Templates are for a NEW empty folder only. Existing layouts require the real entry.
    populated = selected.exists() and any(selected.iterdir())
    if populated and not entry_path.is_file():
        raise ValueError('Existing folder: specify its actual Markdown entry; no second template is generated')
    created = []
    if apply:
        selected.mkdir(parents=True, exist_ok=True)
        if not populated:
            template = Path(__file__).resolve().parent.parent / 'assets/starter'
            for source in sorted(template.rglob('*.md')):
                relative = source.relative_to(template).as_posix()
                if relative == '00_知识首页.md':
                    relative = profile['entry']
                destination = target(profile, relative)
                if destination.exists():
                    raise ValueError('Initialization target already exists: ' + relative)
                content = source.read_text(encoding='utf-8').replace('{{ENTRY}}', profile['entry'].removesuffix('.md'))
                atomic_text(destination, content)
                created.append(relative)
        if (config.read_bytes() if config.is_file() else None) != before:
            raise ValueError('Config changed during initialization; re-read it')
        save_json(config, profile)
    return {'status': 'initialized' if apply else 'preview', 'config': str(config),
            'bindings': {k: profile[k] for k in ('vault', 'entry', 'local_state', 'memory_units_version')}, 'created': created}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=default_config())
    parser.add_argument('--output', type=Path, help='Save full result; print only a compact summary')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    init = sub.add_parser('init')
    for flag in ('vault', 'entry', 'workspace', 'local-state', 'model'):
        init.add_argument('--' + flag)
    init.add_argument('--apply', action='store_true')
    q = sub.add_parser('search')
    q.add_argument('query')
    q.add_argument('--scope')
    q.add_argument('--include-history', action='store_true')
    q.add_argument('--as-of')
    q = sub.add_parser('context', help='Short current excerpts; use read for full conditions')
    q.add_argument('query')
    q.add_argument('--scope')
    q.add_argument('--as-of')
    q.add_argument('--limit', type=int, default=3)
    q.add_argument('--budget', type=int, default=1200)
    q = sub.add_parser('review', help='Report stale facts, duplicates and likely logs')
    q.add_argument('--path', action='append')
    q.add_argument('--as-of')
    q = sub.add_parser('read')
    q.add_argument('reference')
    q.add_argument('--section')
    q.add_argument('--as-of')
    sub.add_parser('refresh')
    sub.add_parser('check')
    p = sub.add_parser('scopes', help='Suggest legacy scopes or generate a normal apply plan')
    p.add_argument('--decisions', type=Path)
    p = sub.add_parser('maintain', help='Check changed and due notes; retain unresolved findings')
    p.add_argument('--full', action='store_true')
    p.add_argument('--accept', metavar='TOKEN')
    p = sub.add_parser('quarantine', help='Preview one reversible move to private pending-delete')
    p.add_argument('path')
    p.add_argument('--keep', required=True)
    p.add_argument('--confirm', metavar='TOKEN')
    p = sub.add_parser('apply')
    p.add_argument('plan', type=Path)
    p.add_argument('--apply', action='store_true')
    sub.add_parser('new-id')
    sub.add_parser('apply-stdin', help='Host bridge: read {profile,plan} from stdin; no duplicate config file')
    args = parser.parse_args()
    try:
        if args.command == 'apply-stdin':
            message = json.load(sys.stdin)
            for operation in message['plan']['operations']:
                if 'id' not in operation:  # Legacy host plans: resolve with the same safe YAML parser.
                    operation['id'] = parse_page(operation['after'])[0].get('id')
            result = apply_plan(message['profile'], message['plan'], apply=True)
        elif args.command == 'new-id':
            result = {'id': 'mem-' + uuid.uuid4().hex}
        elif args.command == 'init':
            result = initialize(args.config, args.vault, args.entry, args.workspace, args.local_state, args.model, args.apply)
        elif args.command == 'status':
            result = {'version': VERSION, 'python': sys.executable, 'python_version': sys.version.split()[0],
                      'pyyaml_available': importlib.util.find_spec('yaml') is not None, 'config': str(args.config),
                      'configured': args.config.is_file()}
            if args.config.is_file():
                profile = validate_profile(load_json(args.config))
                result['bindings'] = {k: profile.get(k) for k in ('vault', 'entry', 'workspace', 'local_state', 'jev_model')}
                result['entry_exists'] = target(profile, profile.get('entry', '00_知识首页.md')).is_file()
        else:
            profile = validate_profile(load_json(args.config))
            if args.command == 'search':
                result = search(profile, args.query, args.scope, args.include_history, args.as_of)
            elif args.command == 'context':
                result = context(profile, args.query, args.scope, args.as_of, args.limit, args.budget)
            elif args.command == 'scopes':
                from maintenance import scopes
                choices = load_json(args.decisions)['decisions'] if args.decisions else None
                if args.decisions and not isinstance(choices, dict):
                    raise ValueError('Expected a decisions mapping')
                result = scopes(profile, choices)
            elif args.command == 'maintain':
                from maintenance import maintain
                result = maintain(profile, args.full, args.accept)
            elif args.command == 'quarantine':
                from maintenance import quarantine
                result = quarantine(profile, args.path, args.keep, args.confirm)
            elif args.command == 'review':
                result = review(profile, args.path, args.as_of)
            elif args.command == 'read':
                result = read(profile, args.reference, args.section, args.as_of)
            elif args.command == 'refresh':
                _, result = refresh(profile)
            elif args.command == 'check':
                result = check(profile)
            else:
                result = apply_plan(profile, load_json(args.plan), args.apply)
        if args.output:
            save_json(args.output, result)
            print(json.dumps({'status': result.get('status', 'refreshed'), 'output': str(args.output),
                              'candidates': len(result.get('candidates', [])), 'errors': len(result.get('errors', result.get('index_errors', [])))}, ensure_ascii=False))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 1 if result.get('status') in {'conflict', 'deferred', 'partial', 'needs-review', 'missing', 'ambiguous', 'incomplete-index', 'missing-section'} else 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'error', 'reason': str(exc)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
