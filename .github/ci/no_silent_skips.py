"""A pytest plugin for CI: a skipped test fails the run unless its file is listed here with the reason.

Thirteen database test files skipped themselves in CI for want of a variable nobody had set, and one
broke unseen (#571). ci.yml loads this into every suite of its "Unit suites" step (PYTEST_ADDOPTS), so
a test that needs something CI lacks turns the job red: give CI what it needs, or list the file.
"""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# file: (the variable it waits for, why it is not set). Excused only while the variable is missing, so
# the run that does set it cannot skip.
ALLOWED = {
    "system/core/backend/tests/test_public_access_concurrency.py": (
        "MIZAN_CONCURRENCY_DB", "it drops and recreates tables: ci.yml runs it by itself, on a database of its own"),
}

_unexpected: list[tuple[str, str]] = []


def allowed(path: str) -> bool:
    entry = ALLOWED.get(path)
    return entry is not None and not os.environ.get(entry[0])


def _note(report, config) -> None:
    if not report.skipped or hasattr(report, "wasxfail"):
        return
    file = report.nodeid.split("::")[0]
    path = Path(os.path.normpath(config.rootpath / file))
    path = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()
    if not allowed(path):
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
        _unexpected.append((report.nodeid.replace(file, path, 1), reason))


class _Watch:
    def __init__(self, config):
        self.config = config

    def pytest_runtest_logreport(self, report):
        _note(report, self.config)

    def pytest_collectreport(self, report):  # pytest.skip(..., allow_module_level=True)
        _note(report, self.config)


def pytest_configure(config):
    config.pluginmanager.register(_Watch(config), "no-silent-skips")


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    if _unexpected and exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter):
    if not _unexpected:
        return
    terminalreporter.section("skipped in CI", red=True)
    for nodeid, reason in _unexpected:
        terminalreporter.line(f"{nodeid}: {reason}")
    terminalreporter.line("A skipped test proves nothing. Give CI what it needs (.github/workflows/ci.yml), or list the")
    terminalreporter.line("file with the reason in .github/ci/no_silent_skips.py.")
