"""File-backed lexical recall plus Jev relevance ranking, with no automatic write/filter threshold."""
from __future__ import annotations
import argparse
from datetime import date
import json
from pathlib import Path
from memory import default_config, fingerprint, load_json, save_json, search
from judge import run
from jev_client import MissingKey


def prepare(profile, query, task, as_of, scope=None, include_history=False, model=None):
    found = search(profile, query, scope=scope, include_history=include_history, as_of=as_of)
    candidates = found['candidates']
    items = [{k: c.get(k) for k in ('id', 'path', 'title', 'summary', 'scope', 'status', 'kind', 'on_demand', 'relations', 'sha256')} for c in candidates]
    questions = {f'relevant_{i}': {'type': 'noul', 'instructions':
        f'针对 task 的实际缺口，items[{i}] 是否值得进一步读原文？按提供的用途、范围、状态和证据判断；只是同领域或其他项目相似不算直接有用，on_demand 不表示不相关。',
        'criteria': {'true': '有具体作用，进一步原文可能补足当前缺口', 'false': '与缺口无关或范围/条件不适用'}} for i in range(len(items))}
    request = {'model': model or profile.get('jev_model'), 'state': {'task': task, 'query': query, 'as_of': as_of, 'items': items},
               'questions': questions, 'decision_context': {'policy_version': 'recall-relevance-v1', 'as_of': as_of,
               'task_sha256': fingerprint(task), 'evidence_sha256': fingerprint(json.dumps(items, sort_keys=True, ensure_ascii=False))}}
    return found, request


def recall(profile, query, task, as_of, scope=None, include_history=False, model=None):
    found, request = prepare(profile, query, task, as_of, scope, include_history, model)
    if not found['candidates']:
        return {'status': 'missing-record' if found['complete'] else 'incomplete-index', 'ranked': [],
                'index_errors': found['index_errors'], 'jev_calls': 0}
    result = run(request, Path(profile['local_state']) / 'jev-cache')
    ranked, unjudged = [], []
    for i, candidate in enumerate(found['candidates']):
        judgment = result['judgments'][f'relevant_{i}']
        if judgment['status'] == 'judged':
            ranked.append({**candidate, 'relevance_probability': judgment['value']})
        else:
            unjudged.append(candidate)
    ranked.sort(key=lambda c: (-c['relevance_probability'], -c['score'], c['path']))
    return {'status': result['status'] if found['complete'] else 'partial', 'task': task, 'query': query,
            'as_of': as_of, 'ranked': ranked, 'unjudged_candidates': unjudged,
            'index_errors': found['index_errors'], 'judgment': result, 'jev_calls': 0 if result.get('cached') else 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query')
    parser.add_argument('--task', required=True)
    parser.add_argument('--config', type=Path, default=default_config())
    parser.add_argument('--as-of', default=date.today().isoformat())
    parser.add_argument('--scope')
    parser.add_argument('--include-history', action='store_true')
    parser.add_argument('--model')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        profile = load_json(args.config)
        if args.dry_run:
            found, request = prepare(profile, args.query, args.task, args.as_of, args.scope, args.include_history, args.model)
            result = {'status': 'prepared', 'request': request, 'candidates': len(found['candidates']), 'index_errors': found['index_errors']}
        else:
            result = recall(profile, args.query, args.task, args.as_of, args.scope, args.include_history, args.model)
        save_json(args.output, result)
        print(json.dumps({'status': result['status'], 'output': str(args.output),
                          'ranked': len(result.get('ranked', [])), 'unjudged': len(result.get('unjudged_candidates', [])),
                          'jev_calls': result.get('jev_calls', 0),
                          'suggested_first_read': ({k: result['ranked'][0].get(k) for k in ('id', 'path', 'relevance_probability')}
                                                   if result.get('ranked') else None)}, ensure_ascii=False))
        return 0 if result['status'] in {'judged', 'prepared', 'missing-record'} else 1
    except (OSError, ValueError, KeyError, TypeError, MissingKey) as exc:
        result = {'status': 'unjudged', 'reason': str(exc)}
        try:
            save_json(args.output, result)
        except OSError:
            result['output_error'] = 'Could not save result; do not reuse an older file'
        print(json.dumps(result, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
