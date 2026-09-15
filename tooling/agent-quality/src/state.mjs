import { mkdirSync, lstatSync, openSync, closeSync, writeFileSync, renameSync, unlinkSync } from 'node:fs';
import { resolve, dirname, join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { digest, noSymlinks, readBounded } from './project.mjs';

function directory(path) {
  try {
    noSymlinks(path);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    directory(dirname(path));
    mkdirSync(path, { mode: 0o700 });
  }
  if (!lstatSync(path).isDirectory()) throw new Error('State path is not a directory');
}

function validState(state) {
  return state && state.version === 1 && state.baseline && typeof state.baseline === 'object'
    && !Array.isArray(state.baseline) && Object.values(state.baseline).every(value => /^[a-f0-9]{64}$/.test(value))
    && Number.isInteger(state.retries) && state.retries >= 0 && state.retries <= 2
    && state.observed && typeof state.observed === 'object' && !Array.isArray(state.observed);
}

export function withState(stateDir, root, session, callback) {
  const dir = resolve(stateDir);
  directory(dir);
  const path = join(dir, `${digest(JSON.stringify([root, session]))}.json`);
  const lock = `${path}.lock`;
  const fd = openSync(lock, 'wx', 0o600);
  closeSync(fd);
  const temp = `${path}.${randomUUID()}.tmp`;
  try {
    let state = null;
    try {
      state = JSON.parse(readBounded(path));
      if (!validState(state)) throw new Error('Invalid state; manual recovery required');
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    const result = callback(state);
    writeFileSync(temp, JSON.stringify(result.state), { flag: 'wx', mode: 0o600 });
    renameSync(temp, path);
    return result.output;
  } finally {
    try { unlinkSync(temp); } catch (error) { if (error.code !== 'ENOENT') throw error; }
    unlinkSync(lock);
  }
}
