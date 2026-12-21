"""Validate native TypeSafe questions/answers, independently of transport or cache."""
from __future__ import annotations
import math
import json

PROTOCOL_VERSION = 'memory-units-jev-2'


def finite_number(value, minimum, maximum):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and minimum <= value <= maximum


def validate_request(body):
    if not isinstance(body, dict) or not all(k in body for k in ('model', 'state', 'questions')):
        raise ValueError('Request requires model, state, questions')
    if not isinstance(body['model'], str) or not body['model'].strip():
        raise ValueError('Select the actual configured Jev model')
    json.dumps(body, allow_nan=False)
    if not isinstance(body['state'], (str, dict, list)):
        raise ValueError('state must be a string, object or array')
    questions = body['questions']
    if not isinstance(questions, dict) or not questions:
        raise ValueError('questions must be a nonempty object')
    for qid, q in questions.items():
        if not isinstance(qid, str) or not qid.strip() or not isinstance(q, dict):
            raise ValueError('Questions need nonempty string IDs and object definitions')
        if q.get('type') not in {'noul', 'choice', 'score'} or not isinstance(q.get('instructions'), (str, dict, list)) or not q['instructions']:
            raise ValueError(f'{qid}: supported type and explicit instructions required')
        criteria, kind = q.get('criteria'), q['type']
        if kind == 'choice' and (not isinstance(criteria, dict) or not 1 <= len(criteria) <= 255 or not all(isinstance(k, str) and k for k in criteria)):
            raise ValueError(f'{qid}: choice requires 1..255 named alternatives')
        if kind == 'score' and (not isinstance(criteria, list) or not 2 <= len(criteria) <= 10):
            raise ValueError(f'{qid}: score requires 2..10 ordered levels')
        if kind == 'noul' and criteria is not None and (not isinstance(criteria, dict) or not set(criteria) <= {'true', 'false'}):
            raise ValueError(f'{qid}: noul criteria may only define true and false')


def validate_response(body, result):
    validate_request(body)
    errors, judgments, valid_answers = [], {}, {}
    answers = result.get('answers') if isinstance(result, dict) else None
    resolved = result.get('model') if isinstance(result, dict) else None
    if not isinstance(answers, dict):
        answers = {}
        errors.append({'code': 'missing_answers'})
    if not isinstance(resolved, str) or not resolved:
        errors.append({'code': 'missing_resolved_model'})
    for unknown in set(answers) - set(body['questions']):
        errors.append({'question_id': unknown, 'code': 'unknown_answer_id'})
    for qid, question in body['questions'].items():
        answer, kind = answers.get(qid), question['type']
        problem = None
        if answer is None:
            problem = 'missing_answer'
        elif not isinstance(answer, dict) or answer.get('type') != kind:
            problem = 'answer_type_mismatch'
        elif kind == 'noul':
            if not finite_number(answer.get('noul'), 0, 1):
                problem = 'invalid_noul_probability'
        else:
            choices = set(question['criteria']) if kind == 'choice' else {str(i) for i in range(len(question['criteria']))}
            probabilities = answer.get('probabilities')
            if not isinstance(probabilities, dict) or set(probabilities) != choices or not all(finite_number(v, 0, 1) for v in probabilities.values()):
                problem = 'invalid_probabilities'
            elif abs(sum(probabilities.values()) - 1) > 0.02:
                problem = 'probabilities_do_not_sum_to_one'
            elif not finite_number(answer.get('confidence'), 0, 1):
                problem = 'invalid_distribution_confidence'
            elif kind == 'choice' and answer.get('choice') not in choices:
                problem = 'invalid_choice'
            elif kind == 'score' and not finite_number(answer.get('score'), 0, len(question['criteria']) - 1):
                problem = 'invalid_score'
        if not problem and (not isinstance(resolved, str) or not resolved):
            problem = 'missing_resolved_model'
        if problem:
            errors.append({'question_id': qid, 'code': problem})
            judgments[qid] = {'status': 'unjudged', 'type': kind}
        else:
            valid_answers[qid] = answer
            judgments[qid] = {'status': 'judged', 'type': kind, 'value': answer[kind]}
            if kind != 'noul':
                judgments[qid]['distribution_confidence'] = answer['confidence']
    unjudged = [k for k, v in judgments.items() if v['status'] == 'unjudged']
    status = 'unjudged' if not valid_answers else 'partial' if errors else 'judged'
    return {'status': status, 'protocol_version': PROTOCOL_VERSION,
            'model_requested': body['model'], 'model_resolved': resolved,
            'judgments': judgments, 'answers': valid_answers, 'unjudged_ids': unjudged, 'errors': errors}
