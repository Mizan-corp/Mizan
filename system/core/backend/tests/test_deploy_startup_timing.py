"""Every start says where its time went.

A release on the server used to answer 502 for the length of an API boot, which is why the two-slot
layout exists; the boot itself was never measured, so "the API takes about 40 seconds" was all
anybody had. `deploy/server/asgi.py` and `app/factory.py` now print the import cost per product, the
lifespan cost per app, the `create_all` cost and the moment the app is ready to serve.

The clock that stamps those lines is `deploy/server/startup_clock.py`, and this file tests it for
real: the /proc parsing against a fake /proc, and the fallback when /proc cannot be read.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
ASGI = REPO / "deploy" / "server" / "asgi.py"
CLOCK = REPO / "deploy" / "server" / "startup_clock.py"
FACTORY = REPO / "system" / "core" / "backend" / "app" / "factory.py"
DOCKERFILE = REPO / "deploy" / "server" / "Dockerfile.api"


def load_clock():
    spec = importlib.util.spec_from_file_location("mizan_startup_clock", CLOCK)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class ProcessAgeTest(unittest.TestCase):
    def setUp(self):
        self.clock = load_clock()
        self.tmp = self.root = Path(self._tmp())
        (self.root / "self").mkdir(parents=True)

    def _tmp(self):
        import tempfile

        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        return self._dir.name

    def write_proc(self, starttime_ticks, uptime_seconds):
        # Field 2 of proc(5) stat is the executable name in parentheses and may contain spaces, so
        # the parser splits on the closing one; everything after it is space separated.
        # After the closing parenthesis the fields are 3, 4, ... so field 22 is index 19: seven
        # values (state, ppid, pgrp, session, tty, tpgid, flags), twelve more, then starttime.
        after_name = "S 1 1234 1234 0 -1 4194560" + " 0" * 12
        (self.root / "self" / "stat").write_text(
            f"1234 (uvicorn worker) {after_name} {starttime_ticks} 0 0"
        )
        (self.root / "uptime").write_text(f"{uptime_seconds} 1000.00\n")

    def test_it_reads_the_process_age_from_proc(self):
        ticks = 100
        self.write_proc(ticks, 1000.0)
        age = self.clock.process_age_seconds(self.root)
        self.assertIsNotNone(age)
        expected = 1000.0 - ticks / self.clock.os.sysconf("SC_CLK_TCK")
        self.assertAlmostEqual(age, expected, places=3)

    def test_a_missing_proc_is_none_not_an_exception(self):
        self.assertIsNone(self.clock.process_age_seconds(self.root / "nope"))

    def test_the_clock_falls_back_to_monotonic(self):
        clock = self.clock.Clock(self.root / "nope")
        self.assertGreaterEqual(clock.seconds(), 0.0)


class EveryStartSaysWhereTheTimeWent(unittest.TestCase):
    def test_asgi_prints_the_imports_the_lifespans_and_the_ready_moment(self):
        source = ASGI.read_text()
        self.assertIn('"startup: imports "', source)
        self.assertIn('f"startup: {product} lifespan ', source)
        self.assertIn('"startup: ready to serve at ', source)
        self.assertIn("from startup_clock import Clock", source)

    def test_the_clock_ships_with_the_image(self):
        # asgi.py imports it at module level: without the COPY the container cannot start at all.
        self.assertIn(
            "COPY deploy/server/startup_clock.py /srv/mizan/startup_clock.py",
            DOCKERFILE.read_text(),
        )

    def test_the_factory_prints_create_all(self):
        source = FACTORY.read_text()
        self.assertIn('f"startup: create_all {time.monotonic() - started:.1f} s "', source)
        self.assertIn("tables checked", source)

    def test_both_modules_still_compile(self):
        import py_compile

        for path in (ASGI, CLOCK, FACTORY):
            py_compile.compile(str(path), doraise=True)


if __name__ == "__main__":
    unittest.main()
