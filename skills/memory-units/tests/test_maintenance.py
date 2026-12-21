"""No network, no installed skill or personal notes."""
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import memory as core
import maintenance as care


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / 'notes'
        self.vault.mkdir()
        self.profile = dict(vault=str(self.vault), local_state=str(self.root / 'private'), entry='index.md')
        self.entry = self.vault / 'index.md'
        self.entry.write_text('# Entry\n', encoding='utf8')

    def put(self, path='a.md', body='Preserve the source.', **fields):
        meta = dict(type='memory', id='id-' + Path(path).stem, status='current',
                    updated='2026-01-01', scope='object:Art')
        meta.update(fields)
        f = self.vault / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('---\n' + yaml.safe_dump(meta, allow_unicode=True) +
                     '---\n# Reference\n' + body + '\n', encoding='utf8')
        return f

    def preview(self):
        return care.scopes(self.profile)['decisions']

    def test_suggestions_use_explicit_context(self):
        for i, (extra, result) in enumerate([
                ({'project': 'Atlas'}, 'project:Atlas'), ({'device': 'PC'}, 'device:PC'),
                ({'topics': ['绘画']}, 'object:绘画'), ({'topics': ['A', 'B']}, None),
                ({'project': 'A', 'device': 'PC'}, None), ({}, None)]):
            n = f'{i}.md'
            self.put(n, scope='general', **extra)
            self.assertEqual(self.preview()[n]['scope'], result)
        self.put('raw/source.md', scope='general')
        self.assertNotIn('raw/source.md', self.preview())

    def test_migration_changes_scope_only(self):
        f = self.put(scope='general', topics=['画面'], status='candidate',
                     verified_at='2026-01-01', aliases=['alias'])
        data = b'\xef\xbb\xbf' + f.read_text(encoding='utf8').replace(
            'scope: general', 'scope: general # retained').replace('\n', '\r\n').encode()
        f.write_bytes(data)
        plan = care.scopes(self.profile, self.preview())
        self.assertEqual(core.apply_plan(self.profile, plan)['status'], 'preview')
        self.assertEqual(f.read_bytes(), data)
        self.assertEqual(core.apply_plan(self.profile, plan, True)['status'], 'saved')
        self.assertEqual(f.read_bytes(), data.replace(b'scope: general', 'scope: "object:画面"'.encode()))
        self.assertEqual(self.preview(), {})
        self.assertFalse(core.check(self.profile)['warnings'])

    def test_no_global_or_unresolved_guess(self):
        self.put(scope='general')
        choices = self.preview()
        for v in (None, 'global', 'general', 'project: ', 'object:x\nstatus: current'):
            choices['a.md']['scope'] = v
            with self.assertRaises(ValueError):
                care.scopes(self.profile, choices)

    def test_stale_decisions_and_stale_apply(self):
        self.put(scope='general', device='PC')
        choices = self.preview()
        plan = care.scopes(self.profile, choices)
        f = self.put(scope='general', body='Edited elsewhere.')
        with self.assertRaises(ValueError):
            care.scopes(self.profile, choices)
        self.assertEqual(core.apply_plan(self.profile, plan, True)['status'], 'conflict')
        self.assertIn('Edited elsewhere.', f.read_text(encoding='utf8'))

    def accept(self):
        r = care.maintain(self.profile)
        self.assertTrue(care.maintain(self.profile, accept=r['token'])['accepted'])
        return r

    def test_checkpoint_independent_of_search_and_tracks_removal(self):
        f = self.put()
        self.accept()
        self.assertEqual(care.maintain(self.profile)['reviewed'], 0)
        self.put(body='A new requirement')
        core.search(self.profile, 'Reference')
        self.assertEqual(self.accept()['changed'], ['a.md'])
        f.rename(self.vault / 'renamed.md')
        self.assertEqual(care.maintain(self.profile)['removed'], ['a.md'])

    def test_due_without_edits(self):
        self.put(dynamic=True, verified_at='2026-01-01', review_after_days=2)
        with patch.object(care, 'date') as clock:
            clock.today.return_value = date(2026, 1, 2)
            self.assertFalse(self.accept()['findings'])
            clock.today.return_value = date(2026, 1, 3)
            result = care.maintain(self.profile)
            self.assertFalse(result['changed'])
            self.assertEqual(result['findings'][0]['reason'], 'verification-due')

    def test_unchanged_duplicate_peer_and_open_issues(self):
        self.put()
        self.accept()
        self.put('b.md')
        self.assertEqual(self.accept()['findings'][0]['reason'], 'duplicate-body')
        self.assertEqual(care.maintain(self.profile)['findings'][0]['paths'], ['a.md', 'b.md'])

    def test_checkpoint_conflict_or_broken_link(self):
        old = self.accept()
        self.put(body='[[missing]]')
        for token in [old['token'], care.maintain(self.profile)['token']]:
            with self.assertRaises(ValueError):
                care.maintain(self.profile, accept=token)
        self.assertEqual(care.maintain(self.profile)['changed'], ['a.md'])

    def move(self, token=None, name='a.md'):
        return care.quarantine(self.profile, name, 'keep.md', token)

    def test_reversible_duplicate_with_relative_path(self):
        f = self.put('nested/a.md')
        data = f.read_bytes()
        keep = self.put('keep.md')
        preview = self.move(name='nested/a.md')
        self.assertTrue(f.exists())
        r = self.move(preview['token'], 'nested/a.md')
        dest = Path(r['destination'])
        self.assertEqual(dest.read_bytes(), data)
        self.assertEqual(dest.parent.name, 'nested')
        self.assertTrue(dest.is_relative_to(self.root / 'private' / 'pending-delete'))
        self.assertFalse(f.exists())
        self.assertTrue(keep.is_file())
        self.assertFalse(core.check(self.profile)['errors'])

    def test_explicit_replacement_only(self):
        self.put('keep.md')
        for extra in ({}, {'status': 'superseded'}, {'superseded_by': 'id-keep'},
                      {'status': 'superseded', 'superseded_by': 'id-other'}):
            self.put(body='Earlier facts', **extra)
            with self.assertRaises(ValueError):
                self.move()
        self.put(body='Earlier facts', status='superseded', superseded_by='id-keep')
        self.assertEqual(self.move()['reason'], 'superseded')

    def test_protect_originals_and_unverified_or_wrong_keeper(self):
        self.put('keep.md')
        for name in ['raw/a.md', 'backup/a.md', 'index.md', 'AGENTS.md']:
            self.put(name)
            with self.assertRaises(ValueError):
                self.move(name=name)
            (self.vault / name).rename(self.root / (Path(name).parent.name + Path(name).name))
        self.put()
        for extra in ({'scope': 'project:Other'}, {'dynamic': True}, {'status': 'candidate'},
                      {'protected': True}, {'type': 'raw'}, {'valid_until': '2000-01-01'}):
            self.put('keep.md', **extra)
            with self.assertRaises(ValueError):
                self.move()

    def test_changed_dependency_or_file_blocks_move(self):
        f = self.put()
        self.put('keep.md')
        token = self.move()['token']
        for link in ('[[a]]', '[[id-a]]', '[see](a.md)', '[see](%61.md#notes)', 'new text'):
            self.entry.write_text(link, encoding='utf8')
            with self.assertRaises(ValueError):
                self.move(token)
        self.put(body='In progress')
        with self.assertRaises(ValueError):
            self.move(token)
        self.assertTrue(f.exists())

    def test_linked_files_rejected(self):
        f = self.put()
        self.put('keep.md')
        try:
            (self.root / 'linked').hardlink_to(f)
        except OSError:
            self.skipTest('requires hard links')
        with self.assertRaises(ValueError):
            self.move()

    def test_external_or_hidden_path_rejected(self):
        self.put('keep.md')
        for p in ['../untracked.md', '.tmp/test.md', 'keep.md', str(self.entry)]:
            with self.assertRaises(ValueError):
                self.move(name=p)

    def test_scope_only_cannot_change_body(self):
        self.put(scope='general', topics=['Art'])
        plan = care.scopes(self.profile, self.preview())
        plan['operations'][0]['after'] += 'New body'
        with self.assertRaises(ValueError):
            core.apply_plan(self.profile, plan, True)

    def test_candidate_does_not_become_active(self):
        self.put(scope='general', status='candidate', topics=['Art'])
        core.apply_plan(self.profile, care.scopes(self.profile, self.preview()), True)
        self.assertFalse(core.context(self.profile, 'Reference')['notes'])

    def test_archive_and_pending_metadata_unchanged(self):
        self.put('archive/note.md', scope='general')
        self.put('draft.md', scope='general', type='raw')
        self.assertEqual(self.preview(), {})

    def test_unresolved_legacy_scope_survives_accept(self):
        self.put(scope='general')
        self.accept()
        r = care.maintain(self.profile)
        self.assertEqual(r['findings'][0]['reason'], 'legacy_general_not_global_preference')

    def test_keeper_must_have_content(self):
        self.put(body='', status='superseded', superseded_by='id-keep')
        self.put('keep.md', body='')
        with self.assertRaises(ValueError):
            self.move()
