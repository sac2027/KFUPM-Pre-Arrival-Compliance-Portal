/*
 * Runs Python for the Django backend: the project's virtual environment (.venv) when there is one, else $PYTHON,
 * else python3 (python on Windows). Used by the npm scripts and the end-to-end tests, e.g.
 *   node scripts/py.mjs manage.py test
 */
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';

const venv = process.platform === 'win32' ? join('.venv', 'Scripts', 'python.exe') : join('.venv', 'bin', 'python');
const python = existsSync(venv) ? venv : process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

const r = spawnSync(python, process.argv.slice(2), { stdio: 'inherit' });
if (r.error) {
  console.error(`Could not run ${python} (${r.error.message}). Create the environment: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`);
  process.exit(1);
}
process.exit(r.status ?? 1);
