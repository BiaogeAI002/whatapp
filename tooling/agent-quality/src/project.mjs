import { openSync, closeSync, fstatSync, readFileSync, lstatSync, readdirSync, constants, realpathSync } from 'node:fs';
import { resolve, relative, isAbsolute, join, sep, parse, posix } from 'node:path';
import { createHash } from 'node:crypto';

export function digest(value) {
  return createHash('sha256').update(value).digest('hex');
}

export function inside(root, path) {
  const rel = relative(root, path);
  return rel === '' || (!isAbsolute(rel) && rel !== '..' && !rel.startsWith(`..${sep}`));
}

export function noSymlinks(path) {
  const full = resolve(path);
  let part = parse(full).root;
  for (const segment of full.slice(part.length).split(sep).filter(Boolean)) {
    part = join(part, segment);
    if (lstatSync(part).isSymbolicLink()) throw new Error('Symlink paths are not allowed');
  }
  return full;
}

function readBytes(path, limit = 1_048_576) {
  noSymlinks(path);
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.size > limit) throw new Error('Expected bounded regular file');
    const bytes = readFileSync(fd);
    if (bytes.length > limit) throw new Error('File grew past read limit');
    return bytes;
  } finally {
    closeSync(fd);
  }
}

const utf8 = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
const BINARY_EXTENSIONS = new Set([
  '.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.pdf',
  '.zip', '.gz', '.woff', '.woff2', '.ttf', '.mp4', '.webm',
]);

export function readBounded(path, limit = 1_048_576) {
  return utf8.decode(readBytes(path, limit));
}

function relativePath(path) {
  if (typeof path !== 'string' || !path || path.length > 512 || isAbsolute(path)
      || path.includes('\\') || /[\x00-\x1f\x7f]/.test(path)
      || path.split('/').some(part => !part || part === '.' || part === '..'
        || part.startsWith('.env') || ['.git', '.ssh', '.codex', '.agents', 'node_modules'].includes(part))) {
    throw new Error('Invalid or sensitive project path');
  }
  return path;
}

export function readProject(project, path) {
  return readBounded(join(project.root, relativePath(path)));
}

export function documentPath(manifest, target) {
  return posix.join(posix.dirname(manifest), relativePath(target));
}

function keys(value, allowed, required = allowed) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Expected object');
  if (Object.keys(value).some(key => !allowed.includes(key))) throw new Error('unknown configuration field');
  if (required.some(key => !Object.hasOwn(value, key))) throw new Error('Missing configuration field');
}

function strings(value, minimum = 0) {
  if (!Array.isArray(value) || value.length < minimum || value.length > 100
      || value.some(item => typeof item !== 'string' || !item || item.length > 512 || /[\x00-\x1f\x7f]/.test(item))) {
    throw new Error('Invalid bounded string array');
  }
}

function validateConfig(config) {
  keys(config, ['version', 'name', 'context', 'handoff', 'watch', 'exclude', 'routes', 'checks']);
  if (config.version !== 1 || !/^[a-zA-Z0-9_-]{1,64}$/.test(config.name)) throw new Error('Invalid configuration version/name');
  for (const key of ['context', 'watch', 'exclude']) {
    strings(config[key], key === 'exclude' ? 0 : 1);
    config[key].forEach(relativePath);
  }
  if (config.handoff !== null) relativePath(config.handoff);
  if (!Array.isArray(config.routes) || config.routes.length > 30) throw new Error('Invalid routes');
  for (const route of config.routes) {
    keys(route, ['keywords', 'paths', 'context', 'skills']);
    for (const value of Object.values(route)) strings(value);
    [...route.paths, ...route.context].forEach(relativePath);
    if (route.skills.some(skill => !/^[a-zA-Z0-9:_-]+$/.test(skill))) throw new Error('Invalid skill name');
  }
  if (new Set([...config.context, ...config.routes.flatMap(route => route.context),
    ...(config.handoff ? [config.handoff] : [])]).size > 12) throw new Error('Too many context sources');
  if (!Array.isArray(config.checks) || !config.checks.length || config.checks.length > 30) throw new Error('Checks required');
  const ids = new Set();
  for (const check of config.checks) {
    const fields = check.type === 'json-equal' ? ['id', 'type', 'left', 'right'] : ['id', 'type', 'path'];
    keys(check, fields);
    if (!['json', 'json-equal', 'traceability'].includes(check.type)
        || !/^[a-zA-Z0-9_-]{1,64}$/.test(check.id) || ids.has(check.id)) throw new Error('Invalid/duplicate check');
    ids.add(check.id);
    fields.filter(key => !['id', 'type'].includes(key)).forEach(key => relativePath(check[key]));
  }
  return config;
}

export function loadProject(registryPath, cwd) {
  const registry = JSON.parse(readBounded(registryPath, 65_536));
  keys(registry, ['version', 'projects']);
  if (registry.version !== 1 || !Array.isArray(registry.projects) || registry.projects.length > 50) throw new Error('Invalid registry');
  const current = realpathSync(cwd);
  const candidates = [];
  for (const entry of registry.projects) {
    keys(entry, ['root', 'config', 'configSha256']);
    if (typeof entry.root !== 'string' || !isAbsolute(entry.root)
        || !/^[a-f0-9]{64}$/.test(entry.configSha256)) throw new Error('Invalid registry entry');
    relativePath(entry.config);
    if (inside(entry.root, current)) candidates.push(entry);
  }
  if (!candidates.length) return null;
  if (candidates.length !== 1) throw new Error('Overlapping project registrations');
  const entry = candidates[0];
  if (noSymlinks(entry.root) !== entry.root || realpathSync(entry.root) !== entry.root) throw new Error('Project root must be canonical');
  const raw = readProject(entry, entry.config);
  if (digest(raw) !== entry.configSha256) throw new Error('Project configuration digest changed; user re-review required');
  return { root: entry.root, configPath: entry.config, configDigest: entry.configSha256, config: validateConfig(JSON.parse(raw)) };
}

export function snapshot(project) {
  const result = Object.create(null);
  let bytes = 0;
  let visited = 0;
  const visitedPaths = new Set();
  function visit(path, depth = 0) {
    if (visitedPaths.has(path)) return;
    visitedPaths.add(path);
    if (++visited > 1500 || depth > 20) throw new Error('Snapshot entry/depth limit exceeded');
    if (project.config.exclude.some(prefix => path === prefix || path.startsWith(`${prefix}/`))) return;
    relativePath(path);
    const full = join(project.root, path);
    let stat;
    try { stat = lstatSync(full); } catch (error) { if (error.code === 'ENOENT') return; throw error; }
    noSymlinks(full);
    if (stat.isDirectory()) {
      for (const name of readdirSync(full).sort()) visit(`${path}/${name}`, depth + 1);
    } else {
      const content = readBytes(full);
      // Screenshots and other binary assets are tracked by digest, but they
      // are not documentation text and must not fail UTF-8 validation.
      if (!BINARY_EXTENSIONS.has(posix.extname(path).toLowerCase())) {
        utf8.decode(content);
      }
      bytes += content.length;
      if (bytes > 16_777_216) throw new Error('Snapshot byte limit exceeded');
      result[path] = digest(content);
    }
  }
  const inputs = [project.configPath, ...project.config.watch, ...project.config.context,
    ...project.config.routes.flatMap(route => route.context),
    ...(project.config.handoff ? [project.config.handoff] : []),
    ...project.config.checks.flatMap(check => check.type === 'json-equal' ? [check.left, check.right] : [check.path])];
  for (const check of project.config.checks.filter(check => check.type === 'traceability')) {
    let manifest;
    try { manifest = JSON.parse(readProject(project, check.path)); } catch { continue; }
    if (manifest?.documents && typeof manifest.documents === 'object' && !Array.isArray(manifest.documents)) {
      inputs.push(...Object.values(manifest.documents).map(target => documentPath(check.path, target)));
    }
  }
  for (const path of new Set(inputs)) visit(path);
  return result;
}
