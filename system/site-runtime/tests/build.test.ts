// @vitest-environment node
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { buildRuntime, modules } from '../build.mjs';

let out = '';

beforeAll(async () => {
  out = mkdtempSync(join(tmpdir(), 'mz-runtime-'));
  await buildRuntime(out);
});

afterAll(() => {
  rmSync(out, { recursive: true, force: true });
});

describe('the build', () => {
  it('writes one ES module per file in src/modules', () => {
    expect(modules).toContain('core');
    expect(modules).toContain('share');
    expect(readdirSync(out).sort()).toEqual(modules.map((name: string) => `${name}.js`));
  });

  it('tells core which modules it holds', () => {
    expect(readFileSync(join(out, 'core.js'), 'utf8')).toContain(JSON.stringify(modules));
  });

  it('needs nothing the page policy forbids: no eval, no code from text, no other origin', () => {
    for (const name of modules) {
      const code = readFileSync(join(out, `${name}.js`), 'utf8');
      expect(code).not.toMatch(/\beval\(|new Function\(|https?:\/\/(?!www\.w3\.org)/);
    }
  });
});
