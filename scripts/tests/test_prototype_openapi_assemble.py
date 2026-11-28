"""Exercise the offline prototype via its public CLI, not production consumers."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'prototype_openapi_assemble.py'


class AssembleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = {'base': 'base.json', 'paths': ['p.json'], 'schemas': ['s.json']}
        self.put('manifest.json', self.manifest)
        self.put('base.json', {'paths': {}, 'components': {'schemas': {}}})
        self.put('p.json', {'/health': {'get': {}}})
        self.put('s.json', {'Error': {'type': 'string'}})

    def put(self, name, obj):
        (self.root / name).write_text(json.dumps(obj), encoding='utf-8')

    def cli(self):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.root)], capture_output=True,
                              text=True, check=False)

    def reject(self, diagnostic):
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn(diagnostic, result.stderr)

    def test_determinism_and_semantics(self):
        first, second = self.cli(), self.cli()
        for run in [first, second]:
            self.assertEqual(run.returncode, 0, run.stderr)
        a, b = Path(first.stdout.strip()), Path(second.stdout.strip())
        self.assertNotEqual(a, b)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertEqual(json.loads(a.read_bytes()), {
            'paths': {'/health': {'get': {}}},
            'components': {'schemas': {'Error': {'type': 'string'}}},
        })

    def test_shard_and_schema_key_order_do_not_change_bundle_bytes(self):
        variants = [
            ('forward', ['a.json', 'b.json'],
             '{"Message":{"type":"string","minLength":1},"Count":{"type":"integer"}}'),
            ('reverse', ['b.json', 'a.json'],
             '{"Count":{"type":"integer"},"Message":{"minLength":1,"type":"string"}}'),
        ]
        outputs = []
        for name, shards, schema_json in variants:
            root = self.root / name
            root.mkdir()
            manifest = {'base': 'base.json', 'paths': shards, 'schemas': ['s.json']}
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            (root / 'base.json').write_bytes((self.root / 'base.json').read_bytes())
            (root / 'a.json').write_text('{"/health":{"get":{}}}', encoding='utf-8')
            (root / 'b.json').write_text('{"/events":{"post":{}}}', encoding='utf-8')
            (root / 's.json').write_text(schema_json, encoding='utf-8')

            run = subprocess.run([sys.executable, str(SCRIPT), str(root)],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stderr)
            outputs.append(Path(run.stdout.strip()))

        first, second = outputs
        self.assertNotEqual(first, second)
        bundle = first.read_bytes()
        self.assertEqual(bundle, second.read_bytes())
        self.assertEqual(json.loads(bundle), {
            'paths': {'/health': {'get': {}}, '/events': {'post': {}}},
            'components': {'schemas': {'Message': {'type': 'string', 'minLength': 1},
                                       'Count': {'type': 'integer'}}},
        })

    def test_missing(self):
        self.manifest['paths'] = ['absent.json']
        self.put('manifest.json', self.manifest)
        self.reject('not a regular file')

    def test_malformed(self):
        (self.root / 's.json').write_text('{')
        self.reject('Expecting')

    def test_duplicate_key(self):
        (self.root / 'p.json').write_text('{"/x":1,"/x":2}')
        self.reject('duplicate key')

    def test_duplicate_across_files(self):
        self.put('p2.json', {'/health': {}})
        self.manifest['paths'].append('p2.json')
        self.put('manifest.json', self.manifest)
        self.reject('duplicate paths definition')

    def test_traversal(self):
        self.manifest['schemas'] = ['../outside.json']
        self.put('manifest.json', self.manifest)
        self.reject('outside input')

    def test_symlink(self):
        (self.root / 'link.json').symlink_to(SCRIPT)
        self.manifest['schemas'] = ['link.json']
        self.put('manifest.json', self.manifest)
        self.reject('symlink')

    def test_nested_external_reference(self):
        self.put('s.json', {'Error': {'allOf': [{'$ref': 'remote.json#/Error'}]}})
        self.reject('external reference')
