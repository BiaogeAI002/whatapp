import { loadProject, snapshot, readProject, digest, inside } from './project.mjs';
import { runChecks } from './checks.mjs';
import { withState } from './state.mjs';
import { resolve } from 'node:path';

const EVENTS = new Set(['SessionStart', 'UserPromptSubmit', 'PostToolUse', 'PreCompact', 'Stop']);

function changes(before, after) {
  return [...new Set([...Object.keys(before), ...Object.keys(after)])].filter(path => before[path] !== after[path]).sort();
}

function context(project, event, paths = []) {
  const prompt = typeof event.prompt === 'string' ? event.prompt.toLowerCase() : '';
  const routes = project.config.routes.filter(route => route.keywords.some(word => prompt.includes(word.toLowerCase()))
    || route.paths.some(prefix => paths.some(path => path === prefix || path.startsWith(`${prefix}/`))));
  const files = [...new Set([...(project.config.handoff ? [project.config.handoff] : []),
    ...project.config.context, ...routes.flatMap(route => route.context)])];
  const skills = [...new Set(routes.flatMap(route => route.skills))];
  const parts = ['Agent Quality V1: local project context. Check the full source before editing. This is not approval or test evidence.'];
  if (skills.length) parts.push(`Recommended existing skills (not verified as activated): ${skills.join(', ').slice(0, 700)}`);
  const overhead = parts.join('\n\n').length + files.reduce((sum, path) => sum + path.length + 64, 0) + 10;
  const budget = Math.min(1800, Math.floor((9000 - overhead) / files.length));
  for (const path of files) {
    const text = readProject(project, path);
    parts.push(`Source: ${path}\n${text.slice(0, budget)}${text.length > budget ? '\n[truncated; read full source]' : ''}`);
  }
  return { hookSpecificOutput: { hookEventName: event.hook_event_name, additionalContext: parts.join('\n\n') } };
}

export function handleEvent(event, options) {
  try {
    if (!event || typeof event !== 'object') throw new Error('Invalid event');
    if (!EVENTS.has(event.hook_event_name)) return {};
    if (typeof event.cwd !== 'string' || typeof event.session_id !== 'string'
        || !event.session_id || event.session_id.length > 256) throw new Error('Invalid event identity');
    const project = loadProject(options.registryPath, event.cwd);
    if (!project) return {};
    if (inside(project.root, resolve(options.stateDir))) throw new Error('State directory must be outside the project');
    return withState(options.stateDir, project.root, event.session_id, previous => {
      const current = snapshot(project);
      const state = previous ?? { version: 1, baseline: current, observed: current, retries: 0, lastReport: null };
      const changed = changes(state.baseline, current);
      const recent = changes(state.observed, current);
      if (recent.length && state.lastReport?.status === 'passed') {
        state.lastReport = { status: 'not_run', reason: 'Inputs changed after verification; previous pass is stale.' };
      }
      state.observed = current;
      state.lastEvent = event.hook_event_name;
      state.updatedAt = new Date().toISOString();
      let output = {};
      if (event.hook_event_name === 'SessionStart' || event.hook_event_name === 'UserPromptSubmit') {
        output = context(project, event, changed);
      } else if (event.hook_event_name === 'PostToolUse' && recent.length) {
        output = context(project, event, recent);
      } else if (event.hook_event_name === 'Stop') {
        if (!changed.length && previous && state.lastReport?.status !== 'failed') {
          state.lastReport = { status: 'not_run', reason: 'No watched changes since the last baseline; not a fresh pass.' };
        } else {
          const results = runChecks(project);
          const failed = results.filter(result => result.status !== 'passed');
          // Detect mutation during checking. No successful evidence for a moving target.
          const after = snapshot(project);
          if (changes(current, after).length) throw new Error('Files changed while checks ran');
          state.lastReport = { status: failed.length ? 'failed' : 'passed', results,
            inputDigest: digest(JSON.stringify(current)), configDigest: project.configDigest,
            runtime: process.version, toolVersion: '1.0.0', checkedAt: state.updatedAt,
            changed, scope: 'Built-in checks only; semantic review and product tests not_run.' };
          if (failed.length) {
            const reason = `Agent Quality checks failed: ${failed.map(item => `${item.id}: ${item.reason}`).join(' ')} Fix only within the approved task scope, then recheck. Do not claim completion.`;
            if (state.retries < 2) {
              state.retries++;
              output = { decision: 'block', reason };
            } else {
              output = { continue: false, stopReason: 'Quality checks still failed; automatic retry limit reached. User review required.', systemMessage: reason };
            }
          } else {
            state.baseline = current;
            state.retries = 0;
            output = { systemMessage: `Agent Quality: ${results.length} built-in checks passed. Semantic review and product tests not_run.` };
          }
        }
      }
      return { state, output };
    });
  } catch {
    const message = 'Agent Quality blocked: invalid/untrusted configuration, inaccessible input, concurrent invocation or corrupt state. No passing verification was recorded. Inspect the local configuration/state before retrying.';
    return event?.hook_event_name === 'Stop'
      ? { continue: false, stopReason: message, systemMessage: message }
      : { systemMessage: message };
  }
}
