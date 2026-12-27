// A vitest reporter for CI: a skipped test fails the run unless it is listed here with the reason
// (no_silent_skips.py does the same for pytest). ci.yml passes it to every workspace.
import { fileURLToPath } from 'node:url';
import { relative } from 'node:path';

const root = fileURLToPath(new URL('../..', import.meta.url));
/** file: why it may skip. */
const ALLOWED = {};

export default class NoSilentSkips {
  onTestRunEnd(modules) {
    const skipped = modules.flatMap((module) => {
      const file = relative(root, module.moduleId);
      return file in ALLOWED ? [] : [...module.children.allTests('skipped')].map((test) => `${file}: ${test.fullName}`);
    });
    if (!skipped.length) return;
    console.error(`\nskipped in CI:\n${skipped.join('\n')}\n`
      + 'A skipped test proves nothing. Give CI what it needs (.github/workflows/ci.yml), or list the file\n'
      + 'with the reason in .github/ci/no-silent-skips.mjs.');
    process.exitCode = 1;
  }
}
