"""Native Jev contract and cache tests; no key or network required."""
from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import jev_client as c
import judge
from jev_protocol import validate_request, validate_response


BODY = {'model': 'jev-1.14.0', 'state': {'fact': 'Fixture evidence'}, 'questions': {
    'relevant': {'type': 'noul', 'instructions': 'Is this evidence relevant?'},
    'destination': {'type': 'choice', 'instructions': 'Select the destination', 'criteria': {'memory': 'Confirmed reusable', 'workspace': 'Unconfirmed', 'unknown': 'Missing fact'}},
    'rank': {'type': 'score', 'instructions': 'Rank fixture', 'criteria': ['irrelevant', 'useful', 'essential']}}}
GOOD = {'model': 'jev-1.14.0', 'answers': {
    'relevant': {'type': 'noul', 'noul': .9},
    'destination': {'type': 'choice', 'choice': 'workspace', 'confidence': .8, 'probabilities': {'memory': .1, 'workspace': .8, 'unknown': .1}},
    'rank': {'type': 'score', 'score': 1.1, 'confidence': .8, 'probabilities': {'0': .05, '1': .8, '2': .15}}}, 'usage': {'input_tokens': 100, 'output_tokens': 50}}


class Response:
    status = 200
    def __init__(self, body): self.body = body
    def read(self): return json.dumps(self.body).encode()
    def getheader(self, *args): return ''


class Connection:
    def __init__(self, response): self.response, self.calls = response, 0
    def request(self, *args, **kwargs): self.calls += 1
    def getresponse(self): return Response(self.response)


class JevTests(unittest.TestCase):
    def test_valid_all_types_and_noul_without_confidence(self):
        checked = validate_response(BODY, GOOD)
        self.assertEqual(checked['status'], 'judged')
        self.assertEqual(checked['judgments']['relevant']['value'], .9)
        self.assertNotIn('distribution_confidence', checked['judgments']['relevant'])

    def test_empty_wrong_id_and_out_of_range_are_not_judged(self):
        for result in ({'model': BODY['model'], 'answers': {}},
                       {'model': BODY['model'], 'answers': {'wrong': {'type': 'noul', 'noul': .9}}},
                       {'model': BODY['model'], 'answers': {'relevant': {'type': 'noul', 'noul': 1.7}}}):
            with self.subTest(result=result):
                checked = validate_response(BODY, result)
                self.assertEqual(checked['status'], 'unjudged')
                self.assertIn('relevant', checked['unjudged_ids'])

    def test_valid_items_survive_partial_missing_answers(self):
        result = deepcopy(GOOD)
        del result['answers']['destination']
        checked = validate_response(BODY, result)
        self.assertEqual(checked['status'], 'partial')
        self.assertEqual(checked['unjudged_ids'], ['destination'])
        self.assertIn('relevant', checked['answers'])

    def test_malformed_values_and_distributions_are_unjudged_per_item(self):
        changes = [('relevant', 'noul', float('nan')), ('relevant', 'noul', True),
                   ('destination', 'choice', 'not-an-option'), ('destination', 'confidence', -1),
                   ('rank', 'score', 4), ('rank', 'probabilities', {'0': .5, '1': .5})]
        for qid, key, value in changes:
            result = deepcopy(GOOD)
            result['answers'][qid][key] = value
            with self.subTest(qid=qid, key=key):
                checked = validate_response(BODY, result)
                self.assertIn(qid, checked['unjudged_ids'])
                self.assertNotIn(qid, checked['answers'])

    def test_unknown_extra_ids_and_missing_model_do_not_pass_whole_batch(self):
        result = deepcopy(GOOD)
        result['answers']['unknown'] = {'type': 'noul', 'noul': .8}
        self.assertEqual(validate_response(BODY, result)['status'], 'partial')
        del result['model']
        self.assertEqual(validate_response(BODY, result)['status'], 'unjudged')

    def test_invalid_requests_fail_before_network(self):
        invalids = [{}, {**BODY, 'state': None}, {**BODY, 'questions': {}},
                    {**BODY, 'questions': {'q': {'type': 'noul', 'instructions': 'Q', 'criteria': {'maybe': 'Bad'}}}},
                    {**BODY, 'questions': {'q': {'type': 'score', 'instructions': 'Q', 'criteria': ['one']}}},
                    {**BODY, 'state': {'bad': float('inf')}}]
        for body in invalids:
            with self.subTest(body=body), self.assertRaises(ValueError):
                validate_request(body)

    def client(self, directory, response=GOOD, model=None):
        client = c.JevClient(api_key='synthetic-not-a-real-key', model=model or BODY['model'], retries=0, cache_dir=directory)
        connection = Connection(response)
        client._connection = lambda **kwargs: connection
        return client, connection

    def test_validated_cache_reused_but_evidence_or_policy_change_requeries(self):
        with tempfile.TemporaryDirectory() as directory:
            client, connection = self.client(directory)
            client.ask(BODY['state'], BODY['questions'], cache_context={'policy': 'one'})
            self.assertTrue(client.ask(BODY['state'], BODY['questions'], cache_context={'policy': 'one'})['cached'])
            self.assertEqual(connection.calls, 1)
            client.ask(BODY['state'], BODY['questions'], cache_context={'policy': 'two'})
            client.ask({'fact': 'New evidence'}, BODY['questions'], cache_context={'policy': 'two'})
            self.assertEqual(connection.calls, 3)

    def test_invalid_response_never_cached_and_corrupt_cache_recovers(self):
        with tempfile.TemporaryDirectory() as directory:
            client, connection = self.client(directory, {'model': BODY['model'], 'answers': {}})
            client.ask(BODY['state'], BODY['questions'])
            self.assertFalse(list(Path(directory).glob('*.json')))
            connection.response = GOOD
            client.ask(BODY['state'], BODY['questions'])
            cache = next(Path(directory).glob('*.json'))
            cache.write_text('{broken', encoding='utf-8')
            recovered = client.ask(BODY['state'], BODY['questions'])
            self.assertEqual(connection.calls, 3)
            self.assertEqual(validate_response(BODY, recovered)['status'], 'judged')

    def test_cache_write_failure_does_not_erase_successful_judgment(self):
        with tempfile.TemporaryDirectory() as directory:
            blocked = Path(directory) / 'not-a-directory'
            blocked.write_text('fixture', encoding='utf-8')
            client, _ = self.client(blocked)
            result = client.ask(BODY['state'], BODY['questions'])
            self.assertEqual(validate_response(BODY, result)['status'], 'judged')
            self.assertIn('cache_error', result)

    def test_moving_alias_does_not_reuse_old_model_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            client, connection = self.client(directory, model='jev-latest')
            client.ask(BODY['state'], BODY['questions'])
            client.ask(BODY['state'], BODY['questions'])
            self.assertEqual(connection.calls, 2)
            self.assertFalse(list(Path(directory).glob('*.json')))

    def test_wrapper_reports_transport_failure_without_fabricated_negatives(self):
        class FakeClient:
            def __init__(self, **kwargs): pass
            def ask(self, *args, **kwargs): return {'error': 'timeout'}
        with patch.object(judge, 'JevClient', FakeClient):
            result = judge.run(BODY)
        self.assertEqual(result['status'], 'unjudged')
        self.assertEqual(set(result['unjudged_ids']), set(BODY['questions']))

    def test_missing_key_replaces_old_output_with_unjudged_result(self):
        with tempfile.TemporaryDirectory() as directory:
            request, output = Path(directory) / 'request.json', Path(directory) / 'result.json'
            request.write_text(json.dumps(BODY), encoding='utf-8')
            output.write_text(json.dumps({'status': 'judged', 'stale': True}), encoding='utf-8')
            with patch.object(judge, 'JevClient', side_effect=c.MissingKey('missing')), patch.object(sys, 'argv', ['judge.py', str(request), '--output', str(output)]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(judge.main(), 1)
            self.assertEqual(json.loads(output.read_text(encoding='utf-8'))['status'], 'unjudged')


if __name__ == '__main__':
    unittest.main()
