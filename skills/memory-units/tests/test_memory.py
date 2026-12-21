"""Offline behavioral tests. All knowledge and host events are synthetic fixtures."""
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import memory as m
import memory_runtime as runtime
spec = importlib.util.spec_from_file_location('portable_hook_tests', SCRIPTS / 'hook.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def page(identity, title, body='', **meta):
    fields = {'id': identity, 'type': '记忆元', 'scope': 'general', 'status': '现行', 'updated': '2026-12-03', **meta}
    import yaml
    return '---\n' + yaml.safe_dump(fields, allow_unicode=True, sort_keys=False) + '---\n# ' + title + '\n\n' + body + '\n'


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='memory-units-independent-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / '任意用户 空间' / '知识'
        self.vault.mkdir(parents=True)
        self.profile = {'vault': str(self.vault), 'local_state': str(self.root / 'private'), 'entry': 'start here.md', 'workspace': str(self.root / 'shared work')}
        self.write('start here.md', '# Arbitrary entry\n')

    def write(self, path, text):
        p = self.vault / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def op(self, path, after, before=None, identity=None):
        return {'path': path, 'id': identity or m.parse_page(after)[0].get('id'), 'before_sha256': m.fingerprint(before) if before is not None else None, 'after': after, 'evidence': [next(l for l in after.splitlines() if l.startswith('# '))]}

    def plan(self, *operations, opid='stable-test-1'):
        return {'operation_id': opid, 'reason': 'Confirmed fixture knowledge', 'operations': list(operations)}

    def fixture(self):
        self.write('接入说明.md', page('mem-hook', 'AI知识库自动回写接入说明', '新设备接入记忆元与 Hook，先核对实际入口。', on_demand=True, aliases=['接入说明']))
        self.write('C4D.md', page('mem-c4d', 'Cinema 4D', '对象软件。\n## 关联\n- 依赖条件 [[安装条件]]', aliases=['C4D']))
        self.write('安装条件.md', page('mem-install', '安装条件', '实际版本未知，先核对版本。', scope='object:C4D'))
        self.write('项目甲.md', page('mem-a', '项目甲规则', '仅本项目生效', scope='project:甲'))
        self.write('项目乙.md', page('mem-b', '项目甲规则对照', '仅乙项目生效', scope='project:乙'))
        self.write('当前入口.md', page('mem-current', 'currentendpoint', '当前可用', valid_from='2026-11-01'))
        self.write('旧入口.md', page('mem-old', 'currentendpoint', '历史入口', status='已替代', valid_until='2026-11-01'))

    def test_natural_query_alias_on_demand_and_relation_scenarios(self):
        self.fixture()
        cases = json.loads(Path(__file__).with_name('scenarios.json').read_text(encoding='utf-8'))
        for case in cases:
            with self.subTest(task=case['task']):
                output = m.search(self.profile, case['task'], scope=case.get('scope'), as_of=case['as_of'])
                ids = {p['id'] for p in output['candidates']}
                # Relation case: add actual outgoing targets rather than inventing context.
                if case['expected_action'] == 'follow_needed_relation':
                    for candidate in output['candidates']:
                        record = m.read(self.profile, candidate['path'])
                        for relation in record['relations']:
                            for target in relation['resolved']:
                                ids.add(m.read(self.profile, target)['id'])
                self.assertTrue(set(case['expected_memory_ids']) <= ids)
                self.assertTrue(set(case.get('excluded_ids', [] )).isdisjoint(ids))
                if not case['expected_memory_ids']:
                    self.assertFalse(ids)
        self.assertEqual(m.search(self.profile, 'C4D')['candidates'][0]['id'], 'mem-c4d')

    def test_relation_backlink_and_section_preserves_conditions_and_subtree(self):
        self.write('对象.md', page('mem-object', '对象', '## 方法\n正文\n### 子步骤\n必要步骤\n## 适用条件\n限定版本\n## 来源\n用户实际确认\n## 关联\n- 依赖条件 [[条件]]'))
        self.write('条件.md', page('mem-cond', '条件', '仅本版本。'))
        output = m.read(self.profile, 'mem-object', '方法')
        for fragment in ('必要步骤', '限定版本', '用户实际确认'):
            self.assertIn(fragment, output['body'])
        self.assertEqual(m.read(self.profile, 'mem-cond')['backlinks'][0]['relation'], '依赖条件')

    def test_external_edit_same_mtime_rename_and_deleted_index_rebuild(self):
        self.write('note.md', page('mem-rebuild', 'Original'))
        self.assertEqual(m.read(self.profile, 'mem-rebuild')['meta']['id'], 'mem-rebuild')
        stamp = (self.vault / 'note.md').stat().st_mtime_ns
        self.write('note.md', page('mem-rebuild', 'Changed'))
        os.utime(self.vault / 'note.md', ns=(stamp, stamp))
        self.assertEqual(m.search(self.profile, 'Changed')['candidates'][0]['id'], 'mem-rebuild')
        (self.vault / 'note.md').rename(self.vault / 'renamed.md')
        (Path(self.profile['local_state']) / 'index.json').unlink()
        self.assertEqual(m.read(self.profile, 'mem-rebuild')['path'], 'renamed.md')

    def test_temporal_history_is_not_current_and_can_be_recalled(self):
        self.fixture()
        self.assertNotIn('mem-old', {x['id'] for x in m.search(self.profile, 'currentendpoint', as_of='2026-12-03')['candidates']})
        self.assertIn('mem-old', {x['id'] for x in m.search(self.profile, 'currentendpoint', include_history=True)['candidates']})
        self.assertEqual(m.read(self.profile, 'mem-old')['withheld_reason'], 'lifecycle:已替代')

    def test_preview_save_readback_repeated_operation_and_later_edit(self):
        after = page('mem-new', 'Confirmed fixture', 'Saved fact')
        plan = self.plan(self.op('fact.md', after))
        self.assertEqual(m.apply_plan(self.profile, plan)['status'], 'preview')
        self.assertFalse((self.vault / 'fact.md').exists())
        first = m.apply_plan(self.profile, plan, True)
        self.assertEqual(first['status'], 'saved')
        edited = after + '\nLater valid addition\n'
        self.write('fact.md', edited)
        again = m.apply_plan(self.profile, plan, True)
        self.assertEqual(again['status'], 'saved')
        self.assertFalse(again['replayed'])
        self.assertFalse(again['current_readback'][0]['exact'])
        self.assertTrue(again['current_readback'][0]['evidence_present'])
        self.assertEqual((self.vault / 'fact.md').read_text(encoding='utf-8'), edited)
        self.write('fact.md', page('mem-new', 'Replaced later', 'New current fact'))
        self.assertFalse(m.apply_plan(self.profile, plan, True)['current_readback'][0]['evidence_present'])

    def test_partial_success_resumes_without_replaying_completed_page(self):
        one, two = page('mem-one', 'One'), page('mem-two', 'Two')
        plan = self.plan(self.op('one.md', one), self.op('two.md', two))
        actual_atomic = m.atomic_text
        def failing(path, text):
            if Path(path).name == 'two.md':
                raise OSError('Fixture disk failure')
            return actual_atomic(path, text)
        with patch.object(m, 'atomic_text', failing):
            first = m.apply_plan(self.profile, plan, True)
        self.assertEqual(first['status'], 'partial')
        self.write('one.md', one + '\nLater legitimate fact\n')
        final = m.apply_plan(self.profile, plan, True)
        self.assertEqual(final['status'], 'saved')
        self.assertIn('Later legitimate fact', (self.vault / 'one.md').read_text(encoding='utf-8'))

    def test_stale_mirror_conflicts_but_other_page_can_finish(self):
        old = page('mem-one', 'One', 'Old fact')
        self.write('one.md', old + 'External update\n')
        plan = self.plan(self.op('two.md', page('mem-two', 'Two')), self.op('one.md', page('mem-one', 'One', 'Proposed'), old))
        result = m.apply_plan(self.profile, plan, True)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['pages'][1]['status'], 'conflict')
        self.assertIn('External update', (self.vault / 'one.md').read_text(encoding='utf-8'))

    def test_same_operation_id_cannot_mean_another_change(self):
        plan = self.plan(self.op('fact.md', page('mem-new', 'Fact')))
        m.apply_plan(self.profile, plan, True)
        different = deepcopy(plan)
        different['reason'] = 'Different logical operation'
        with self.assertRaises(ValueError):
            m.apply_plan(self.profile, different, True)

    def test_duplicate_ids_path_escape_broken_reference_and_identity_change_rejected(self):
        self.write('known.md', page('mem-known', 'Known'))
        for op in (self.op('../escape.md', page('mem-escape', 'Escape')),
                   self.op('.private/hide.md', page('mem-hide', 'Hidden')),
                   self.op('new.md', page('mem-known', 'Duplicate')),
                   self.op('new.md', page('mem-new', 'Broken', '[[MissingTarget]]')),
                   self.op('known.md', page('mem-changed', 'Changed ID'), (self.vault / 'known.md').read_text(encoding='utf-8'))):
            with self.subTest(path=op['path']), self.assertRaises(ValueError):
                m.apply_plan(self.profile, self.plan(op), True)

    def test_batch_forward_references_are_validated_together(self):
        a = page('mem-a', 'A', '## 关联\n- 依据 [[b]]')
        b = page('mem-b', 'B', 'Source fixture')
        result = m.apply_plan(self.profile, self.plan(self.op('a.md', a), self.op('b.md', b)), True)
        self.assertEqual(result['status'], 'saved')
        self.assertEqual(m.check(self.profile)['status'], 'ok')

    def test_wiki_heading_and_block_links_validate_against_actual_body(self):
        self.write('target.md', page('mem-target', 'Actual title', '## 版本条件\n适用版本。\n实际证据 ^proof-1\n'))
        self.write('valid.md', '# Links\n[[target#版本条件]]\n[[target#^proof-1]]\n')
        self.assertEqual(m.check(self.profile)['status'], 'ok')
        self.write('bad.md', '# Bad\n[[target#不存在章节]]\n')
        self.assertIn('broken_anchor', {e['reason'] for e in m.check(self.profile)['errors']})
        with self.assertRaises(ValueError):
            m.apply_plan(self.profile, self.plan(self.op('new.md', page('mem-new', 'New', '[[target#WrongHeading]]'))), True)

    def test_batch_new_title_resolution_and_fenced_headings(self):
        a = page('mem-a', 'A', '[[Actual B#条件]]')
        b = page('mem-b', 'Actual B', '## 条件\n有用条件\n```markdown\n## 演示标题\n```')
        self.assertEqual(m.apply_plan(self.profile, self.plan(self.op('a.md', a), self.op('b-file.md', b)), True)['status'], 'saved')
        self.assertFalse(m.has_anchor(b, '演示标题'))

    def test_duplicate_yaml_and_unsafe_yaml_rejected_and_code_links_ignored(self):
        for body in ('---\nid: one\nid: two\n---\n# T', '---\nvalue: !!python/object/apply:os.system [echo unsafe]\n---\n# T'):
            with self.assertRaises(ValueError):
                m.parse_page(body)
        self.write('example.md', '# Example\n```markdown\n[[NotRealLink]]\n```\n')
        self.assertEqual(m.check(self.profile)['errors'], [])

    def test_table_escaped_alias_is_a_valid_link(self):
        self.write('target.md', page('mem-target', 'Target'))
        self.write('table.md', '# Table\n| Link |\n| --- |\n| [[target\\|可读别名]] |\n')
        self.assertEqual(m.check(self.profile)['errors'], [])

    def test_legacy_on_demand_flag_remains_searchable_and_reported(self):
        self.write('legacy.md', page('mem-legacy', 'LegacyHook', retrieval='on_demand'))
        result = m.search(self.profile, 'LegacyHook')
        self.assertTrue(result['candidates'][0]['on_demand'])

    def test_corrupt_index_is_rebuilt(self):
        self.write('target.md', page('mem-target', 'Target'))
        m.refresh(self.profile)
        m.save_json(Path(self.profile['local_state']) / 'index.json', {'version': m.INDEX_VERSION, 'vault': str(self.vault), 'pages': ['broken']})
        self.assertEqual(m.read(self.profile, 'mem-target')['status'], 'read')

    def test_ambiguous_alias_is_not_guessed(self):
        self.write('a.md', page('mem-a', 'A', aliases=['same']))
        self.write('b.md', page('mem-b', 'B', aliases=['same']))
        self.assertEqual(m.read(self.profile, 'same')['status'], 'ambiguous')

    def test_new_empty_folder_custom_entry_and_existing_folder_no_templates(self):
        empty = self.root / 'fresh folder'
        config = self.root / 'fresh-config.json'
        result = m.initialize(config, empty, 'entry with space.md', self.root / 'work', apply=True)
        profile = m.load_json(config)
        self.assertTrue((empty / 'entry with space.md').is_file())
        self.assertEqual(m.check(profile)['status'], 'ok')
        self.assertEqual(len(result['created']), 3)
        with self.assertRaises(ValueError):
            m.initialize(self.root / 'other.json', self.vault, 'missing.md', apply=True)
        self.assertFalse((self.vault / 'AGENTS.md').exists())

    def test_binding_preserves_custom_state_disabled_and_arbitrary_entry(self):
        config = self.root / 'binding.json'
        private = self.root / 'original-private'
        old = {**self.profile, 'enabled': False, 'local_state': str(private), 'private_data': 'not-for-output'}
        m.save_json(config, old)
        result = runtime.bind(config, apply=True)
        data = m.load_json(config)
        self.assertFalse(data['enabled'])
        self.assertEqual(data['entry'], 'start here.md')
        self.assertEqual(data['local_state'], str(private))
        self.assertNotIn('not-for-output', json.dumps(result))
        with self.assertRaises(ValueError):
            runtime.bind(config, local_state=self.root / 'different-private', apply=True)

    def test_state_cannot_be_in_synced_knowledge_or_workspace(self):
        for place in (self.vault / 'cache', self.root / 'shared work/cache'):
            with self.assertRaises(ValueError):
                m.validate_profile({**self.profile, 'local_state': str(place)})

    def test_simple_task_stop_and_subagent_do_not_consume_parent_state(self):
        event = {'hook_event_name': 'UserPromptSubmit', 'session_id': 'actual-shaped-synthetic', 'turn_id': 'one', 'prompt': '2+2?'}
        start = h.run_event(self.profile, event)
        state = h.active(self.profile, event['session_id'])
        self.assertEqual(h.run_event(self.profile, {**event, 'hook_event_name': 'Stop'}), {'continue': True})
        h.track(self.profile, state['token'], 'pending', 'Confirmed durable candidate')
        child = h.run_event(self.profile, {**event, 'hook_event_name': 'SubagentStart', 'agent_id': 'child'})
        self.assertNotIn(state['token'], json.dumps(child))
        self.assertEqual(h.run_event(self.profile, {**event, 'hook_event_name': 'Stop', 'subagent_id': 'child'}), {'continue': True})
        self.assertEqual(h.active(self.profile, event['session_id'])['disposition'], 'pending')
        self.assertEqual(h.run_event(self.profile, {**event, 'hook_event_name': 'Stop'})['decision'], 'block')
        self.assertTrue(h.run_event(self.profile, {**event, 'hook_event_name': 'Stop'})['continue'])
        self.assertLess(len(start['hookSpecificOutput']['additionalContext']), 700)

    def test_loaded_entry_pointer_reused_and_old_token_invalidated(self):
        event = {'hook_event_name': 'UserPromptSubmit', 'session_id': 'synthetic', 'prompt': 'Task'}
        first = h.run_event(self.profile, event)
        old = h.active(self.profile, 'synthetic')['token']
        second = h.run_event(self.profile, event)
        self.assertIn('start here.md', first['hookSpecificOutput']['additionalContext'])
        self.assertNotIn('start here.md', second['hookSpecificOutput']['additionalContext'])
        with self.assertRaises(ValueError):
            h.track(self.profile, old, 'pending', 'Cannot reuse previous token')

    def test_only_real_pending_operation_needs_stop_work(self):
        event = {'hook_event_name': 'UserPromptSubmit', 'session_id': 'synthetic-operation'}
        h.run_event(self.profile, event)
        token = h.active(self.profile, event['session_id'])['token']
        h.track(self.profile, token, 'pending', 'Save fixture', ['test-op'])
        self.assertEqual(h.run_event(self.profile, {**event, 'hook_event_name': 'Stop'})['decision'], 'block')
        m.apply_plan(self.profile, self.plan(self.op('fact.md', page('mem-fact', 'Actual fixture')), opid='test-op'), True)
        self.assertTrue(h.run_event(self.profile, {**event, 'hook_event_name': 'Stop'})['continue'])


if __name__ == '__main__':
    unittest.main()
