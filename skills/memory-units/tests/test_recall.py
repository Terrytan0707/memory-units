"""Recall orchestration tests, separate from live model quality measurements."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import memory
import recall


class RecallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'vault').mkdir()
        self.profile = {'vault': str(root / 'vault'), 'entry': 'index.md', 'local_state': str(root / 'private'), 'jev_model': 'jev-test'}
        for path, body in [('index.md', '# Entry'), ('Hook.md', '# Hook 接入\n\n现行记忆元接入方法，按需要读取。'), ('other.md', '# 其他\n\n记忆元研究现场，尚未采用。')]:
            (root / 'vault' / path).write_text(body, encoding='utf-8')

    def test_no_record_needs_no_jev_call(self):
        with patch.object(recall, 'run', side_effect=AssertionError('No API needed')):
            result = recall.recall(self.profile, 'absentuniqueresource', 'Find resource', '2026-12-03')
        self.assertEqual(result['status'], 'missing-record')
        self.assertEqual(result['jev_calls'], 0)

    def test_prepare_preserves_scope_identity_and_unchanged_evidence_cache_identity(self):
        first, request = recall.prepare(self.profile, 'Hook', '接入Hook', '2026-12-03')
        self.assertTrue(first['candidates'])
        self.assertEqual(len(request['questions']), len(first['candidates']))
        _, again = recall.prepare(self.profile, 'Hook', '接入Hook', '2026-12-03')
        self.assertEqual(request, again)
        _, another = recall.prepare(self.profile, 'Hook', '解释Hook概念', '2026-12-03')
        self.assertNotEqual(request['decision_context']['task_sha256'], another['decision_context']['task_sha256'])

    def test_partial_answers_preserve_unjudged_candidates_and_no_probability_filter(self):
        def fake_run(body, cache):
            judgments = {k: {'status': 'judged', 'value': .01} for k in body['questions']}
            first = next(iter(judgments))
            judgments[first] = {'status': 'unjudged'}
            return {'status': 'partial', 'judgments': judgments}
        with patch.object(recall, 'run', fake_run):
            result = recall.recall(self.profile, '记忆元', '当前需要什么', '2026-12-03')
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(len(result['unjudged_candidates']), 1)
        self.assertTrue(result['ranked'])
        self.assertEqual(result['ranked'][0]['relevance_probability'], .01)


if __name__ == '__main__':
    unittest.main()
