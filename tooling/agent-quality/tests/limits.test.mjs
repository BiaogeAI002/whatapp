import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, symlinkSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fixture } from './fixture.mjs';
import { loadProject, snapshot, readProject } from '../src/project.mjs';
import { handleEvent } from '../src/hooks.mjs';

test('registry rejects ambiguous roots and paths through symlinks', () => {
  const f = fixture();
  const registry = JSON.parse(readFileSync(f.registryPath));
  registry.projects.push(registry.projects[0]);
  writeFileSync(f.registryPath, JSON.stringify(registry));
  assert.throws(() => loadProject(f.registryPath, f.root), /Overlapping/);
  f.pin();
  symlinkSync(f.root, join(f.base, 'alias'));
  assert.equal(loadProject(f.registryPath, join(f.base, 'alias')).root, f.root);
  symlinkSync(f.registryPath, join(f.base, 'registry-link.json'));
  assert.throws(() => loadProject(join(f.base, 'registry-link.json'), f.root), /Symlink/);
});

test('snapshot entry and byte limits prevent unbounded work', () => {
  const f = fixture();
  for (let index = 0; index < 1501; index++) f.put(`docs/${index}.md`, 'x');
  assert.throws(() => snapshot(loadProject(f.registryPath, f.root)), /limit/);
  const g = fixture();
  for (let index = 0; index < 17; index++) g.put(`docs/${index}.md`, 'x'.repeat(1_048_576));
  assert.throws(() => snapshot(loadProject(g.registryPath, g.root)), /limit/);
});

test('config rejects duplicate check IDs, executable options and invalid route data', () => {
  const f = fixture();
  for (const change of [
    { checks: [{ id: 'x', type: 'exec', path: 'docs/api.md' }] },
    { checks: [...f.config.checks, ...f.config.checks] },
    { routes: [{ ...f.config.routes[0], skills: ['bad skill;'] }] },
    { routes: 'invalid' }, { watch: ['../parent'] }, { context: [] }, { name: 'bad name' },
  ]) {
    f.put('agent-quality.json', { ...f.config, ...change });
    f.pin();
    assert.throws(() => loadProject(f.registryPath, f.root));
  }
});

test('hard snapshot exclusions avoid reading reference article content', () => {
  const f = fixture({ exclude: ['docs/article.md'] });
  symlinkSync('/etc/passwd', join(f.root, 'docs/article.md'));
  const p = loadProject(f.registryPath, f.root);
  assert.ok(!('docs/article.md' in snapshot(p)));
  assert.throws(() => readProject(p, 'docs/article.md'));
});

test('context size is bounded and state cannot live inside the project', () => {
  const f = fixture();
  f.put('docs/context.md', 'x'.repeat(20_000));
  const event = { hook_event_name: 'SessionStart', session_id: 'large', cwd: f.root };
  const result = handleEvent(event, f);
  assert.ok(result.hookSpecificOutput.additionalContext.length <= 9000);
  mkdirSync(join(f.root, 'state'));
  assert.match(handleEvent(event, { ...f, stateDir: join(f.root, 'state') }).systemMessage, /blocked/);
});

test('an explicitly missing check source cannot produce a passing report', () => {
  const f = fixture({ checks: [{ id: 'missing', type: 'json', path: 'docs/absent.json' }] });
  const result = handleEvent({ hook_event_name: 'Stop', session_id: 'missing', cwd: f.root }, f);
  assert.equal(result.decision, 'block');
});
