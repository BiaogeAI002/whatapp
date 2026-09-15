import { mkdtempSync, mkdirSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash } from 'node:crypto';

export function fixture(overrides = {}) {
  const base = mkdtempSync(join(tmpdir(), 'agent-quality-test-'));
  const root = join(base, 'project');
  mkdirSync(join(root, 'docs'), { recursive: true });
  const put = (path, value) => {
    const text = typeof value === 'string' ? value : JSON.stringify(value);
    writeFileSync(join(root, path), text);
  };
  put('docs/context.md', 'Project rules: no real sends.');
  put('docs/api.md', 'API01 expected contract.');
  put('docs/handoff.md', 'Task: documentation review. Next: verify.');
  put('docs/one.json', { status: ['queued', 'done'] });
  put('docs/two.json', { status: ['queued', 'done'] });
  const config = {
    version: 1,
    name: 'fixture',
    context: ['docs/context.md'],
    handoff: 'docs/handoff.md',
    watch: ['docs'],
    exclude: [],
    routes: [{ keywords: ['API01', '接口'], paths: ['docs/one.json'], context: ['docs/api.md'], skills: ['superpowers:test-driven-development'] }],
    checks: [{ id: 'json', type: 'json', path: 'docs/one.json' }],
    ...overrides,
  };
  put('agent-quality.json', config);
  const registryPath = join(base, 'registry.json');
  const pin = () => {
    const configSha256 = createHash('sha256').update(readFileSync(join(root, 'agent-quality.json'))).digest('hex');
    writeFileSync(registryPath, JSON.stringify({ version: 1, projects: [{ root, config: 'agent-quality.json', configSha256 }] }));
  };
  pin();
  return { base, root, config, registryPath, stateDir: join(base, 'state'), put, pin };
}
