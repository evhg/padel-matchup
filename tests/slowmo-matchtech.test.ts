import { describe, it, expect } from 'vitest';
import { execFileSync } from 'node:child_process';
import path from 'node:path';

const ROOT = path.resolve(__dirname, '..');

function runPy(relPath: string): string {
  return execFileSync('python3', ['-I', path.join(ROOT, relPath)], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
}

describe('highlights slow-motion replays and match-film technique bridge', () => {
  it('passes the 2x slow-mo and 4K camera-call replay checks (scripts/highlights/test_slowmo.py)', () => {
    const out = runPy('scripts/highlights/test_slowmo.py');
    expect(out).toMatch(/^ok \d+ checks/m);
  });

  it('passes the match-film near-side technique bridge checks (scripts/highlights/test_match_technique.py)', () => {
    const out = runPy('scripts/highlights/test_match_technique.py');
    expect(out).toMatch(/^ok \d+ checks/m);
  });
});
