"""Visitor runtime V1 public route (website_api.routers.public_pages).

Default disabled twice: PUBLIC_SITE_HOST server config AND an enabled
site_activation row for the exact (host, slug, page_path) triple. Covers
host/slug validation and spoofing, server-config host binding, the
enforceable synthetic content boundary (any bound/provider node refused,
off-host destinations refused, tenant business settings never read), tenant
suspension, draft/archive invisibility, generic failure mapping, response
security headers verified against real renderer output, the anonymous rate
limit, and tenant-context isolation under concurrent cross-tenant requests.
DB is mocked except the real renderer/manifest checks; RLS/bypass cleanup on
a real pooled DB and the hosted/anonymous-browser gates (G5) run on the
isolated candidate before activation.
"""
import asyncio
import re
import time
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException, Request

from app.core.config import settings
from app.framework.storefront_runtime import ProjectionInvalid, SourceUnavailable
from app.platform.tenancy.context import current_tenant_id
from website_api.plain import NothingHere, nothing_here_page
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
TID2 = uuid.UUID("b2b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "mizan-studio-feature-test.vercel.app"


def make_request(host=HOST, ip="203.0.113.10", forwarded=None):
    headers = {"host": host}
    if forwarded:
        headers["x-forwarded-host"] = forwarded
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=ip), query_params={})


def db_scripted(results):
    """db.execute returns, per call in order, a result whose .first() is the next item."""
    db = AsyncMock()
    items = iter(results)
    calls = []

    async def _exec(stmt, params=None):
        calls.append(params)
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    db._recorded_params = calls
    return db


def activation_row(tstatus="active", tid=TID, allow_data=False, theme=None):
    return MagicMock(tid=tid, tstatus=tstatus, allow_data=allow_data, activation_theme=theme)


def node(i, t, content=None, children=None, **extra):
    d = {"id": i, "type": t, "settings": {}, "content": content or {}}
    if children:
        d["children"] = children
    d.update(extra)
    return d


def plain_tree(**extra):
    col = node("n_c100", "column", children=[node("n_h100", "heading", {"en": {"text": "Hello"}})])
    tree = node("n_r000", "section", children=[node("n_c000", "columns", children=[col])])
    tree.update(extra)
    return tree


CARD_TREE = plain_tree(card={"products": ["p1"]})
REPEAT_TREE = plain_tree(repeat={"collection": "products"})
BINDINGS_TREE = plain_tree(children=[node("n_c000", "columns", children=[
    node("n_c100", "column", children=[
        node("n_h100", "heading", {"en": {"text": "x"}},
             bindings={"schema": "mizan.page-bindings.experimental.v0", "content": {"en": {"text": {}}}})])])])
OFFHOST_IMG_TREE = plain_tree(children=[node("n_c000", "columns", children=[
    node("n_c100", "column", children=[
        node("n_i100", "image", {"en": {"src": "https://cdn.other.com/a.png", "alt": "a"}})])])])
OFFSITE_LINK_TREE = plain_tree(children=[node("n_c000", "columns", children=[
    node("n_c100", "column", children=[
        node("n_b100", "button", {"en": {"label": "x", "href": "https://example.com/x"}})])])])
ONHOST_TREE = plain_tree(children=[node("n_c000", "columns", children=[
    node("n_c100", "column", children=[
        node("n_b100", "button", {"en": {"label": "x", "href": f"https://{HOST}/site/site/home"}}),
        node("n_i100", "image", {"en": {"src": "/static/synthetic.png", "alt": "a"}})])])])

SETTINGS = MagicMock(value={"colors": {"light": {"background": "#FFFFFF"}}})
SYNTH_THEME = {"colors": {"light": {"primary": "#123456"}}, "header": {"brand": "Synthetic Demo"}}


# The site lookup a missing page falls back on (bypass on, enabled activations, bypass off),
# finding none: a site that is not live here keeps the generic 404.
NO_SITE = [None, None, None]


def page_with(tree, home_slug=None):
    return MagicMock(slug="home", titles={"en": "Home"}, published_tree=tree, home_slug=home_slug)


def ok_script(tree=None, **row_kw):
    """Both scopes: bypass on, activation, bypass off, bind, page. The tenant's
    shared site_settings are never read on this anonymous route; the public
    theme is the activation row's snapshot in synthetic AND connected scope."""
    row = activation_row(**row_kw)
    return [None, row, None, None, page_with(tree or plain_tree())]


def _nothing_here(path='/', accept='text/html,*/*;q=0.8', **headers):
    path, _, query = path.partition('?')
    sent = [(b'accept', accept.encode())] + [(k.replace('_', '-').encode(), v.encode()) for k, v in headers.items()]
    request = Request({'type': 'http', 'method': 'GET', 'path': path, 'query_string': query.encode(), 'headers': sent})
    return asyncio.run(nothing_here_page(request, NothingHere()))


def test_an_address_with_nothing_on_it_is_a_page_for_a_visitor():
    """An old address, a site not published yet and a site with no home page: a visitor reads a page meant
    for them, in their language, with nothing in it for the owner; a script still gets JSON."""
    from main import app

    ar = _nothing_here()
    html = ar.body.decode()
    assert ar.status_code == 404 and ar.headers['cache-control'] == 'private, no-store'
    assert html.startswith('<!doctype html><html lang="ar" dir="rtl">') and 'noindex' in html
    assert 'مفيش صفحة على العنوان ده' in html
    for owner_only in ('صاحب الموقع', 'استوديو', 'ميزان', 'Mizan'):
        assert owner_only not in html
    for en in (_nothing_here('/en/about'), _nothing_here('/about?lang=en'), _nothing_here(accept_language='en-GB,en')):
        assert 'lang="en" dir="ltr"' in en.body.decode() and "no page at this address" in en.body.decode()
    assert 'lang="ar"' in _nothing_here('/ar/about', accept_language='en').body.decode()
    assert _nothing_here(accept='application/json').body == b'{"detail":"Not found"}'
    assert app.exception_handlers[NothingHere] is nothing_here_page


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_route_disabled_without_server_config(self):
        settings.PUBLIC_SITE_HOST = ""
        db = db_scripted([])
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_awaited()

    async def test_host_must_match_server_config_not_only_activation(self):
        # A registered activation host is not enough: the request must arrive
        # through the domain this deployment is configured for.
        settings.PUBLIC_SITE_HOST = "other-registered.example"
        db = db_scripted([])
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(host=HOST), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_awaited()

    async def test_host_normalization_rejects_ports_duplicates_and_case(self):
        self.assertIsNone(pp._public_host(make_request(host="example.test:8443")))
        self.assertIsNone(pp._public_host(make_request(host="a.test,b.test")))
        self.assertIsNone(pp._public_host(make_request(host="")))
        self.assertEqual(pp._public_host(make_request(host="EXAMPLE.Test")), "example.test")

    async def test_forwarded_host_header_is_never_trusted(self):
        req = make_request(host="attacker.invalid", forwarded=HOST)
        self.assertEqual(pp._public_host(req), "attacker.invalid")
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", req, db_scripted([]))
        self.assertEqual(cm.exception.status_code, 404)  # junk host != configured host

    async def test_spoofed_host_cannot_reach_another_tenants_activation(self):
        settings.PUBLIC_SITE_HOST = "evil.example"  # deployment configured for the spoofed name
        db = db_scripted([None, None, None] + NO_SITE)  # no row for (evil.example, site, home)
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(host="evil.example"), db)
        self.assertEqual(cm.exception.status_code, 404)
        self.assertEqual(db.execute.await_count, 6)

    async def test_activation_is_bound_to_the_exact_page_path(self):
        db = db_scripted([None, None, None] + NO_SITE)
        with self.assertRaises(HTTPException):
            await pp.public_page("site", "other-page", make_request(), db)
        self.assertEqual(db._recorded_params[1], {"h": HOST, "s": "site", "p": "other-page"})

    async def test_malformed_slug_or_path_is_generic_404(self):
        for slug, path in (("a/b", "home"), ("home", "a.b"), ("ho_me", "home"), ("home", "x" * 81)):
            with self.assertRaises(HTTPException) as cm:
                await pp.public_page(slug, path, make_request(), db_scripted(NO_SITE))
            self.assertEqual(cm.exception.status_code, 404)

    async def test_default_disabled_is_404_and_never_binds_tenant(self):
        db = db_scripted([None, None, None] + NO_SITE)
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)
        # bypass on, select, bypass off; then the same three for "is this site live here at all"
        self.assertEqual(db.execute.await_count, 6)
        self.assertIsNone(current_tenant_id.get())

    async def test_suspended_workspace_is_404(self):
        db = db_scripted([None, activation_row(tstatus="suspended"), None] + NO_SITE)
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)
        self.assertIsNone(current_tenant_id.get())

    async def test_draft_or_unknown_page_is_the_same_404(self):
        db = db_scripted([None, activation_row(), None, None, None] + NO_SITE)
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(cm.exception.status_code, 404)
        self.assertIsNone(current_tenant_id.get())

    async def test_synthetic_refuses_every_bound_or_provider_node(self):
        for tree in (CARD_TREE, REPEAT_TREE, BINDINGS_TREE):
            pp._rate_hits.clear()
            db = db_scripted(ok_script(tree))
            with self.assertRaises(HTTPException) as cm:
                await pp.public_page("site", "home", make_request(), db)
            self.assertEqual(cm.exception.status_code, 404)
            self.assertIsNone(current_tenant_id.get())

    async def test_query_param_threads_to_render_and_respects_every_gate(self):
        # Visitor search: ?q= reaches the render seam verbatim (whitespace
        # preserved; stripping/bounding happens in the repeat resolver), an
        # absent parameter threads None, and a query changes no gate: the
        # synthetic scope still refuses provider nodes and a missing
        # activation is still a generic 404.
        seen = {}

        async def render(db_, page, theme, tid, canonical, link_base="", query=None, **kwargs):
            seen["query"] = query
            return "<html>ok</html>"

        req = make_request()
        req.query_params = {"q": " wallet "}
        db = db_scripted(ok_script(CARD_TREE, allow_data=True, theme=SYNTH_THEME))
        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page("site", "home", req, db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(seen["query"], " wallet ")

        pp._rate_hits.clear()
        req = make_request()
        db = db_scripted(ok_script(CARD_TREE, allow_data=True, theme=SYNTH_THEME))
        with patch.object(pp, "_render_public", new=render):
            await pp.public_page("site", "home", req, db)
        self.assertIsNone(seen["query"])

        pp._rate_hits.clear()
        req = make_request()
        req.query_params = {"q": "wallet"}
        db = db_scripted(ok_script(REPEAT_TREE))
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", req, db)
        self.assertEqual(cm.exception.status_code, 404)

        pp._rate_hits.clear()
        db = db_scripted([None, None, None] + NO_SITE)
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", req, db)
        self.assertEqual(cm.exception.status_code, 404)
        self.assertIsNone(current_tenant_id.get())

    async def test_a_page_with_two_titles_serves_both_content_languages(self):
        # A page created with an Arabic and an English title is served in both: the
        # default is Arabic, ?lang=en renders the English title and direction, and the
        # header offers the switch between them. A language the page does not offer is
        # ignored (the default still renders).
        page = MagicMock(slug="home", titles={"ar": "من نحن", "en": "About us"},
                         published_tree=plain_tree())

        async def fetch(lang_param):
            pp._rate_hits.clear()
            req = make_request()
            if lang_param is not None:
                req.query_params = {"lang": lang_param}
            db = db_scripted([None, activation_row(), None, None, page])
            return (await pp.public_page("site", "home", req, db)).body.decode()

        default_html = await fetch(None)
        self.assertIn('lang="ar"', default_html)
        self.assertIn("<title>من نحن</title>", default_html)
        self.assertIn("hreflang=\"en\"", default_html)

        english_html = await fetch("en")
        self.assertIn('lang="en"', english_html)
        self.assertIn("<title>About us</title>", english_html)
        self.assertIn('dir="ltr"', english_html)

        unknown_html = await fetch("fr")
        self.assertIn("<title>من نحن</title>", unknown_html)

    async def test_the_root_serves_the_page_marked_as_home(self):
        # The root carries no page path, so it resolves the workspace's home page and
        # serves it through that page's own activation, with the canonical at the root.
        page = MagicMock(slug="landing", titles={"ar": "البداية"}, published_tree=plain_tree())
        captured = {}

        async def render(db_, page_, theme, tid, canonical, link_base="", **kwargs):
            captured["canonical"] = canonical
            captured["link_base"] = link_base
            captured["site_root"] = kwargs.get("site_root")
            return "<html>ok</html>"

        pp._rate_hits.clear()
        with patch.object(pp, "_render_public", render), \
                patch.object(pp, "_home_page_path", AsyncMock(return_value="landing")):
            db = db_scripted([None, activation_row(), None, None, page])
            html = (await pp.public_home("site", make_request(), db)).body.decode()

        self.assertIn("<html>ok</html>", html)
        self.assertEqual(captured["canonical"], f"https://{HOST}/site/site")
        self.assertEqual(captured["link_base"], "/site/site")
        # The home page's own render keeps the brand link, pointing at the root.
        self.assertEqual(captured["site_root"], "/site/site")

    async def test_the_root_without_a_home_page_is_the_page_of_an_address_with_nothing_on_it(self):
        pp._rate_hits.clear()
        with patch.object(pp, "_home_page_path", AsyncMock(return_value=None)):
            with self.assertRaises(NothingHere):
                await pp.public_home("site", make_request(), db_scripted([]))

    async def test_synthetic_refuses_offhost_destinations(self):
        # tel:/mailto: links are allowed since 23 Dec 2026 (outside_links.py); an off-host
        # picture or an untrusted off-site link is still refused.
        for tree in (OFFHOST_IMG_TREE, OFFSITE_LINK_TREE):
            pp._rate_hits.clear()
            db = db_scripted(ok_script(tree))
            with self.assertRaises(HTTPException) as cm:
                await pp.public_page("site", "home", make_request(), db)
            self.assertEqual(cm.exception.status_code, 404)

    async def test_synthetic_uses_activation_theme_and_never_reads_business_settings(self):
        db = db_scripted(ok_script(ONHOST_TREE, theme=SYNTH_THEME))
        captured = {}

        async def render(db_, page, theme, tid, canonical, link_base="", **kwargs):
            captured["theme"] = theme
            return "<html>ok</html>"

        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(captured["theme"], SYNTH_THEME)
        # 5 reads: bypass on, activation, bypass off, bind set_config, page. No site_settings.
        self.assertEqual(db.execute.await_count, 5)
        self.assertIsNone(current_tenant_id.get())

    async def test_connected_mode_uses_activation_theme_and_never_reads_business_settings(self):
        db = db_scripted(ok_script(CARD_TREE, allow_data=True, theme=SYNTH_THEME))
        captured = {}

        async def render(db_, page, theme, tid, canonical, link_base="", **kwargs):
            captured["theme"] = theme
            return "<html>ok</html>"

        with patch.object(pp, "_render_public", new=render):
            resp = await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(captured["theme"], SYNTH_THEME)
        # 5 reads: bypass on, activation, bypass off, bind set_config, page. No site_settings.
        self.assertEqual(db.execute.await_count, 5)

    async def test_success_returns_html_with_security_headers_and_clears_context(self):
        db = db_scripted(ok_script())
        with patch.object(pp, "_render_public", new=AsyncMock(return_value="<html>ok</html>")):
            resp = await pp.public_page("site", "home", make_request(), db)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.body, b"<html>ok</html>")
        self.assertEqual(resp.headers["Cache-Control"], "private, no-store")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'none'", resp.headers["Content-Security-Policy"])
        self.assertIsNone(current_tenant_id.get())

    async def test_source_and_projection_failures_are_generic_503_and_clear_context(self):
        for exc in (SourceUnavailable("x"), ProjectionInvalid("y"), ValueError("z")):
            pp._rate_hits.clear()
            db = db_scripted(ok_script())
            with patch.object(pp, "_render_public", new=AsyncMock(side_effect=exc)):
                with self.assertRaises(HTTPException) as cm:
                    await pp.public_page("site", "home", make_request(), db)
            self.assertEqual(cm.exception.status_code, 503)
            self.assertEqual(cm.exception.detail, "Unavailable")
            self.assertIsNone(current_tenant_id.get())

    async def test_rate_limit_slows_down_after_window_max(self):
        """Over the limit: 429 with Retry-After until the window ends (a crawler reads 404 as
        "gone"), before any read."""
        key = f"198.51.100.7:{HOST}"
        pp._rate_hits[key] = (int(time.time()) // pp._RATE_WINDOW_SECONDS, pp._RATE_MAX_REQUESTS)
        db = db_scripted(ok_script())
        with self.assertRaises(HTTPException) as cm:
            await pp.public_page("site", "home", make_request(ip="198.51.100.7"), db)
        self.assertEqual(cm.exception.status_code, 429)
        self.assertIn(int(cm.exception.headers["Retry-After"]), range(1, pp._RATE_WINDOW_SECONDS + 1))
        db.execute.assert_not_awaited()

    async def test_concurrent_cross_tenant_requests_keep_context_isolated(self):
        """Pooled/interleaved requests for two tenants: each render must see its
        own tenant id, a failure in one must not affect the other, and every
        request leaves the context cleared."""
        barrier = asyncio.Event()
        seen = {}

        async def render_a(db, page, theme, tenant_id, canonical, link_base="", **kwargs):
            seen["a_bind"] = current_tenant_id.get()
            await barrier.wait()  # force overlap with request B
            seen["a_render"] = current_tenant_id.get()
            return "<html>A</html>"

        async def render_b(db, page, theme, tenant_id, canonical, link_base="", **kwargs):
            seen["b_bind"] = current_tenant_id.get()
            barrier.set()
            await asyncio.sleep(0.02)  # let A resume while B is mid-flight
            seen["b_render"] = current_tenant_id.get()
            raise SourceUnavailable("boom")

        async def render(db, page, theme, tenant_id, canonical, link_base="", **kwargs):
            chosen = render_a if tenant_id == TID else render_b
            return await chosen(db, page, theme, tenant_id, canonical, link_base, **kwargs)

        async def run(tid, ip):
            db = db_scripted(ok_script(tid=tid))
            return await pp.public_page("site", "home", make_request(ip=ip), db)

        # One patch around both requests: a patch per request, entered and left while the
        # other is mid-flight, restored the wrong function and leaked render_a into every
        # later test that renders a real page.
        with patch.object(pp, "_render_public", new=render):
            a, b = await asyncio.gather(run(TID, "203.0.113.1"),
                                        run(TID2, "203.0.113.2"),
                                        return_exceptions=True)
        self.assertEqual(a.status_code, 200)
        self.assertIsInstance(b, HTTPException)
        self.assertEqual(b.status_code, 503)
        self.assertEqual(seen["a_bind"], TID)
        self.assertEqual(seen["a_render"], TID)
        self.assertEqual(seen["b_bind"], TID2)
        self.assertEqual(seen["b_render"], TID2)
        self.assertIsNone(current_tenant_id.get())

    def test_route_allows_get_and_head_only(self):
        route = next(r for r in pp.router.routes if getattr(r, "path", "") == "/site/{slug}/{page_path}")
        self.assertEqual(set(route.methods), {"GET", "HEAD"})

    def test_migration_registers_default_disabled_rls_table(self):
        from app.db import migrations
        src = open(migrations.__file__, encoding="utf8").read()
        self.assertIn("v112_site_activation", src)
        self.assertIn("enabled boolean NOT NULL DEFAULT false", src)
        self.assertIn("allow_connected_data boolean NOT NULL DEFAULT false", src)
        self.assertIn("theme jsonb", src)
        self.assertIn("uq_site_activation_host_slug_page", src)
        self.assertIn("CREATE POLICY tenant_isolation ON site_activation", src)


class RealRendererChecks(unittest.TestCase):
    """Escaping and CSP verified against the actual render_document output,
    not mocks: hostile content in text, labels, alt text, titles and
    descriptions must be inert, and every asset the renderer emits must be
    permitted by the route's CSP."""

    def _doc(self, theme=None):
        from app.platform.site.render import render_document

        kids = [
            node("n_h100", "heading", {"en": {"text": "<script>alert(1)</script> H & 'O'"}}),
            node("n_t100", "text", {"en": {"html": 'B <img src=x onerror=alert(2)> <b onclick=alert(3)>x</b> <a href="javascript:alert(4)">y</a>'}}),
            node("n_b100", "button", {"en": {"label": "Order</a><script>x</script>", "href": "https://shop.example.com/x"}}),
            node("n_i100", "image", {"en": {"src": "https://cdn.example.com/a.png", "alt": "<b onmouseover=alert(6)>a</b>"}}),
            node("n_l100", "text", {"en": {"html": "<ul><li>Free check-up</li></ul>"}},
                 settings={"desktop": {"variant": "check_list"}}),
        ]
        tree = node("n_r000", "section", children=[node("n_c000", "columns", children=[node("n_c100", "column", children=kids)])])
        meta = {"canonical": "https://h.test/site/s/p",
                "titles": {"en": "T</title><script>alert(8)</script>"},
                "descriptions": {"en": 'D"><script>alert(9)</script>'},
                "languages": ["en"]}
        return render_document(tree, meta, theme or {"colors": {"light": {"background": "#FFFFFF"}}}, lang="en")

    def test_hostile_content_is_inert_in_real_output(self):
        html = self._doc()
        for pat in ("<script>alert", "onerror=", "onclick=", "</title><script",
                    "javascript:alert", "Order</a><script", 'D"><script'):
            self.assertNotIn(pat, html, pat)
        # Alt text may keep the literal word, but only entity-escaped inside the attribute.
        self.assertIn("&lt;b onmouseover=alert(6)&gt;", html)

    def test_manifest_rejects_hostile_urls_before_render(self):
        from app.framework.manifest import page_problems

        tree = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": [
            {"id": "n_c000", "type": "columns", "settings": {}, "content": {}, "children": [
                {"id": "n_c100", "type": "column", "settings": {}, "content": {}, "children": [
                    node("n_b100", "button", {"en": {"label": "x", "href": "javascript:alert(5)"}}),
                    node("n_i100", "image", {"en": {"src": "data:text/html,<script>alert(7)</script>", "alt": "a"}}),
                    node("n_v100", "video_embed", {"en": {"url": "https://evil.example.com/embed"}}),
                ]}]}]}
        problems = page_problems(tree, ("en", "ar"))
        self.assertGreaterEqual(len(problems), 3)

    def test_the_policy_is_adr_021_d10(self):
        """Scripts only from the site's own host (the runtime's files, no inline script, no eval);
        schema-1 pages add https: images, which their manifests may name, until they go (M1-38)."""
        def directives(headers):
            csp = headers["Content-Security-Policy"]
            return {d.split()[0]: " ".join(d.split()[1:]) for d in csp.split("; ") if d.strip()}

        sections = directives(pp._SECTION_HEADERS)
        self.assertEqual(sections, {
            "default-src": "'none'", "script-src": "'self'", "style-src": "'self' 'unsafe-inline'",
            "img-src": "'self' data: blob:", "font-src": "'self'", "media-src": "'self'",
            "connect-src": "'self'",
            "frame-src": "https://www.youtube.com https://www.youtube-nocookie.com https://www.google.com "
                         "https://maps.google.com",
            "worker-src": "'self'", "manifest-src": "'self'", "form-action": "'self'", "base-uri": "'none'",
            "frame-ancestors": "'none'"})
        self.assertEqual(directives(pp._HEADERS), {**sections, "img-src": "'self' data: blob: https:"})
        for headers in (pp._HEADERS, pp._SECTION_HEADERS):
            self.assertEqual((headers["Cache-Control"], headers["X-Content-Type-Options"]),
                             ("private, no-store", "nosniff"))

    def test_csp_permits_every_asset_the_renderer_emits(self):
        html = self._doc()
        csp = pp._HEADERS["Content-Security-Policy"]
        self.assertEqual(re.findall(r"<script[^>]*>", html), [])  # a page without a share button: no JS
        self.assertIn("style-src 'self' 'unsafe-inline'", csp)  # inline theme <style> blocks exist
        self.assertGreater(len(re.findall(r"<style", html)), 0)
        for src in re.findall(r"<img[^>]*src=\"([^\"]+)\"", html):
            self.assertTrue(src.startswith("https://") or src.startswith("/"),
                            f"img not covered by img-src 'self' https:: {src}")
        self.assertNotIn("data:", " ".join(re.findall(r'src="([^"]+)"', html)))
        allowed = ("https://www.youtube.com/", "https://www.youtube-nocookie.com/",
                   "https://www.google.com/", "https://maps.google.com/")
        for f in re.findall(r"<iframe[^>]*src=\"([^\"]+)\"", html):
            self.assertTrue(f.startswith(allowed), f"frame outside CSP frame-src: {f}")

    def test_csp_permits_the_fonts_and_css_images_the_renderer_emits(self):
        # Every font the theme can pick is self-hosted under /site/assets/fonts, which needs
        # font-src 'self' (without it default-src 'none' blocks them all and visitors get
        # system fonts). Every other url() in the CSS is an image (img-src 'self' https:),
        # so none may be a data: URL (the check_list ticks used to be one and were blocked).
        csp = pp._HEADERS["Content-Security-Policy"]
        directives = {d.split()[0]: d.split()[1:] for d in csp.split("; ") if d.strip()}
        self.assertEqual(directives.get("font-src"), ["'self'"])
        img = directives["img-src"]
        for family, display in (("plex-arabic", "exo"), ("sans-serif", "cairo"), ("exo", "plex-arabic")):
            html = self._doc({"typography": {"family": family, "display": display}})
            styles = "".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
            faces = re.findall(r"@font-face\{[^}]*\}", styles)
            self.assertTrue(faces, f"{family}/{display} emits its @font-face rules")
            for face in faces:
                for src in re.findall(r"url\(([^)]+)\)", face):
                    self.assertTrue(src.startswith("/site/assets/fonts/"),
                                    f"font not covered by font-src 'self': {src}")
            outside_faces = re.sub(r"@font-face\{[^}]*\}", "", styles)
            for src in re.findall(r"url\((?:&quot;|[\"'])?([^)\"'&]+)", outside_faces):
                self.assertFalse(src.startswith("data:"), f"data: image blocked by img-src: {src[:40]}")
                self.assertTrue(src.startswith("/") and "'self'" in img or src.startswith("https://") and "https:" in img,
                                f"CSS image not covered by img-src: {src}")
            self.assertIn("mz-text-check_list li::before", styles)


if __name__ == "__main__":
    unittest.main()


class TextListVariantTests(unittest.TestCase):
    """The picker offers bullet_list and number_list; the schema has to accept
    them and the renderer has to draw a real list, or an author picks a variant
    the save path then refuses."""

    def _node(self, variant, html):
        return {"id": "n_list0001", "type": "text",
                "settings": {"desktop": {"variant": variant}},
                "content": {"en": {"html": html}}}

    def test_bullet_list_renders_ul_with_markers(self):
        from app.framework.manifest import page_problems
        from app.platform.site.render import _render_node_inner
        tree = {"id": "n_root01", "type": "section", "settings": {}, "content": {},
                "children": [{"id": "n_cols01", "type": "columns", "settings": {}, "content": {},
                              "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                                            "children": [self._node("bullet_list", "- First line.\n- Second line.")]}]}]}
        self.assertEqual(page_problems(tree, ("en", "ar")), [])
        html = _render_node_inner(self._node("bullet_list", "- First line.\n- Second line."), "en", "desktop")
        self.assertIn("mz-text-bullet_list", html)
        self.assertIn("<ul>", html)
        self.assertNotIn("- First line.", html)

    def test_number_list_renders_ol(self):
        from app.platform.site.render import _render_node_inner
        html = _render_node_inner(self._node("number_list", "1. First line.\n2. Second line."), "en", "desktop")
        self.assertIn("mz-text-number_list", html)
        self.assertIn("<ol>", html)

class BrandLinkTests(unittest.IsolatedAsyncioTestCase):
    """The header brand and logo link to the site root when, and only when, the
    workspace has a home page for that address to serve."""

    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host

    async def _site_root_seen_by_render(self, page):
        captured = {}

        async def render(db_, page_, theme, tid, canonical, link_base=None, **kwargs):
            captured["site_root"] = kwargs.get("site_root")
            return "<html>ok</html>"

        pp._rate_hits.clear()
        db = db_scripted([None, activation_row(theme=SYNTH_THEME), None, None, page])
        with patch.object(pp, "_render_public", render):
            body = (await pp.public_page("site", "home", make_request(), db)).body.decode()
        self.assertIn("<html>ok</html>", body)
        return captured["site_root"]

    async def test_brand_links_to_the_site_root_when_a_home_page_is_marked(self):
        # The header's brand anchor is built from this value, so a page view on a
        # workspace with a home page has to hand the renderer the site root.
        self.assertEqual(await self._site_root_seen_by_render(page_with(plain_tree(), home_slug="home")),
                         "/site/site")

    async def test_brand_stays_a_plain_element_without_a_home_page(self):
        # No home page means no address for the brand to point at, so the renderer
        # is told there is no site root and the brand stays a plain element.
        self.assertIsNone(await self._site_root_seen_by_render(page_with(plain_tree())))
