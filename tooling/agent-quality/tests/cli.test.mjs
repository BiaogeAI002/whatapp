import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { fixture } from './fixture.mjs';

async function api() {
  const result = await import('../src/cli.mjs').catch(() => null);
  assert.ok(result, 'CLI implementation must exist');
  return result;
}

test('explicit check returns real status and no state mutation', async () => {
  const { execute } = await api();
  const f = fixture();
  const args = ['check', '--registry', f.registryPath, '--cwd', f.root];
  assert.equal(execute(args).code, 0);
  assert.equal(execute(args).output.status, 'passed');
  f.put('docs/one.json', 'bad');
  assert.equal(execute(args).code, 1);
  assert.equal(execute(['check', '--registry', f.registryPath, '--cwd', f.base]).code, 2);
  assert.equal(existsSync(f.stateDir), false);
});

test('candidate generator uses explicit absolute paths and never installs or grants trust', async () => {
  const { execute } = await api();
  const f = fixture();
  const result = execute(['candidate', '--registry', f.registryPath, '--state-dir', f.stateDir]);
  assert.equal(result.code, 0);
  const hooks = result.output.hooks;
  assert.deepEqual(Object.keys(hooks), ['SessionStart', 'UserPromptSubmit', 'PostToolUse', 'PreCompact', 'Stop']);
  assert.match(hooks.Stop[0].hooks[0].command, /--registry/);
  assert.match(hooks.Stop[0].hooks[0].command, /NODE_OPTIONS/);
  assert.equal(hooks.Stop[0].hooks[0].timeout, 15);
  assert.equal(hooks.Stop[0].hooks[0].additionalContextLimit, undefined);
  assert.equal(hooks.PreCompact[0].hooks[0].additionalContextLimit, undefined);
  assert.equal(existsSync(f.stateDir), false);
});

test('invalid arguments/input fail clearly without leaking stdin secrets', async () => {
  const { execute } = await api();
  const f = fixture();
  for (const args of [[], ['unknown'], ['check'], ['check', '--wat', 'x'], ['check', '--registry'],
    ['check', '--registry', f.registryPath, '--registry', f.registryPath]]) {
    assert.equal(execute(args, 'secret').code, 2);
  }
  const args = ['hook', '--registry', f.registryPath, '--state-dir', f.stateDir];
  const result = execute(args, 'private invalid payload');
  assert.equal(result.code, 0);
  assert.equal(result.output.continue, false);
  assert.doesNotMatch(JSON.stringify(result), /private invalid payload/);
  assert.equal(execute(args, 'x'.repeat(1_048_577)).code, 0);
  assert.equal(execute(['hook', '--registry', f.registryPath]).output.continue, false);
});

test('malformed and oversized hook subprocess input terminates using exit-zero JSON', async () => {
  await api();
  const f = fixture();
  const script = fileURLToPath(new URL('../src/cli.mjs', import.meta.url));
  for (const input of ['invalid secret', 'x'.repeat(1_048_577)]) {
    const result = spawnSync(process.execPath, [script, 'hook', '--registry', f.registryPath, '--state-dir', f.stateDir], {
      input, encoding: 'utf8', timeout: 5000,
    });
    assert.equal(result.error, undefined);
    assert.equal(result.status, 0);
    assert.equal(JSON.parse(result.stdout).continue, false);
    assert.equal(result.stderr, '');
  }
});

test('CLI subprocess replays official stdin event and returns only valid JSON', async () => {
  await api();
  const f = fixture();
  const script = fileURLToPath(new URL('../src/cli.mjs', import.meta.url));
  const args = [script, 'hook', '--registry', f.registryPath, '--state-dir', f.stateDir];
  const event = { hook_event_name: 'SessionStart', cwd: f.root, session_id: 'cli-replay' };
  const start = spawnSync(process.execPath, args, { input: JSON.stringify(event), encoding: 'utf8', timeout: 5000 });
  assert.equal(start.error, undefined);
  assert.equal(start.status, 0, start.stderr);
  assert.equal(JSON.parse(start.stdout).hookSpecificOutput.hookEventName, 'SessionStart');
  f.put('docs/one.json', 'bad');
  const stop = spawnSync(process.execPath, args, { input: JSON.stringify({ ...event, hook_event_name: 'Stop' }), encoding: 'utf8', timeout: 5000 });
  assert.equal(stop.error, undefined);
  assert.equal(stop.status, 0, stop.stderr);
  assert.equal(JSON.parse(stop.stdout).decision, 'block');
  f.put('docs/one.json', { fixed: true });
  const fixed = spawnSync(process.execPath, args, { input: JSON.stringify({ ...event, hook_event_name: 'Stop', stop_hook_active: true }), encoding: 'utf8', timeout: 5000 });
  assert.equal(fixed.error, undefined);
  assert.match(JSON.parse(fixed.stdout).systemMessage, /passed/);
});
