import { readSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadProject, snapshot, digest } from './project.mjs';
import { runChecks } from './checks.mjs';
import { handleEvent } from './hooks.mjs';

const script = fileURLToPath(import.meta.url);
const quote = text => `'${text.replaceAll("'", "'\\''")}'`;

export function execute(args, input = '') {
  try {
    const [mode, ...rest] = args;
    if (!['hook', 'check', 'candidate'].includes(mode) || rest.length % 2) throw new Error('Invalid arguments');
    const options = {};
    for (let index = 0; index < rest.length; index += 2) {
      const key = rest[index];
      if (!['--registry', '--state-dir', '--cwd'].includes(key) || Object.hasOwn(options, key) || !rest[index + 1]) throw new Error('Invalid argument');
      options[key] = resolve(rest[index + 1]);
    }
    if (!options['--registry'] || (mode !== 'check' && !options['--state-dir'])) throw new Error('Missing argument');
    const registryPath = options['--registry'];
    const stateDir = options['--state-dir'];
    if (mode === 'hook') {
      if (Buffer.byteLength(input) > 1_048_576) throw new Error('Oversized input');
      return { code: 0, output: handleEvent(JSON.parse(input), { registryPath, stateDir }) };
    }
    if (mode === 'check') {
      const project = loadProject(registryPath, options['--cwd'] ?? process.cwd());
      if (!project) return { code: 2, output: { status: 'not_run', reason: 'Project is not registered.' } };
      const before = snapshot(project);
      const results = runChecks(project);
      if (JSON.stringify(before) !== JSON.stringify(snapshot(project))) throw new Error('Input changed during check');
      const status = results.every(check => check.status === 'passed') ? 'passed' : 'failed';
      return { code: status === 'passed' ? 0 : 1, output: { status, results,
        inputDigest: digest(JSON.stringify(before)), scope: 'Built-in checks only. Product tests and semantic review not_run.' } };
    }
    const command = ['/usr/bin/env', '-u', 'NODE_OPTIONS', '-u', 'NODE_PATH', quote(process.execPath),
      quote(script), 'hook', '--registry', quote(registryPath), '--state-dir', quote(stateDir)].join(' ');
    const hooks = {};
    for (const event of ['SessionStart', 'UserPromptSubmit', 'PostToolUse', 'PreCompact', 'Stop']) {
      const handler = { type: 'command', command, timeout: 15, statusMessage: 'Agent Quality V1' };
      if (['SessionStart', 'UserPromptSubmit', 'PostToolUse'].includes(event)) handler.additionalContextLimit = 9000;
      hooks[event] = [{ hooks: [handler] }];
    }
    return { code: 0, output: { description: 'REVIEW CANDIDATE ONLY. No trust granted. Offline built-in checks for explicitly registered projects.', hooks } };
  } catch {
    return { code: args[0] === 'hook' ? 0 : 2, output: { continue: false, status: 'blocked',
      systemMessage: 'Agent Quality invocation failed. Check arguments, input format, configuration and local file permissions; no pass recorded.' } };
  }
}

function readInput() {
  const chunks = [];
  let total = 0;
  const buffer = Buffer.alloc(8192);
  while (true) {
    const count = readSync(0, buffer, 0, buffer.length, null);
    if (!count) break;
    total += count;
    if (total > 1_048_576) throw new Error('Oversized event');
    chunks.push(Buffer.from(buffer.subarray(0, count)));
  }
  return Buffer.concat(chunks).toString('utf8');
}

if (process.argv[1] && resolve(process.argv[1]) === script) {
  let result;
  try { result = execute(process.argv.slice(2), process.argv[2] === 'hook' ? readInput() : ''); }
  catch { result = { code: 0, output: { continue: false, status: 'blocked', systemMessage: 'Cannot read bounded hook input.' } }; }
  process.stdout.write(`${JSON.stringify(result.output, null, 2)}\n`);
  process.exitCode = result.code;
}
