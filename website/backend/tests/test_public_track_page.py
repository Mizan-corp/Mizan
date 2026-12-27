"""Visitor page side of maintenance tracking: the one-time ?tr= token is spent on the
public page GET (design D4).

Pins: a GET with a token on a page that carries a maintenance_track block spends it once,
commits, binds the tenant again and hands the public view to the renderer; HEAD never
spends it; a page without the block, a request without a token, and ?trn=1 never reach the
database spend; trn=1 sets the uniform not-found flag; the post base is always set.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.activities.general.modules.repairs.service import LADDER as MAINTENANCE_STEPS
from app.platform.site.render import TRACK_STEP_LABELS
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "sites.example"
TOKEN = "t" * 43
WITH_BLOCK = {"type": "page", "children": [{"type": "maintenance_track", "id": "n1"}]}
NO_BLOCK = {"type": "page", "children": [{"type": "heading", "id": "n1"}]}
VIEW = {"device_label": "HP", "step_key": "ready", "step_position": 5, "step_total": 6,
        "public_note": None, "updated_on": "2026-12-02"}


def make_request(query, method="GET"):
    return types.SimpleNamespace(headers={"host": HOST}, client=types.SimpleNamespace(host="203.0.113.10"),
                                 query_params=query, cookies={}, method=method)


async def serve(query, tree=WITH_BLOCK, method="GET"):
    db = AsyncMock()
    page = types.SimpleNamespace(slug="repair", titles={}, published_tree=tree)
    result = MagicMock()
    result.first.return_value = page
    db.execute.return_value = result
    row = types.SimpleNamespace(tid=TID, tstatus="active", allow_data=False, activation_theme={})
    render = AsyncMock(return_value="<html></html>")
    consume = AsyncMock(return_value=VIEW)
    bind = AsyncMock()
    with patch.object(pp, "_activation", AsyncMock(return_value=row)), \
            patch.object(pp, "_render_public", render), patch.object(pp, "bind_tenant", bind), \
            patch.object(pp, "_synthetic_ok", return_value=True), \
            patch("website_api.routers.public_track.consume_lookup", consume):
        await pp._serve_public("s", "repair", None, None, make_request(query, method), db)
    return render, consume, bind, db


class StepLadderTests(unittest.TestCase):
    def test_renderer_labels_match_the_model_ladder(self):
        for lang in ("ar", "en"):
            self.assertEqual(set(TRACK_STEP_LABELS[lang]), set(MAINTENANCE_STEPS) | {"cancelled"})


class PublicTrackPageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._hits.clear() if hasattr(pp, "_hits") else None
        self._host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._host

    async def test_get_with_token_spends_it_once_commits_and_rebinds(self):
        render, consume, bind, db = await serve({"tr": TOKEN})
        consume.assert_awaited_once()
        self.assertEqual(consume.await_args.args[1], TOKEN)
        db.commit.assert_awaited_once()
        self.assertEqual(bind.await_count, 2)
        track = render.await_args.kwargs["track"]
        self.assertEqual(track["result"], VIEW)
        self.assertEqual(track["post_base"], "/track/s/repair")
        self.assertFalse(track["not_found"])

    async def test_head_never_spends_the_token(self):
        render, consume, bind, db = await serve({"tr": TOKEN}, method="HEAD")
        consume.assert_not_awaited()
        db.commit.assert_not_awaited()
        self.assertIsNone(render.await_args.kwargs["track"]["result"])

    async def test_page_without_the_block_never_spends(self):
        render, consume, _, _ = await serve({"tr": TOKEN}, tree=NO_BLOCK)
        consume.assert_not_awaited()
        self.assertIsNone(render.await_args.kwargs["track"]["result"])

    async def test_no_token_means_no_spend(self):
        render, consume, bind, db = await serve({})
        consume.assert_not_awaited()
        db.commit.assert_not_awaited()
        self.assertEqual(bind.await_count, 1)

    async def test_the_renderer_gets_the_address_for_the_language_switch(self):
        # sf10 trial: the switch keeps the path and the whole query (platform/site/lang_switch.py).
        request = make_request({"trn": "1", "lang": "en"})
        request.url = types.SimpleNamespace(path="/site/s/repair", query="trn=1&lang=en")
        self.assertEqual(pp._here(request), "/site/s/repair?trn=1&lang=en")
        with patch(f"{__name__}.make_request", return_value=request):
            render, _, _, _ = await serve({"trn": "1", "lang": "en"})
        self.assertEqual(render.await_args.kwargs["here"], "/site/s/repair?trn=1&lang=en")
        request.url.query = ""
        self.assertEqual(pp._here(request), "/site/s/repair")

    async def test_trn_flag_sets_the_uniform_not_found(self):
        render, consume, _, _ = await serve({"trn": "1"})
        consume.assert_not_awaited()
        self.assertTrue(render.await_args.kwargs["track"]["not_found"])

    async def test_other_trn_values_do_not(self):
        render, _, _, _ = await serve({"trn": "yes"})
        self.assertFalse(render.await_args.kwargs["track"]["not_found"])


if __name__ == "__main__":
    unittest.main()
