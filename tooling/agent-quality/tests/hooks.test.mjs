import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, writeFileSync, symlinkSync, mkdirSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';
import { fixture } from './fixture.mjs';

async function setup(overrides) {
  const api = await import('../src/hooks.mjs').catch(() => null);
  assert.ok(api, 'hook lifecycle implementation must exist');
  const f = fixture(overrides);
  const send = (hook_event_name, extra = {}) => api.handleEvent({ hook_event_name, cwd: f.root,
    session_id: 'test-session', turn_id: 'test-turn', ...extra }, f);
  const state = () => JSON.parse(readFileSync(join(f.stateDir, readdirSync(f.stateDir).find(name => name.endsWith('.json'))), 'utf8'));
  return { ...f, send, state };
}

test('unregistered projects and unsupported events are no-ops with no state writes', async () => {
  const f = await setup();
  assert.deepEqual(f.send('Stop', { cwd: f.base }), {});
  assert.deepEqual(f.send('PermissionRequest'), {});
  assert.throws(() => readdirSync(f.stateDir));
});

test('context routes use keywords and file paths without pretending skills activated', async () => {
  const f = await setup();
  const start = f.send('SessionStart');
  assert.match(start.hookSpecificOutput.additionalContext, /no real sends/);
  assert.match(start.hookSpecificOutput.additionalContext, /Next: verify/);
  const prompt = f.send('UserPromptSubmit', { prompt: '修改 API01 接口' });
  assert.match(prompt.hookSpecificOutput.additionalContext, /API01 expected/);
  assert.match(prompt.hookSpecificOutput.additionalContext, /superpowers:test-driven-development/);
  f.put('docs/one.json', { updated: true });
  const edit = f.send('PostToolUse', { tool_name: 'apply_patch', tool_input: { command: 'irrelevant payload' } });
  assert.match(edit.hookSpecificOutput.additionalContext, /API01 expected/);
  assert.equal(f.state().lastEvent, 'PostToolUse');
});

test('Stop detects changes even without tool events, persists failure, repairs and checks again', async () => {
  const f = await setup();
  f.send('SessionStart');
  assert.equal(f.send('Stop').decision, undefined);
  assert.equal(f.state().lastReport.status, 'not_run');
  f.put('docs/one.json', 'invalid secret payload');
  assert.equal(f.send('Stop').decision, 'block');
  assert.equal(f.state().lastReport.status, 'failed');
  assert.doesNotMatch(JSON.stringify(f.state()), /invalid secret payload/);
  f.put('docs/one.json', { repaired: true });
  assert.equal(f.send('Stop', { stop_hook_active: true }).decision, undefined);
  assert.equal(f.state().lastReport.status, 'passed');
  f.put('docs/one.json', 'broken again');
  assert.equal(f.send('Stop').decision, 'block');
});

test('retries are bounded across continuation turn IDs; stopping does not mark failed work passed', async () => {
  const f = await setup();
  f.send('SessionStart');
  f.put('docs/one.json', 'bad');
  assert.equal(f.send('Stop').decision, 'block');
  f.send('UserPromptSubmit', { turn_id: 'next', prompt: 'hook continuation' });
  assert.equal(f.send('Stop', { turn_id: 'next', stop_hook_active: true }).decision, 'block');
  const capped = f.send('Stop', { turn_id: 'next-2', stop_hook_active: true });
  assert.equal(capped.continue, false);
  assert.equal(capped.decision, undefined);
  assert.equal(f.state().lastReport.status, 'failed');
});

test('resume and compaction preserve baseline; sessions use independent records', async () => {
  const f = await setup();
  f.send('SessionStart');
  const before = f.state().baseline;
  f.put('docs/one.json', 'bad');
  f.send('PreCompact');
  f.send('SessionStart', { source: 'compact' });
  assert.deepEqual(f.state().baseline, before);
  assert.equal(f.send('Stop').decision, 'block');
  f.send('SessionStart', { session_id: 'other' });
  assert.equal(readdirSync(f.stateDir).filter(name => name.endsWith('.json')).length, 2);
});

test('missing baseline triggers verification; bad input/config/state never reports passed', async () => {
  const f = await setup();
  f.put('docs/one.json', 'bad');
  assert.equal(f.send('Stop').decision, 'block');
  assert.match(f.send('Stop', { session_id: '' }).stopReason, /blocked/i);
  f.put('agent-quality.json', { ...f.config, name: 'changed' });
  assert.equal(f.send('Stop').continue, false);
  f.pin();
  const name = readdirSync(f.stateDir).find(value => value.endsWith('.json'));
  writeFileSync(join(f.stateDir, name), '{}');
  assert.equal(f.send('Stop').continue, false);
});

test('state symlinks, busy locks and missing context are reported without unsafe writes', async () => {
  const f = await setup();
  f.send('SessionStart');
  const name = readdirSync(f.stateDir).find(value => value.endsWith('.json'));
  writeFileSync(join(f.stateDir, `${name}.lock`), 'busy');
  assert.equal(f.send('Stop').continue, false);
  unlinkSync(join(f.stateDir, `${name}.lock`));
  unlinkSync(join(f.stateDir, name));
  symlinkSync(join(f.root, 'docs/one.json'), join(f.stateDir, name));
  assert.equal(f.send('Stop').continue, false);
  unlinkSync(join(f.stateDir, name));
  unlinkSync(join(f.root, 'docs/context.md'));
  assert.match(f.send('SessionStart').systemMessage, /blocked/i);
  const g = await setup();
  mkdirSync(join(g.base, 'target'));
  symlinkSync(join(g.base, 'target'), g.stateDir);
  assert.equal(g.send('Stop').continue, false);
});

test('a later edit invalidates a previously passing report before Stop', async () => {
  const f = await setup();
  f.send('Stop');
  assert.equal(f.state().lastReport.status, 'passed');
  f.put('docs/one.json', { changed: true });
  f.send('PostToolUse');
  assert.equal(f.state().lastReport.status, 'not_run');
});

test('handoff and all routed source paths survive the total context budget', async () => {
  const f = await setup({ context: ['docs/context.md', 'docs/api.md'], routes: [{ keywords: ['API'], paths: [],
    context: ['docs/long1.md', 'docs/long2.md', 'docs/long3.md'], skills: [] }] });
  for (const path of ['context.md', 'api.md', 'long1.md', 'long2.md', 'long3.md']) f.put(`docs/${path}`, 'x'.repeat(4000));
  f.put('docs/handoff.md', 'HANDOFF_SENTINEL next action');
  const result = f.send('UserPromptSubmit', { prompt: 'API change' }).hookSpecificOutput.additionalContext;
  assert.match(result, /HANDOFF_SENTINEL/);
  assert.match(result, /docs\/long3.md/);
  assert.match(result, /truncated/);
  assert.ok(result.length <= 9000);
});
