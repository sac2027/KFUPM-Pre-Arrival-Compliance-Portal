import { execFileSync } from 'node:child_process';

/** Runs one SQL statement against the local records database the way an administrator would (`manage.py sql`). */
export function sql<T = Record<string, unknown>>(query: string): T[] {
  const out = execFileSync(process.execPath, ['scripts/py.mjs', 'manage.py', 'sql', '--json', query], { encoding: 'utf8' });
  return JSON.parse(out) as T[];
}
