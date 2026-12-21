"""Run and validate native Jev requests; credentials only from the process environment."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import uuid
from pathlib import Path
from jev_client import JevClient, MissingKey
from jev_protocol import validate_request, validate_response, PROTOCOL_VERSION

validate = validate_request


def run(body, cache_dir=None):
    validate_request(body)
    context = {**body.get('decision_context', {}), 'protocol_version': PROTOCOL_VERSION}
    client = JevClient(model=body['model'], env_files=(), retries=0, cache_dir=cache_dir)
    raw = client.ask(body['state'], body['questions'], cache_context=context)
    result = validate_response(body, raw)
    if raw.get('error'):
        result['errors'].append({'code': 'transport_error', 'reason': raw['error'], 'http_status': raw.get('status')})
    result.update({k: raw[k] for k in ('usage', 'seconds', 'cached', 'cache_error') if k in raw})
    result['decision_context'] = context
    result['request_sha256'] = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return result


def write_result(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--cache-dir', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        body = json.loads(args.request.read_text(encoding='utf-8-sig'))
        validate_request(body)
        if args.dry_run:
            result = {'status': 'valid', 'model': body['model'], 'questions': len(body['questions'])}
        else:
            result = run(body, args.cache_dir)
        if args.output:
            write_result(args.output, result)
            output = {k: v for k, v in result.items() if k not in {'answers', 'judgments', 'decision_context'}} | {'output': str(args.output)}
        else:
            output = result
        print(json.dumps(output, ensure_ascii=False, allow_nan=False))
        return 0 if result['status'] in {'judged', 'valid'} else 1
    except MissingKey:
        result = {'status': 'unjudged', 'reason': 'Supply TYPESAFE_API_KEY through the existing device secret launcher or process environment'}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result = {'status': 'unjudged', 'reason': str(exc)}
    if args.output:
        try:
            write_result(args.output, result)
        except OSError:
            result['output_error'] = 'Could not replace result file; do not reuse an older result'
    print(json.dumps(result, ensure_ascii=False))
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
