from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/memory-units/scripts'))
import memory_runtime as runtime
import judge


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.vault = self.root / '任意知识文件夹'
        self.vault.mkdir()
        (self.vault / '入口.md').write_text('# Existing entry', encoding='utf-8')
        self.profile = self.root / 'profile.json'

    def test_three_devices_have_independent_writer_and_private_runtime(self):
        for name in ('DEVICE-A', 'DEVICE-B', 'DEVICE-C'):
            with self.subTest(device=name), patch.dict(os.environ, {'COMPUTERNAME': name, 'CODEX_HOME': str(self.root/name)}):
                profile = self.root/name/'profile.json'
                preview = runtime.bind(profile, self.vault, '入口.md')
                self.assertFalse(profile.exists())
                actual = runtime.bind(profile, self.vault, '入口.md', apply=True)
                self.assertEqual(actual['bindings']['writer'], name)
                self.assertTrue(Path(actual['bindings']['queue']).is_relative_to(self.root/name))
                self.assertFalse(Path(actual['bindings']['queue']).is_relative_to(self.vault))

    def test_existing_fields_and_state_survive_without_printing_private_fields(self):
        original = {'vault': str(self.vault), 'private_field': 'PRIVATE_TEST_VALUE', 'writer': 'OLD-REMOTE'}
        self.profile.write_text(json.dumps(original), encoding='utf-8')
        result = runtime.bind(self.profile, self.vault, '入口.md', apply=True)
        self.assertNotIn('PRIVATE_TEST_VALUE', json.dumps(result))
        self.assertEqual(json.loads(self.profile.read_text())['private_field'], 'PRIVATE_TEST_VALUE')

    def test_another_vault_and_escaping_entry_are_rejected(self):
        self.profile.write_text(json.dumps({'vault': str(self.root/'another')}), encoding='utf-8')
        with self.assertRaises(ValueError):
            runtime.bind(self.profile, self.vault, '入口.md', apply=True)
        self.profile.unlink()
        with self.assertRaises(ValueError):
            runtime.bind(self.profile, self.vault, '../outside.md', apply=True)

    def test_runtime_inside_knowledge_is_rejected(self):
        with self.assertRaises(ValueError):
            runtime.bind(self.profile, self.vault, '入口.md', local_state=self.vault/'runtime', apply=True)

    def test_jev_invalid_requests_fail_locally(self):
        for invalid in ({}, {'model':'jev-test','state':{},'questions':{'q':{'type':'choice','instructions':'question'}}}):
            with self.assertRaises(ValueError):
                judge.validate(invalid)
        judge.validate({'model':'jev-test','state':{},'questions':{'q':{'type':'noul','instructions':'question'}}})


if __name__ == '__main__':
    unittest.main()
