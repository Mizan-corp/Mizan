"""The /_m/ files of the public sites (ADR-021 D10, PLAN M1-13; app/platform/site/runtime_files.py).

Pins: a module's address carries a hash of the runtime's sources and changes exactly when they do;
a stylesheet's carries its own bytes'; the base stylesheet and one per section type, holding the
type's own rules and its variants'; the runtime's modules are among the ones a variant may name;
pages get core as a module file and a preload for each named module that exists, nothing without
a runtime; `publish` lays out what the links name, and runs with the standard library alone (the
web image runs it on a bare Python).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import runtime_files as rf
from app.platform.site.sections.declare import RUNTIME_MODULES

REPO = Path(__file__).resolve().parents[4]


class FakeRuntime:
    """A runtime folder of our own, used through MIZAN_SITE_RUNTIME."""

    def __init__(self, modules=('core', 'share')):
        self.root = Path(tempfile.mkdtemp())
        (self.root / 'src' / 'modules').mkdir(parents=True)
        for name in ('build.mjs', 'package.json', 'tsconfig.json'):
            (self.root / name).write_text(name)
        (self.root / 'src' / 'core.ts').write_text('export const x = 1;')
        for name in modules:
            (self.root / 'src' / 'modules' / f'{name}.ts').write_text(f'// {name}')

    def __enter__(self):
        self.env = patch.dict(os.environ, {'MIZAN_SITE_RUNTIME': str(self.root)})
        self.env.start()
        rf.runtime.cache_clear()
        return self

    def __exit__(self, *exc):
        self.env.stop()
        rf.runtime.cache_clear()
        shutil.rmtree(self.root)

    def version(self):
        rf.runtime.cache_clear()
        return rf.runtime()[0]


class RuntimeTests(unittest.TestCase):
    def test_the_repo_runtime_holds_core_and_share_and_only_names_variants_may_use(self):
        rf.runtime.cache_clear()
        version, modules = rf.runtime()
        self.assertRegex(version, r'^[0-9a-f]{16}$')
        self.assertIn('core', modules)
        self.assertIn('share', modules)
        self.assertLessEqual(set(modules), set(RUNTIME_MODULES))
        self.assertEqual(rf.runtime_dir().resolve(), (REPO / 'system' / 'site-runtime').resolve())

    def test_the_hash_follows_the_sources_and_nothing_else(self):
        with FakeRuntime() as fake:
            first = fake.version()
            for unrelated in ('README.md', 'vitest.config.ts', 'tests/core.test.ts', 'dist/core.js'):
                path = fake.root / unrelated
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('anything')
            self.assertEqual(fake.version(), first, 'tests, docs and the build output do not change it')
            for source in ('src/core.ts', 'src/modules/share.ts', 'package.json', 'build.mjs', 'tsconfig.json'):
                before = fake.version()
                (fake.root / source).write_text((fake.root / source).read_text() + ' ')
                self.assertNotEqual(fake.version(), before, source)

    def test_pages_load_core_and_preload_the_named_modules_that_exist(self):
        with FakeRuntime() as fake:
            v = fake.version()
            self.assertEqual(rf.scripts({'core', 'share', 'carousel'}),
                             f'<script type="module" src="/_m/{v}/core.js"></script>\n'
                             f'<link rel="modulepreload" href="/_m/{v}/share.js">\n')
            self.assertEqual(rf.scripts(), f'<script type="module" src="/_m/{v}/core.js"></script>\n')
            self.assertIsNone(rf.module_url('carousel'), 'not built: never named')

    def test_without_the_runtime_pages_load_no_script(self):
        with FakeRuntime(modules=()):
            with self.assertLogs(rf.log, 'WARNING'):
                self.assertEqual(rf.scripts({'share'}), '')
            self.assertIsNone(rf.module_url('core'))


class StylesheetTests(unittest.TestCase):
    def test_the_base_and_one_per_section_type(self):
        sheets = rf.stylesheets()
        self.assertEqual(sheets['base'][1], ('\n'.join(p.read_text().strip() for p in rf.BASE_CSS) + '\n').encode())
        sections = rf.BASE_CSS[0].parent
        for folder in ('faq', 'rich_text'):
            own = (sections / folder / 'section.css').read_text().strip()
            self.assertTrue(sheets[folder][1].decode().startswith(own))
        self.assertNotIn('_partials', sheets)

    def test_a_type_s_file_holds_its_variants_rules_after_its_own(self):
        root = Path(tempfile.mkdtemp())
        try:
            folder = root / 'site' / 'sections' / 'promo'
            folder.mkdir(parents=True)
            (folder / 'section.py').write_text('')
            (folder / 'section.css').write_text('.own{}\n')
            (folder / 'strip.css').write_text('.strip{}')
            (folder / 'banner.css').write_text('.banner{}')
            with patch.object(rf, 'APP_DIR', root):
                rf.stylesheets.cache_clear()
                digest, data = rf.stylesheets()['promo']
        finally:
            rf.stylesheets.cache_clear()
            shutil.rmtree(root)
        self.assertEqual(data, b'.own{}\n.banner{}\n.strip{}\n')
        self.assertEqual(digest, rf._digest([('promo.css', data)]))

    def test_an_address_names_its_bytes(self):
        for name, (digest, data) in rf.stylesheets().items():
            self.assertEqual(rf.stylesheet_url(name), f'/_m/{digest}/{name}.css')
            self.assertEqual(rf.lookup(digest, f'{name}.css'), (data, 'text/css; charset=utf-8', True))
            self.assertIsNone(rf.lookup('0' * 16, f'{name}.css'), 'another hash is not this file')
        self.assertIsNone(rf.stylesheet_url('nothing'))


class LookupTests(unittest.TestCase):
    def test_a_module_comes_from_the_build_only_under_the_current_hash(self):
        with FakeRuntime() as fake:
            v = fake.version()
            self.assertIsNone(rf.lookup(v, 'core.js'), 'not built yet')
            (fake.root / 'dist').mkdir()
            (fake.root / 'dist' / 'core.js').write_text('export{}')
            (fake.root / 'dist' / 'other.js').write_text('export{}')
            self.assertEqual(rf.lookup(v, 'core.js'), (b'export{}', 'text/javascript; charset=utf-8', False))
            self.assertIsNone(rf.lookup('0' * 16, 'core.js'))
            self.assertIsNone(rf.lookup(v, 'other.js'), 'only the modules the sources declare')
            self.assertIsNone(rf.lookup(v, '../package.json'))
            self.assertIsNone(rf.lookup(v, 'core.ts'))


class PublishTests(unittest.TestCase):
    def test_it_lays_out_every_address_the_pages_name(self):
        with FakeRuntime() as fake:
            built = fake.root / 'dist'
            built.mkdir()
            for name in ('core', 'share'):
                (built / f'{name}.js').write_text(f'// built {name}')
            out = Path(tempfile.mkdtemp())
            try:
                written = rf.publish(out)
                files = sorted('/' + p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file())
                self.assertEqual(sorted(written), files)
                self.assertIn(rf.module_url('core'), files)
                self.assertIn(rf.module_url('share'), files)
                for name in rf.stylesheets():
                    self.assertIn(rf.stylesheet_url(name), files)
                self.assertEqual((out / rf.module_url('share').lstrip('/')).read_text(), '// built share')
            finally:
                shutil.rmtree(out)

    def test_a_module_that_was_not_built_stops_the_image(self):
        with FakeRuntime() as fake:
            (fake.root / 'dist').mkdir()
            (fake.root / 'dist' / 'core.js').write_text('')
            out = Path(tempfile.mkdtemp())
            try:
                with self.assertRaisesRegex(RuntimeError, 'share.js is missing'):
                    rf.publish(out)
            finally:
                shutil.rmtree(out)

    def test_the_web_image_runs_it_on_a_bare_python(self):
        """`python -S` loads no site-packages: an import outside the standard library fails here."""
        with FakeRuntime() as fake:
            (fake.root / 'dist').mkdir()
            for name in ('core', 'share'):
                (fake.root / 'dist' / f'{name}.js').write_text('')
            out = Path(tempfile.mkdtemp())
            try:
                done = subprocess.run([sys.executable, '-S', rf.__file__, 'publish', str(out)],
                                      capture_output=True, text=True, env={**os.environ})
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(f'/_m/{fake.version()}/core.js', done.stdout.split())
                self.assertTrue((out / '_m').is_dir())
            finally:
                shutil.rmtree(out)


if __name__ == '__main__':
    unittest.main()
