"""Local policies for retrieval, review and targeted Markdown updates."""
from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath
import re


# Compare whole folder names, not substrings of a project or filename.
COLD = {
    'source': {'原始资料', '原始材料', 'raw', 'raw materials', 'raw sources'},
    'inbox': {'待归资料', '待整理', 'inbox', 'unsorted'},
    'archive': {'归档', '历史', '历史资料', '存档', 'archive', 'archives', 'history'},
}
TYPES = {'来源记录', '原始资料', '原始记录', '待归资料', 'raw', 'raw-source', 'source-record'}
HISTORY = re.compile(r'^(?:历史(?:记录|版本|资料|回顾)?|版本历史|更新记录|变更(?:记录|历史)|更新日志|开发日志|'
                     r'维护流水|发布记录|旧版(?:本)?|changelog|history|release notes|archive)(?:$|[\s:：/（(])', re.I)
KEEP = re.compile(r'当前|现行|决定|决策|结论|要求|约束|限制|禁止|条件|待办|下一步|'
                  r'current|decision|constraint|requirement|todo|next steps|must|never|^- \[ \]', re.I)
LOG = re.compile(r'^(?:[-*+]\s+)?(?:\*\*)?(?:\d{4}[-/.]\d\d?[-/.]\d\d?'
                 r'|v?\d+\.\d+\.\d+)(?:\*\*)?[\s:：，,、\-]+', re.I)


def day(value):
    return datetime.fromisoformat(str(value).replace('Z', '+00:00')).date()


def cold_reason(profile, path, meta):
    if str(meta.get('type', '')).strip().casefold() in TYPES:
        return 'source'
    folders = [s.casefold() for s in PurePosixPath(path).parts[:-1]]
    custom = profile.get('exclude_dirs', [])
    if not isinstance(custom, list) or any(not isinstance(s, str) for s in custom):
        raise ValueError('exclude_dirs must be a list of folder names')
    if set(folders).intersection(s.casefold() for s in custom):
        return 'excluded-folder'
    for part in folders:
        name = re.sub(r'^\d+[\s_.-]+', '', part).replace('_', ' ').replace('-', ' ')
        for reason, names in COLD.items():
            if name in names:
                return reason
    return None


def review_reason(meta, as_of):
    """Editing a page does not count as verifying the facts on it."""
    today = day(as_of)
    verified = day(meta['verified_at']) if meta.get('verified_at') else None
    if verified and verified > today:
        return 'future-verification'
    if meta.get('review_on') and today >= day(meta['review_on']):
        return 'review-due'
    if meta.get('dynamic') or 'review_after_days' in meta:
        if not verified:
            return 'unverified'
        if (today - verified).days >= meta.get('review_after_days', 1):
            return 'verification-due'
    return None


def text_lines(body):
    fence = None
    for number, raw in enumerate(body.splitlines(), 1):
        line = raw.strip()
        marker = re.match(r'^\s*(`{3,}|~{3,})', raw)
        if marker:
            if not fence:
                fence = marker[1]
            elif line.rstrip(fence[0]) == '' and len(line) >= len(fence):
                fence = None
        elif not fence and line:
            yield number, line


def excerpts(body, query_terms, tokenize, budget):
    """Extract complete lines. Do not synthesize, truncate conditions or execute notes."""
    choices, heading, hidden = [], '', None
    for number, line in text_lines(body):
        match = re.match(r'^(#{1,6})\s+(.+)', line)
        if match:
            depth = len(match[1])
            if hidden is not None and depth <= hidden:
                hidden = None
            heading = match[2].strip('# ')
            if hidden is None and HISTORY.match(heading):
                hidden = depth
            continue
        if hidden or re.match(r'^(?:[-*+] \[[xX]\]|<!--|[-*+ ]*\[\[.*\]\]$|[|: -]+$)', line):
            continue
        if line.startswith(('历史按需', '历史仅供')) or (LOG.match(line) and not KEEP.search(heading)):
            continue
        overlap = len(query_terms & tokenize(heading + ' ' + line))
        priority = 4 * bool(KEEP.search(heading + ' ' + line)) + min(3, overlap)
        if re.search(r'^(?:当前|现行|current|decision)', heading + ' ' + line, re.I):
            priority += 2
        if re.search(r'约束|禁止|constraint|must|never', heading, re.I):
            priority += 2
        choices.append((-priority, number, heading, line))
    result, seen = [], set()
    # Pick one line per heading before taking a second from the same section.
    headings, first, rest = set(), [], []
    for item in sorted(choices):
        (rest if item[2] in headings else first).append(item)
        headings.add(item[2])
    for _, number, heading, line in first + rest:
        if line in seen or len(line) + len(heading) > budget:
            continue
        result.append({'heading': heading, 'body_line': number, 'text': line})
        budget -= len(line) + len(heading)
        seen.add(line)
        if len(result) == 4:
            break
    return result, len(choices) > len(result)


def body_key(page):
    lines = page['body'].strip().splitlines()
    if lines and re.match(r'^#\s', lines[0]):
        lines = lines[1:]
    return '\n'.join(s.rstrip() for s in lines if s.strip()).strip()


def content_lines(body):
    return [re.sub(r'^[-*+]\s+', '', line) for _, line in text_lines(body)
            if not line.startswith(('#', '|', '[['))]


def live(meta):
    return (str(meta.get('type', '')).casefold() in {'memory', '记忆元', '项目入口', 'project'}
            or str(meta.get('scope', '')).startswith('project:'))


def guard_update(before, page):
    """Only reject new regressions. Leave prior history and explicit archives alone."""
    old = {line for _, line in text_lines(before)}
    if any(line not in old and re.match(r'^#{1,6}\s+', line) and
           HISTORY.match(re.sub(r'^#+\s+', '', line)) for _, line in text_lines(page['body'])):
        raise ValueError(page['path'] + ': keep change logs outside active notes')
    seen = set()
    previous = set(content_lines(before))
    for line in content_lines(page['body']):
        if line in seen and line not in previous and len(line) >= 24:
            raise ValueError(page['path'] + ': duplicate paragraph')
        seen.add(line)
    added = [s for s in content_lines(page['body']) if s not in previous]
    if sum(bool(LOG.match(s)) for s in added) >= 2:
        raise ValueError(page['path'] + ': multiple new log entries')
    if before.strip() and page['body'].strip().startswith(before.strip()):
        tail = page['body'].strip()[len(before.strip()):]
        if any(LOG.match(line) or (len(line) >= 12 and line in previous)
               for line in content_lines(tail)):
            raise ValueError(page['path'] + ': replace the current conclusion instead of appending a log')
