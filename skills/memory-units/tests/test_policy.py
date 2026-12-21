"""Regression cases for selective context, review and guarded updates. No real vault or API."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import hook
import memory as m
import recall

DAY = '2026-06-20'


def note(key, body, **extra):
    meta = dict(id=key, type='memory', status='current', scope='project:Atlas', updated=DAY)
    meta.update(extra)
    return '---\n' + yaml.safe_dump(meta, allow_unicode=True) + '---\n# Atlas ' + key + '\n' + body + '\n'


class PolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.vault = root / 'vault'
        self.vault.mkdir()
        self.profile = dict(vault=str(self.vault), entry='index.md', local_state=str(root / 'state'),
                            jev_model='jev-1.14.0')
        self.put('index.md', '# Entry\n')

    def put(self, path, text):
        f = self.vault / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding='utf8')
        return f

    def plan(self, **items):
        ops = []
        for name, text in items.items():
            file = self.vault / (name + '.md')
            before = m.fingerprint(file.read_text(encoding='utf8')) if file.exists() else None
            ops.append(dict(path=name+'.md', id=name, before_sha256=before, after=text, evidence=['Atlas']))
        return dict(operation_id='fixture', reason='test update', operations=ops)

    def test_raw_inbox_and_archived_never_in_default_request(self):
        paths = ['20_原始资料/a.md', '00_待归资料/b.md', 'archive/c.md', '10_raw/d.md', 'InBox/e.md']
        for n in paths:
            self.put(n, '# Atlas\nprivate fixture')
        self.put('scratch.md', note('s', 'private fixture', type='来源记录'))
        self.put('archived.md', note('a', 'private fixture', status='Archived'))
        self.put('archivestudy/real.md', note('real', 'Current use'))
        found, req = recall.prepare(self.profile, 'Atlas', 'next', DAY)
        self.assertEqual([x['id'] for x in found['candidates']], ['real'])
        self.assertNotIn('private fixture', json.dumps(req))
        self.assertEqual(len(m.search(self.profile, 'Atlas', include_history=True)['candidates']), 8)
        self.assertEqual(m.read(self.profile, paths[0])['withheld_reason'], 'source')

    def test_profile_folders_and_manual_access(self):
        self.put('Draft/a.md', note('a', 'word'))
        self.put('b.md', note('b', 'word', retrieval='on_demand'))
        self.profile['exclude_dirs'] = ['draft']
        self.assertEqual(len(m.search(self.profile, 'Atlas')['candidates']), 1)
        self.assertEqual(m.context(self.profile, 'Atlas')['notes'], [])
        self.assertFalse(recall.prepare(self.profile, 'Atlas', 'test', DAY)[1]['questions'])
        self.assertIn('word', m.read(self.profile, 'b')['body'])

    def test_budget_skips_hidden_sections_code_completed_and_long_lines(self):
        self.put('a.md', note('a', '## Constraints\nKeep the frame.\n## History\nold\n### Nested\nold\n'
                              '## Next steps\n- [x] done\n- [ ] check\n~~~\ndebug\n~~~\n' + 'a'*400))
        found = m.context(self.profile, 'Atlas', budget=90)['notes'][0]
        self.assertEqual({p['text'] for p in found['excerpts']}, {'Keep the frame.', '- [ ] check'})
        self.assertTrue(found['more'])
        self.assertLessEqual(sum(len(p['heading'])+len(p['text']) for p in found['excerpts']), 90)
        with self.assertRaises(ValueError):
            m.context(self.profile, 'Atlas', limit=0)

    def test_automatic_project_focus_keeps_manual_search_broad(self):
        self.put('a.md', note('a', 'Current target.'))
        self.put('b.md', note('b', 'Reference to Atlas', scope='project:Else'))
        self.put('nav.md', note('nav', 'Directory', kind='navigation'))
        self.assertEqual(len(m.search(self.profile, 'Atlas')['candidates']), 3)
        self.assertEqual([x['id'] for x in m.context(self.profile, 'Atlas')['notes']], ['a'])
        self.assertEqual([x['id'] for x in recall.prepare(self.profile, 'Atlas', 'test', DAY)[0]['candidates']], ['a'])

    def test_stale_exact_project_does_not_leak_other_project(self):
        self.put('a.md', note('a', 'Must recheck', dynamic=True))
        self.put('b.md', note('b', 'Mentioned elsewhere', scope='project:Else'))
        self.assertEqual(m.context(self.profile, 'Atlas')['notes'], [])
        with patch.object(recall, 'run', side_effect=AssertionError):
            result = recall.recall(self.profile, 'Atlas', 'test', DAY)
        self.assertEqual(result['status'], 'needs-review')
        self.assertEqual(result['review_required'][0]['path'], 'a.md')

    def test_verified_not_edited_and_due_boundary(self):
        self.put('a.md', note('a', 'Must verify', dynamic=True))
        self.put('b.md', note('b', 'Changed yesterday', verified_at='2026-06-19', dynamic=True))
        self.put('c.md', note('c', 'Earlier', verified_at='2026-06-17', review_after_days=3))
        self.put('d.md', note('d', 'Future', verified_at='2026-06-21'))
        self.put('e.md', note('e', 'Review me', review_on=DAY))
        found = m.search(self.profile, 'Atlas', as_of=DAY)
        self.assertFalse(found['candidates'])
        self.assertEqual(len(found['review_required']), 5)
        self.assertEqual(m.read(self.profile, 'b', as_of=DAY)['withheld_reason'], 'verification-due')
        with patch.object(recall, 'run', side_effect=AssertionError):
            self.assertEqual(recall.recall(self.profile, 'Atlas', 'check', DAY)['status'], 'needs-review')
        self.put('b.md', note('b', 'Confirmed', verified_at=DAY, dynamic=True))
        self.assertEqual(m.context(self.profile, 'Atlas', as_of=DAY)['notes'][0]['id'], 'b')

    def test_expired_records_are_reviewed_and_explicit_history_is_preserved(self):
        self.put('a.md', note('a', 'Old', valid_until=DAY))
        self.put('b.md', note('b', 'Archive', status='historical', valid_until=DAY))
        self.assertEqual(m.review(self.profile, as_of=DAY)['findings'], [{'path':'a.md','reason':'expired'}])
        self.assertFalse(m.search(self.profile, 'Atlas', as_of=DAY)['candidates'])

    def test_archive_in_active_page_not_used_as_model_summary(self):
        self.put('a.md', note('a', '## History\nOld text\n## Current\nActive text'))
        req = recall.prepare(self.profile, 'Atlas', 'context', DAY)[1]
        self.assertEqual(req['state']['items'][0]['summary'], 'Active text')

    def test_invalid_review_metadata_is_not_current(self):
        for field in [{'dynamic': 'false'}, {'review_after_days': True}, {'review_after_days': 0},
                      {'review_on': 'yesterday'}]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.validate_page(note('a', 'sample', **field), 'a.md')

    def test_duplicate_body_rejected_before_any_write(self):
        plan = self.plan(a=note('a', 'Same rule'), b=note('b', 'Same rule'))
        for apply in (False, True):
            with self.assertRaisesRegex(ValueError, 'same body'):
                m.apply_plan(self.profile, plan, apply)
        self.assertFalse((self.vault/'a.md').exists())
        self.put('a.md', note('a', 'Same rule'))
        with self.assertRaisesRegex(ValueError, 'same body'):
            m.apply_plan(self.profile, self.plan(b=note('b', 'Same rule')), True)

    def test_different_scopes_and_explicit_archives_allowed(self):
        plan = self.plan(a=note('a', 'Shared'), b=note('b', 'Shared', scope='project:Other'),
                         c=note('c', 'Shared', status='historical'))
        self.assertEqual(m.apply_plan(self.profile, plan, True)['status'], 'saved')

    def test_no_append_log_but_allow_replacement_and_todo(self):
        original = note('a', 'Current: version one')
        file = self.put('a.md', original)
        for text in ('## Changelog\nOld', '- 2026-06-20 changed', '## 更新日志\n新增', 'Current: version one'):
            with self.assertRaises(ValueError):
                m.apply_plan(self.profile, self.plan(a=original+'\n'+text), True)
        self.assertEqual(file.read_text(encoding='utf8'), original)
        revised = note('a', 'Current: version two\n- [ ] run acceptance')
        self.assertEqual(m.apply_plan(self.profile, self.plan(a=revised), True)['status'], 'saved')

    def test_targeted_review_and_nonblocking_stop(self):
        self.put('other.md', note('other', 'Unique text', dynamic=True))
        ev = {'hook_event_name': 'UserPromptSubmit', 'session_id': 's', 'prompt': 'store'}
        hook.run_event(self.profile, ev)
        token = hook.active(self.profile, 's')['token']
        hook.track(self.profile, token, 'pending', 'change', ['fixture'])
        res = m.apply_plan(self.profile, self.plan(a=note('a', 'Confirm version', dynamic=True)), True)
        self.assertEqual(res['review'], [{'path':'a.md','reason':'unverified'}])
        self.assertEqual(len(m.review(self.profile)['findings']), 2)
        self.assertEqual(m.review(self.profile, ['a.md'])['findings'], res['review'])
        message = hook.run_event(self.profile, {**ev, 'hook_event_name':'Stop'})
        self.assertTrue(message['continue'])
        self.assertIn('unverified', message['systemMessage'])

    def test_audit_reports_legacy_duplicate_and_history_without_writing(self):
        text = '## 历史记录\nold text'
        file = self.put('a.md', note('a', text))
        self.put('b.md', note('b', text))
        before = file.read_bytes()
        findings = m.review(self.profile, ['a.md'])['findings']
        self.assertEqual({f['reason'] for f in findings}, {'duplicate-body', 'possible-log'})
        self.assertEqual(before, file.read_bytes())

    def test_per_candidate_cache_and_invalidation(self):
        calls = []
        for key in 'ab':
            self.put(key+'.md', note(key, 'Test '+key))

        def judge(req, cache):
            calls.append([item['id'] for item in req['state']['items']])
            return {'status':'judged', 'model_resolved':req['model'],
                    'judgments':{k:{'status':'judged','value':0.7} for k in req['questions']}}
        with patch.object(recall, 'run', judge):
            def ask(task='task', model='jev-1.14.0', when=DAY):
                return recall.recall(self.profile, 'Atlas', task, when, model=model)
            self.assertEqual(ask()['jev_calls'], 1)
            self.assertEqual(ask()['cache_hits'], 2)
            self.put('a.md', note('a', 'Changed'))
            self.assertEqual(ask()['cache_hits'], 1)
            self.assertEqual(calls[-1], ['a'])
            for change in ({'task':'changed'}, {'model':'jev-1.13.0'}, {'when':'2026-06-21'},
                           {'model':'latest'}, {'model':'latest'}):
                self.assertEqual(ask(**change)['cache_hits'], 0)
            cache = Path(self.profile['local_state'])/'jev-cache/recall-recent.json'
            self.assertNotIn('Atlas', cache.read_text(encoding='utf8'))
            cache.write_text('{', encoding='utf8')
            self.assertEqual(ask()['cache_hits'], 0)

    def test_no_cache_for_failed_or_unjudged_calls(self):
        self.put('a.md', note('a', 'Current'))
        with patch.object(recall, 'run', side_effect=OSError('unavailable')) as run:
            for _ in range(2):
                result = recall.recall(self.profile, 'Atlas', 'test', DAY)
                self.assertEqual(result['status'], 'unjudged')
                self.assertEqual(len(result['unjudged_candidates']), 1)
            self.assertEqual(run.call_count, 2)


if __name__ == '__main__':
    unittest.main()
