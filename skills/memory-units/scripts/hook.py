"""Optional native host Hook bridge. No network, semantic model calls or scheduler.

Use event only from a real supported host. CLI activate/review tracks actual work.
Legacy Codex Star Core sessions/turns remain readable during migration.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import sys
import uuid
from memory import (VERSION, default_config, fingerprint, load_json, save_json, target)


def session_file(profile, session):
    return Path(profile['local_state']) / 'sessions' / (fingerprint(session)[:32] + '.json')


def turn_file(profile, token):
    if not re.fullmatch(r'[0-9a-f]{32}', token):
        raise ValueError('Invalid turn token')
    return Path(profile['local_state']) / 'turns' / (token + '.json')


def active(profile, session):
    pointer = session_file(profile, session)
    return load_json(turn_file(profile, load_json(pointer)['token'])) if pointer.is_file() else None


def current(profile, token):
    state = load_json(turn_file(profile, token))
    if (active(profile, state['session']) or {}).get('token') != token:
        raise ValueError('Token is no longer the active host turn')
    return state


def rule_fingerprint(profile):
    entry = target(profile, profile.get('entry', '00_知识首页.md'))
    root = Path(profile['vault'])
    pieces = [VERSION, entry.read_text(encoding='utf-8-sig')]
    if (root / 'AGENTS.md').is_file():
        pieces.append((root / 'AGENTS.md').read_text(encoding='utf-8-sig'))
    return fingerprint('\n'.join(pieces))


def short_context(profile, state, include_entry):
    text = f"[memory-units {VERSION}] 按需读写记忆；当前材料足够就执行。"
    if include_entry:
        text += f"\n知识入口：{target(profile, profile.get('entry', '00_知识首页.md'))}。读取入口及其当前任务指向；机制按 memory-units Skill。"
    if state:
        text += f"\n本轮 Hook token：{state['token']}。只有实际记忆候选或未决操作才需跟踪；无新增正常结束。"
    return text


def pending_reason(profile, state):
    disposition = state.get('disposition', 'idle')
    if disposition in {'idle', 'none', 'excluded', 'deferred'}:
        return None
    if disposition == 'existing':
        for proof in state.get('proof', []):
            path = target(profile, proof['path'])
            if not path.is_file() or proof['excerpt'] not in path.read_text(encoding='utf-8-sig'):
                return '已有内容需要重新核对：' + proof['path']
        return None
    if disposition == 'requested':
        for opid in state.get('requests', []):
            result_file = Path(profile.get('queue', str(Path(profile['local_state']) / 'writeback'))) / 'receipts' / (opid + '.json')
            if not result_file.is_file():
                return '本端操作尚无保存结果：' + opid
            result = load_json(result_file)
            if result.get('status') != 'written':
                return '本端保存尚未完成：' + opid
            for note in result.get('notes', []):
                note_path = target(profile, note['path'])
                text = note_path.read_text(encoding='utf-8-sig') if note_path.is_file() else ''
                if not all(e in text for e in note.get('evidence', [])):
                    return '本轮保存的内容需要重新核对：' + note['path']
        return None
    if disposition == 'operations':
        for opid in state.get('operations', []):
            path = Path(profile['local_state']) / 'operations' / (opid + '.json')
            if not path.is_file() or load_json(path).get('status') not in {'saved', 'no_change'}:
                return '记忆操作尚未完成：' + opid
            from memory import verify_saved
            if not all(p['evidence_present'] for p in verify_saved(profile, load_json(path))):
                return '本轮保存后事实发生变化，需核对：' + opid
        return None
    return state.get('reason') or '有记忆候选尚未处理'


def run_event(profile, event):
    name = event.get('hook_event_name', '')
    if not profile.get('enabled', True):
        return {'continue': True} if name == 'Stop' else {}
    # Host child identities must never consume the parent's pending work or token.
    if name == 'SubagentStart' or event.get('agent_id') or event.get('subagent_id'):
        if name == 'Stop':
            return {'continue': True}
        return {'hookSpecificOutput': {'hookEventName': name,
                'additionalContext': '[memory-units] 此子任务按需只读记忆；把新增结论交父任务统一收入。'}}
    session = str(event.get('session_id') or '')
    if not session:
        return {'continue': True, 'systemMessage': 'Hook 未提供真实会话身份；按 Skill 在任务内办理。'} if name == 'Stop' else {}
    state = active(profile, session)
    if name == 'UserPromptSubmit':
        if state and str(event.get('prompt') or '').startswith('MEMORY_UNITS_REVIEW:' + state['token']):
            pass  # A host retry keeps the same operation identity.
        else:
            previous = state
            unresolved = pending_reason(profile, previous) if previous else None
            state = {'token': uuid.uuid4().hex, 'session': session, 'turn': str(event.get('turn_id') or ''),
                     'disposition': 'idle', 'attempts': 0, 'source': 'host-event',
                     'rules_sha256': rule_fingerprint(profile)}
            if unresolved:
                state['previous_pending_token'] = previous['token']
                state['previous_pending_reason'] = unresolved
            save_json(turn_file(profile, state['token']), state)
            save_json(session_file(profile, session), {'token': state['token']})
        marker = Path(profile['local_state']) / 'loaded-rules' / (fingerprint(session)[:32] + '.json')
        digest = rule_fingerprint(profile)
        seen = load_json(marker) if marker.is_file() else {}
        include = seen.get('sha256') != digest
        save_json(marker, {'sha256': digest})
        context = short_context(profile, state, include)
        if state.get('previous_pending_reason'):
            context += '\n前轮有未决事项：' + state['previous_pending_reason'] + '；先核对旧状态，勿重放旧正文。'
        return {'hookSpecificOutput': {'hookEventName': name, 'additionalContext': context}}
    if name == 'SessionStart':
        return {'hookSpecificOutput': {'hookEventName': name, 'additionalContext': short_context(profile, state, True)}}
    if name == 'Stop':
        reason = pending_reason(profile, state) if state else None
        if not reason:
            # Report issues for the current turn only. Never interrupt an unrelated task.
            notices = set()
            if state and state.get('disposition') == 'operations':
                for opid in state.get('operations', []):
                    receipt = load_json(Path(profile['local_state']) / 'operations' / (opid + '.json'))
                    notices.update(f['reason'] for f in receipt.get('review', []))
            if notices:
                return {'continue': True, 'systemMessage': '记忆复核 / Review: ' + ', '.join(sorted(notices))}
            return {'continue': True}
        state['attempts'] = state.get('attempts', 0) + 1
        save_json(turn_file(profile, state['token']), state)
        if state['attempts'] > 1:
            return {'continue': True, 'systemMessage': '已保留未完成记忆事项：' + reason}
        return {'decision': 'block', 'reason': 'MEMORY_UNITS_REVIEW:' + state['token'] + '\n' + reason + '。办理实际保存/读回或记录 deferred 及原因；不要重复执行已保存操作。'}
    return {}


def track(profile, token, disposition, reason, operation_ids=None):
    state = current(profile, token)
    if not reason.strip():
        raise ValueError('Give the actual reason')
    if disposition in {'none', 'excluded'} and (state.get('requests') or state.get('operations')):
        raise ValueError('Existing operations must finish or be explicitly deferred')
    state.update(disposition=disposition, reason=reason)
    if operation_ids:
        state['operations'] = operation_ids
        state['disposition'] = 'operations'
    save_json(turn_file(profile, token), state)
    return {'status': state['disposition']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=default_config())
    parser.add_argument('command', choices=('event', 'activate', 'review'))
    parser.add_argument('--token')
    parser.add_argument('--reason', default='')
    parser.add_argument('--disposition', choices=('none', 'excluded', 'deferred'))
    parser.add_argument('--operation-id', action='append')
    args = parser.parse_args()
    try:
        profile = load_json(args.config)
        if args.command == 'event':
            output = run_event(profile, json.load(sys.stdin))
        else:
            output = track(profile, args.token or '', 'pending' if args.command == 'activate' else args.disposition or 'deferred', args.reason, args.operation_id)
        print(json.dumps(output, ensure_ascii=True, separators=(',', ':')))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'systemMessage': 'memory-units Hook: ' + str(exc)}, ensure_ascii=True))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
