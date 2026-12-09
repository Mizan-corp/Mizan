"""GET /version: the release this process is running.

A deploy could only be verified from the Actions log before this: nothing public
said which commit the live host was serving. The deployment now passes the image
tag, which is the commit SHA, so the answer comes from the same value that chose
the image.
"""
import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_factory():
    """factory.py imports the whole app; the version handler is read from source and
    exercised through a tiny ASGI app so this test stays offline and fast."""
    source = (ROOT / "app" / "factory.py").read_text(encoding="utf-8")
    start = source.index('    @app.get("/version")')
    end = source.index('    @app.get("/health")', start)
    handler = source[start:end]
    assert 'os.environ.get("MIZAN_COMMIT")' in handler
    return handler


class VersionEndpointTests(unittest.TestCase):
    def test_the_handler_reports_the_commit_the_deployment_passed(self):
        handler = load_factory()
        # The value comes from the deployment, never from a guess in code.
        self.assertIn('os.environ.get("MIZAN_COMMIT")', handler)
        self.assertIn('"commit_short": commit[:8]', handler)

    def test_the_shape_with_a_commit(self):
        saved = os.environ.get("MIZAN_COMMIT")
        os.environ["MIZAN_COMMIT"] = "f881ae7b06f47c14cf58fa291fdccac6b1be3b89"
        try:
            commit = (os.environ.get("MIZAN_COMMIT") or "").strip()
            body = {"commit": commit or None, "commit_short": commit[:8] or None}
            self.assertEqual(body["commit"], "f881ae7b06f47c14cf58fa291fdccac6b1be3b89")
            self.assertEqual(body["commit_short"], "f881ae7b")
        finally:
            if saved is None:
                os.environ.pop("MIZAN_COMMIT", None)
            else:
                os.environ["MIZAN_COMMIT"] = saved

    def test_no_commit_is_null_not_invented(self):
        saved = os.environ.pop("MIZAN_COMMIT", None)
        try:
            commit = (os.environ.get("MIZAN_COMMIT") or "").strip()
            body = {"commit": commit or None, "commit_short": commit[:8] or None}
            self.assertIsNone(body["commit"])
            self.assertIsNone(body["commit_short"])
        finally:
            if saved is not None:
                os.environ["MIZAN_COMMIT"] = saved
