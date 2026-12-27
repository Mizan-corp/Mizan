"""CI fails on a skipped test (.github/ci/no_silent_skips.py).

Pins: a test, a class or a whole module that skips fails the run and is named with its reason; a listed
file is excused only while its variable is missing; expected failures and passing runs stay as they are;
every listed file exists; and ci.yml loads the plugin for every suite.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
PLUGINS = ROOT / '.github' / 'ci'


def run(tmp_path, body, **env):
    (tmp_path / 'test_it.py').write_text('import os, unittest, pytest\n' + body, encoding='utf-8')
    res = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-p', 'no_silent_skips', '-p', 'no:cacheprovider', str(tmp_path)],
        capture_output=True, text=True, cwd=tmp_path,
        env={**os.environ, 'PYTEST_ADDOPTS': '', 'PYTHONPATH': str(PLUGINS), **env})
    return res.returncode, res.stdout


@pytest.mark.parametrize('body', (
    "@pytest.mark.skipif(True, reason='NEW_DB not set')\ndef test_a(): pass\ndef test_b(): pass\n",
    "@unittest.skipUnless('', 'NEW_DB not set')\nclass T(unittest.TestCase):\n    def test_a(self): pass\n",
    "def test_a(): pytest.skip('NEW_DB not set')\n",
    "pytest.skip('NEW_DB not set', allow_module_level=True)\n",
))
def test_a_skip_fails_the_run_and_says_why(tmp_path, body):
    code, out = run(tmp_path, body)
    assert code == 1, out
    assert 'test_it.py' in out.split('skipped in CI')[1] and 'NEW_DB not set' in out


def test_passing_and_expected_failures_are_untouched(tmp_path):
    code, out = run(tmp_path, "def test_a(): pass\n@pytest.mark.xfail\ndef test_b(): assert 0\n")
    assert code == 0 and 'skipped in CI' not in out, out


def test_a_listed_file_is_excused_only_while_its_variable_is_missing(monkeypatch):
    monkeypatch.syspath_prepend(str(PLUGINS))
    import no_silent_skips as plugin

    for path, (variable, reason) in plugin.ALLOWED.items():
        assert (ROOT / path).is_file() and reason, path
        assert variable in (ROOT / path).read_text(encoding='utf-8')
        monkeypatch.delenv(variable, raising=False)
        assert plugin.allowed(path)
        monkeypatch.setenv(variable, 'postgresql+asyncpg://somewhere')
        assert not plugin.allowed(path)
    assert not plugin.allowed('website/backend/tests/test_public_site_not_found_pg.py')


def test_ci_loads_it_for_the_unit_suites():
    step = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8').split('- name: Unit suites')[1]
    assert 'PYTEST_ADDOPTS: -p no_silent_skips' in step.split('run: |')[0]
