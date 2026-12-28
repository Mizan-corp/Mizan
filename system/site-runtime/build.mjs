// Builds the public runtime (ADR-021 D10): each file in src/modules/ becomes one ES module in
// dist/, with what it imports bundled in. Pages load them from /_m/<hash>/<module>.js, where the
// hash is taken from these sources (system/core/backend/app/platform/site/runtime_files.py), so
// the build writes plain names and the web image lays them out under that hash.
import { build } from 'esbuild';
import { readdirSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));

/** The modules this build holds: one per file in src/modules/. */
export const modules = readdirSync(`${here}src/modules`)
  .filter((file) => file.endsWith('.ts'))
  .map((file) => file.slice(0, -3))
  .sort();

export async function buildRuntime(outdir = `${here}dist`) {
  rmSync(outdir, { recursive: true, force: true });
  await build({
    absWorkingDir: here,
    entryPoints: modules.map((name) => `src/modules/${name}.ts`),
    outdir,
    bundle: true,
    format: 'esm',
    target: 'es2020',
    minify: true,
    charset: 'utf8',
    legalComments: 'inline', // a bundled library's licence
    // Core loads only the modules a page names and this build holds.
    define: { __MZ_MODULES__: JSON.stringify(modules) },
    logLevel: 'warning',
  });
  return modules;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await buildRuntime();
}
