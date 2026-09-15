import { isDeepStrictEqual } from 'node:util';
import { readProject, documentPath } from './project.mjs';

function requireValue(condition) {
  if (!condition) throw new Error('Invalid traceability structure');
}

function checkTrace(project, path) {
  const trace = JSON.parse(readProject(project, path));
  requireValue(trace && trace.documents && !Array.isArray(trace.documents)
    && Array.isArray(trace.features) && trace.features.length > 0 && trace.features.length <= 500);
  const texts = {};
  for (const [name, target] of Object.entries(trace.documents)) {
    requireValue(typeof target === 'string');
    texts[name] = readProject(project, documentPath(path, target));
  }
  const references = { flows: 'flows', states: 'states', models: 'data', api: 'api',
    acceptance: 'acceptance', tasks: 'tasks', decisions: 'decisions' };
  const seen = new Set();
  const requirements = new Set();
  const contains = (text, token) => {
    requireValue(typeof token === 'string' && /^[A-Za-z0-9_.-]+$/.test(token));
    return new RegExp(`(?<![A-Za-z0-9_.-])${token.replaceAll('.', '\\.')}($|[^A-Za-z0-9_.-])`).test(text);
  };
  for (const feature of trace.features) {
    requireValue(/^F\d{2}$/.test(feature.id) && !seen.has(feature.id));
    seen.add(feature.id);
    requireValue(Array.isArray(feature.requirements) && feature.requirements.length > 0);
    for (const requirement of feature.requirements) {
      requireValue(typeof requirement === 'string' && requirement.startsWith(`${feature.id}.`) && !requirements.has(requirement));
      requirements.add(requirement);
      requireValue(typeof texts.walkthroughs === 'string' && contains(texts.walkthroughs, requirement));
      requireValue(typeof texts.acceptance === 'string' && contains(texts.acceptance, requirement.replace(/^F/, 'AC')));
    }
    for (const [field, document] of Object.entries(references)) {
      requireValue(Array.isArray(feature[field]) && feature[field].length > 0 && typeof texts[document] === 'string');
      requireValue(feature[field].every(token => contains(texts[document], token)));
    }
  }
  const graph = trace.task_dependencies;
  requireValue(graph && typeof graph === 'object' && !Array.isArray(graph) && Object.keys(graph).length <= 500);
  requireValue(trace.features.every(feature => feature.tasks.every(task => Object.hasOwn(graph, task))));
  const conditional = trace.conditional_release_dependencies ?? {};
  requireValue(typeof conditional === 'object' && !Array.isArray(conditional));
  requireValue(Object.keys(conditional).every(id => Object.hasOwn(graph, id)));
  const active = new Set();
  const done = new Set();
  function visit(id) {
    requireValue(Object.hasOwn(graph, id) && !active.has(id));
    if (done.has(id)) return;
    requireValue(Array.isArray(graph[id]) && Array.isArray(conditional[id] ?? []));
    active.add(id);
    for (const dependency of [...graph[id], ...(conditional[id] ?? [])]) visit(dependency);
    active.delete(id);
    done.add(id);
  }
  Object.keys(graph).forEach(visit);
}

export function runChecks(project) {
  return project.config.checks.map(check => {
    try {
      if (check.type === 'json') JSON.parse(readProject(project, check.path));
      else if (check.type === 'json-equal') {
        const left = JSON.parse(readProject(project, check.left));
        const right = JSON.parse(readProject(project, check.right));
        if (!isDeepStrictEqual(left, right)) throw new Error('JSON contract mismatch');
      } else if (check.type === 'traceability') checkTrace(project, check.path);
      else throw new Error('Unsupported check');
      return { id: check.id, type: check.type, status: 'passed' };
    } catch {
      return { id: check.id, type: check.type, status: 'failed',
        reason: check.type === 'json-equal' ? 'JSON sources differ or are unreadable.'
          : check.type === 'traceability' ? 'Invalid traceability, missing reference, duplicate ID or dependency cycle.'
            : 'Invalid or unreadable JSON.' };
    }
  });
}
