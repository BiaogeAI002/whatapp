import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture } from './fixture.mjs';

async function api() {
  const result = await Promise.all([import('../src/project.mjs'), import('../src/checks.mjs')]).catch(() => null);
  assert.ok(result, 'built-in check implementation must exist');
  return { ...result[0], ...result[1] };
}

test('JSON checking returns failure, not a pass or leaked file contents', async () => {
  const { loadProject, runChecks } = await api();
  const f = fixture();
  const p = loadProject(f.registryPath, f.root);
  assert.equal(runChecks(p)[0].status, 'passed');
  f.put('docs/one.json', 'sensitive-invalid-json');
  const result = runChecks(p);
  assert.equal(result[0].status, 'failed');
  assert.doesNotMatch(JSON.stringify(result), /sensitive-invalid-json/);
});

test('JSON parity catches contract drift; keys are unordered and arrays ordered', async () => {
  const { loadProject, runChecks } = await api();
  const f = fixture({ checks: [{ id: 'parity', type: 'json-equal', left: 'docs/one.json', right: 'docs/two.json' }] });
  const p = loadProject(f.registryPath, f.root);
  assert.equal(runChecks(p)[0].status, 'passed');
  f.put('docs/two.json', { status: ['done', 'queued'] });
  assert.equal(runChecks(p)[0].status, 'failed');
  f.put('docs/one.json', { a: 1, b: null });
  f.put('docs/two.json', { b: null, a: 1 });
  assert.equal(runChecks(p)[0].status, 'passed');
});

test('traceability verifies references, unique requirements and combined dependency cycles', async () => {
  const { loadProject, runChecks } = await api();
  const f = fixture({ checks: [{ id: 'trace', type: 'traceability', path: 'docs/trace.json' }] });
  const trace = { documents: Object.fromEntries(['api', 'walkthroughs', 'acceptance', 'flows', 'states', 'data', 'tasks', 'decisions'].map(key => [key, 'api.md'])),
    features: [{ id: 'F01', requirements: ['F01.01'], api: ['API01'], acceptance: ['AC01.01'],
      flows: ['WF01'], states: ['SM01'], models: ['messages'], tasks: ['T01'], decisions: ['DEC01'] }],
    task_dependencies: { T01: [], T02: ['T01'] }, conditional_release_dependencies: {} };
  f.put('docs/api.md', 'API01 AC01.01 F01.01 WF01 SM01 messages T01 DEC01');
  f.put('docs/trace.json', trace);
  const p = loadProject(f.registryPath, f.root);
  assert.equal(runChecks(p)[0].status, 'passed');
  f.put('docs/api.md', 'API010 AC01.01 F01.01');
  assert.equal(runChecks(p)[0].status, 'failed');
  f.put('docs/api.md', 'API01 AC01.01 F01.01 WF01 SM01 messages T01 DEC01');
  trace.features.push(trace.features[0]);
  f.put('docs/trace.json', trace);
  assert.equal(runChecks(p)[0].status, 'failed');
  trace.features.pop();
  trace.conditional_release_dependencies.T01 = ['T02'];
  f.put('docs/trace.json', trace);
  assert.equal(runChecks(p)[0].status, 'failed');
});

test('traceability document inputs are snapshotted even outside configured watch paths', async () => {
  const { loadProject, snapshot } = await api();
  const f = fixture({ watch: ['docs/trace.json'], checks: [{ id: 'trace', type: 'traceability', path: 'docs/trace.json' }] });
  f.put('docs/other.md', 'F01.01 AC01.01 API01');
  f.put('docs/trace.json', { documents: { api: 'other.md' }, features: [] });
  const p = loadProject(f.registryPath, f.root);
  const before = snapshot(p);
  assert.ok(before['docs/other.md']);
  f.put('docs/other.md', 'drifted');
  assert.notEqual(snapshot(p)['docs/other.md'], before['docs/other.md']);
});

test('feature tasks must exist in the graph and required mapping fields cannot disappear', async () => {
  const { loadProject, runChecks } = await api();
  const f = fixture({ checks: [{ id: 'trace', type: 'traceability', path: 'docs/trace.json' }] });
  const trace = { documents: Object.fromEntries(['api', 'walkthroughs', 'acceptance', 'flows', 'states', 'data', 'tasks', 'decisions'].map(key => [key, 'api.md'])),
    features: [{ id: 'F01', requirements: ['F01.01'], api: ['API01'], acceptance: ['AC01.01'],
      flows: ['WF01'], states: ['SM01'], models: ['messages'], tasks: ['T01'], decisions: ['DEC01'] }],
    task_dependencies: { T01: [] } };
  f.put('docs/api.md', 'API01 AC01.01 F01.01 WF01 SM01 messages T01 DEC01');
  f.put('docs/trace.json', trace);
  const p = loadProject(f.registryPath, f.root);
  assert.equal(runChecks(p)[0].status, 'passed');
  delete trace.task_dependencies.T01;
  f.put('docs/trace.json', trace);
  assert.equal(runChecks(p)[0].status, 'failed');
  trace.task_dependencies.T01 = [];
  delete trace.features[0].api;
  f.put('docs/trace.json', trace);
  assert.equal(runChecks(p)[0].status, 'failed');
});
