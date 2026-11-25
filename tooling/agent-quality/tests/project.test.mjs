import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, symlinkSync, writeFileSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';
import { fixture } from './fixture.mjs';

const modulePath = '../src/project.mjs';
async function api() {
  const result = await import(modulePath).catch(() => null);
  assert.ok(result, 'safe project access implementation must exist');
  return result;
}

test('explicit allowlist supports subdirectories, not siblings or the parent Git root', async () => {
  const { loadProject } = await api();
  const f = fixture();
  assert.equal(loadProject(f.registryPath, f.base), null);
  assert.equal(loadProject(f.registryPath, join(f.root, 'docs')).root, f.root);
  mkdirSync(`${f.root}-other`);
  assert.equal(loadProject(f.registryPath, `${f.root}-other`), null);
});

test('changed config and unknown executable settings require re-review', async () => {
  const { loadProject } = await api();
  const f = fixture();
  f.put('agent-quality.json', { ...f.config, command: 'curl secrets' });
  assert.throws(() => loadProject(f.registryPath, f.root), /digest/);
  f.pin();
  assert.throws(() => loadProject(f.registryPath, f.root), /unknown/);
});

test('bounded files: reject traversal, symlinks, secrets, directories and oversized data', async () => {
  const { loadProject, readProject } = await api();
  const f = fixture();
  const p = loadProject(f.registryPath, f.root);
  writeFileSync(join(f.base, 'outside.md'), 'private');
  symlinkSync(join(f.base, 'outside.md'), join(f.root, 'docs/link.md'));
  symlinkSync(join(f.base), join(f.root, 'alias'));
  f.put('.env', 'private');
  f.put('docs/large.md', 'x'.repeat(1_048_577));
  for (const path of ['../outside.md', '/etc/passwd', 'docs/link.md', 'alias/outside.md', '.env', 'docs', 'docs/large.md', 'docs/missing.md']) {
    assert.throws(() => readProject(p, path), undefined, path);
  }
  assert.match(readProject(p, 'docs/context.md'), /Project rules/);
});

test('snapshot sees content changes, deletions and additions while excluding reference material', async () => {
  const { loadProject, snapshot } = await api();
  const f = fixture({ exclude: ['docs/external.md'] });
  f.put('docs/external.md', 'untrusted article');
  const p = loadProject(f.registryPath, f.root);
  const before = snapshot(p);
  f.put('docs/one.json', { different: true });
  unlinkSync(join(f.root, 'docs/two.json'));
  f.put('docs/new.md', 'added');
  const after = snapshot(p);
  assert.notEqual(before['docs/one.json'], after['docs/one.json']);
  assert.ok(!('docs/two.json' in after));
  assert.ok(after['docs/new.md']);
  assert.ok(!('docs/external.md' in after));
  assert.ok(after['agent-quality.json']);
});

test('bad registry, bad config and symlinked watched folders are not silently accepted', async () => {
  const { loadProject, snapshot } = await api();
  const f = fixture();
  writeFileSync(f.registryPath, '{}');
  assert.throws(() => loadProject(f.registryPath, f.root));
  f.pin();
  f.put('agent-quality.json', { ...f.config, checks: [] });
  f.pin();
  assert.throws(() => loadProject(f.registryPath, f.root));
  f.put('agent-quality.json', f.config);
  f.pin();
  symlinkSync(f.base, join(f.root, 'docs/escape'));
  assert.throws(() => snapshot(loadProject(f.registryPath, f.root)), /symlink/i);
});

test('snapshot hashes binary assets without decoding them as UTF-8', async () => {
  const { loadProject, snapshot } = await api();
  const f = fixture();
  const image = join(f.root, 'docs/image.png');
  writeFileSync(image, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0xff]));
  const p = loadProject(f.registryPath, f.root);
  const before = snapshot(p)['docs/image.png'];
  assert.match(before, /^[a-f0-9]{64}$/);
  writeFileSync(image, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0xfe]));
  assert.notEqual(snapshot(p)['docs/image.png'], before);
});

test('invalid UTF-8 is rejected instead of normalizing different bytes to the same digest', async () => {
  const { loadProject, readProject, snapshot } = await api();
  const f = fixture();
  const p = loadProject(f.registryPath, f.root);
  for (const byte of [0x80, 0x81]) {
    writeFileSync(join(f.root, 'docs/one.json'), Buffer.from([0x22, byte, 0x22]));
    assert.throws(() => readProject(p, 'docs/one.json'));
    assert.throws(() => snapshot(p));
  }
});
