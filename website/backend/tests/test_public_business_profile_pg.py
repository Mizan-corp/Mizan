"""The business profile on the public site (PLAN E1-07), for a visitor, over a real, migrated Postgres.

The details the owner switched on reach the footer, the WhatsApp links and the header's phone, on a page
built from sections and on one from before them, in each page's language. A detail that is off is
nowhere in the page, and what the owner wrote on the site itself stays and wins.

Runs against MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database (CI's migrated one).
"""
import html
import json
import os
import sys
import types
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)
HOST = 'sites-profile.example'
OLD = {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": []}
NEW = {'schema': 2, 'kind': 'page', 'template': None, 'sections': []}
SITE = {"schema": 2, "theme": {"id": "classic", "overrides": {}}, "identity": {}, "languages": {"list": ["ar", "en"], "default": "ar"}}
VALUES = {"phone2": "19123", "whatsapp": "01012345678", "greeting_ar": "أهلاً يا نور", "greeting_en": "Hello Al Nour",
          "email": "shop@example.com", "address_en": "El Geish St, Suez", "map_url": "https://maps.app.goo.gl/AbC",
          "facebook": "https://www.facebook.com/alnour", "instagram": "https://instagram.com/alnour",
          "review_url": "https://g.page/r/CxYz/review", "commercial_register": "55123"}
KEPT = {"store_name": "كمبيوتر النور", "company_name_en": "Al Nour Computers", "store_phone": "062 333 4444",
        "store_address": "شارع الجيش، السويس", "tax_number": "123456789", "logo_url": "/uploads/t/logo.png"}
ALL = ("name", "logo", "phone", "phone2", "whatsapp", "email", "address", "map", "facebook", "instagram", "review", "register", "tax_number")
# What each detail writes in the page, per language ("both": the same in the two).
SHOWN = {
    "ar": {"phone": "062 333 4444", "phone2": "tel:19123", "whatsapp": "https://wa.me/201012345678?text=%D8%A3", "email": "mailto:shop@example.com",
           "address": "شارع الجيش، السويس", "map": "https://maps.app.goo.gl/AbC", "facebook": "https://www.facebook.com/alnour",
           "instagram": "https://instagram.com/alnour", "review": "قيّمنا على جوجل", "register": "سجل تجاري", "tax_number": "الرقم الضريبي", "name": "كمبيوتر النور"},
    "en": {"phone": "062 333 4444", "phone2": "tel:19123", "whatsapp": "https://wa.me/201012345678?text=Hello%20Al%20Nour", "email": "mailto:shop@example.com",
           "address": "El Geish St, Suez", "map": "https://maps.app.goo.gl/AbC", "facebook": "https://www.facebook.com/alnour",
           "instagram": "https://instagram.com/alnour", "review": "Rate us on Google", "register": "Commercial register", "tax_number": "Tax number", "name": "Al Nour Computers"},
}
PRIVATE = ("3334444", "333 4444", "19123", "1012345678", "shop@example.com", "الجيش", "Geish", "goo.gl", "alnour", "g.page", "55123", "123-456-789", "123456789", "النور", "Al Nour")


def request(query=None):
    return types.SimpleNamespace(headers={"host": HOST}, client=types.SimpleNamespace(host="198.51.100.7"), query_params=query or {},
                                 cookies={}, method="GET", url=types.SimpleNamespace(query=""), state=types.SimpleNamespace())


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class BusinessProfileOnTheSite(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.core.config import settings
        from app.platform.tenancy.context import install_tenancy_events

        install_tenancy_events()
        self._saved_host, settings.PUBLIC_SITE_HOST = settings.PUBLIC_SITE_HOST, HOST
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.made = []

    async def asyncTearDown(self):
        from sqlalchemy import text

        from app.core.config import settings

        settings.PUBLIC_SITE_HOST = self._saved_host
        async with self.engine.begin() as conn:
            for t in self.made:
                for table in ('site_activation', 'site_pages', 'store_settings'):
                    await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': t})
                await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': t})
        await self.engine.dispose()

    async def shop(self, show=(), theme=None, footer=None, identity=None, connected=True, variant='cta-columns') -> str:
        """A shop with every detail written and `show` switched on: an old page at /old, a page of sections at /new."""
        from sqlalchemy import text

        from app.platform.tenancy.models import Tenant

        t, slug = uuid.uuid4(), 'profile-' + uuid.uuid4().hex[:8]
        self.made.append(t)
        theme = theme if theme is not None else {"header": {"links": []}, "footer": {"lines": ["سطر المحل"]}}
        rows = [('page', 'old', None, OLD), ('page', 'new', None, NEW), ('site', None, None, {**SITE, "identity": identity or {}}),
                ('group', None, 'footer', {"schema": 2, "kind": "group", "template": "footer", "sections": [{
                    "id": "s_footer01", "type": "footer", "type_version": 1, "variant": variant, "variant_phone": None,
                    "show_on": ["phone", "computer"], "languages": ["ar", "en"], "settings": {}, "content": footer or {}}]})]
        async with self.sm() as s:
            s.add(Tenant(id=t, name='Profile', slug=slug, status='active', active_modules=['website']))
            await s.flush()
            for kind, page, template, tree in rows:
                await s.execute(text(
                    "INSERT INTO site_pages (id, tenant_id, kind, template, slug, titles, status, draft_tree, published_tree, is_home)"
                    " VALUES (:id, :t, :k, :tp, :s, CAST(:ti AS jsonb), 'published', CAST(:tr AS jsonb), CAST(:tr AS jsonb), false)"), {
                    "id": uuid.uuid4(), "t": t, "k": kind, "tp": template, "s": page, "tr": json.dumps(tree),
                    "ti": json.dumps({"ar": "صفحة", "en": "Page"})})
                if kind == 'page':
                    await s.execute(text(
                        "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme)"
                        " VALUES (:t, :h, :s, :p, true, :c, CAST(:th AS jsonb))"),
                        {"t": t, "h": HOST, "s": slug, "p": page, "c": connected, "th": json.dumps(theme)})
            stored = {**KEPT, "business_profile": json.dumps({"values": VALUES, "show": {d: d in show for d in ALL}})}
            for key, value in stored.items():
                await s.execute(text("INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, :k, :v)"),
                                {"i": uuid.uuid4(), "t": t, "k": key, "v": value})
            await s.commit()
        return slug

    async def visit(self, slug, page, lang='ar') -> str:
        from website_api.routers import public_pages as pp

        pp._rate_hits.clear()
        async with self.sm() as s:
            res = await pp.public_page(slug, page, request({"lang": "en"} if lang == 'en' else {}), s)
        self.assertEqual(res.status_code, 200)
        return html.unescape(res.body.decode())

    async def test_with_everything_off_no_detail_is_anywhere_in_the_page(self):
        slug = await self.shop()
        for page in ('old', 'new'):
            body = await self.visit(slug, page)
            for words in PRIVATE:
                self.assertNotIn(words, body, (page, words))

    async def test_each_detail_switched_on_is_in_the_page_in_its_language(self):
        slug = await self.shop(show=ALL)
        for page in ('old', 'new'):
            for lang, shown in SHOWN.items():
                body = await self.visit(slug, page, lang)
                for detail, words in shown.items():
                    self.assertIn(words, body, (page, lang, detail))
                self.assertIn('55123', body)
                self.assertIn('123-456-789', body)
                # Kept left to right in an Arabic page, or «062 333 4444» is read «4444 333 062».
                for number in ('062 333 4444', '123-456-789'):
                    self.assertRegex(body, f'(\u2066|<bdi dir="ltr">){number}(\u2069|</bdi>)', (page, lang, number))
                self.assertIn('/uploads/t/logo.png', body, (page, 'the logo'))

    async def test_one_detail_on_brings_only_itself(self):
        slug = await self.shop(show=("address",))
        for page in ('old', 'new'):
            body = await self.visit(slug, page)
            self.assertIn("شارع الجيش", body, page)
            for words in ("333 4444", "19123", "1012345678", "shop@example.com", "goo.gl", "alnour", "g.page", "55123", "123-456-789", "النور"):
                self.assertNotIn(words, body, (page, words))

    async def test_what_the_owner_wrote_on_the_site_wins(self):
        theme = {"header": {"brand": "اسم الموقع", "logo": "/uploads/t/site.png", "links": [], "icons": [{"icon": "whatsapp", "href": "https://wa.me/201999999999"}]},
                 "footer": {"lines": ["كلمنا على 0623334444", "شارع الجيش، السويس"], "socials": [{"icon": "facebook", "label": "فيسبوك", "href": "https://www.facebook.com/site"}]}}
        footer = {"contact": [{"id": "i_c1", "icon": "phone", "text": {"ar": "كلمنا", "en": "Call"}, "link": {"to": {"kind": "phone", "number": "+201888888888"}, "label": {"ar": "اتصل", "en": "Call"}, "style": "link"}}],
                  "socials": [{"id": "i_s1", "network": "facebook", "link": {"to": {"kind": "outside", "url": "https://www.facebook.com/site"}, "label": {}, "style": "link"}}]}
        slug = await self.shop(show=ALL, theme=theme, footer=footer, identity={"name": {"ar": "اسم الموقع", "en": "Site name"}})
        old, new = await self.visit(slug, 'old'), await self.visit(slug, 'new')
        for body in (old, new):
            self.assertIn("اسم الموقع", body)
            self.assertNotIn("كمبيوتر النور", body)
            self.assertIn("https://www.facebook.com/site", body)
            self.assertNotIn("facebook.com/alnour", body)
            self.assertNotIn("201012345678", body, "the site's own WhatsApp stays")
        self.assertNotIn("logo.png", old)
        self.assertEqual(old.count("333 4444") + old.count("tel:0623334444"), 0, "a number already written isn't written twice")
        self.assertEqual(old.count("شارع الجيش، السويس"), 1)
        self.assertIn("tel:+201888888888", new)
        self.assertNotIn("333 4444", new, "the footer's own contact list is the owner's")
        self.assertIn("instagram.com/alnour", old, "a page the site doesn't name is added")

    async def test_a_link_in_a_section_takes_the_shops_number_and_greeting(self):
        """The footer's own lines may name no number: a phone, email, map or WhatsApp link takes the profile's."""
        def line(n, kind, **to):
            return {"id": f"i_c{n}", "text": {"ar": kind, "en": kind}, "link": {"to": {"kind": kind, **to}, "label": {"ar": kind, "en": kind}, "style": "link"}}
        footer = {"contact": [line(1, "whatsapp"), line(2, "phone"), line(3, "email"), line(4, "map"), line(5, "whatsapp", text={"ar": "سؤال", "en": "Question"})]}
        body = await self.visit(await self.shop(show=ALL, footer=footer), 'new', 'en')
        for href in ('https://wa.me/201012345678?text=Hello%20Al%20Nour"', 'tel:0623334444"', 'mailto:shop@example.com"', 'https://maps.app.goo.gl/AbC"',
                     'https://wa.me/201012345678?text=Question"'):
            self.assertIn(f'href="{href}', body)

    async def test_a_page_that_reads_no_records_shows_it_too(self):
        """`allow_connected_data` is per page: a contact page draws no products and has it off."""
        slug = await self.shop(show=("phone",), connected=False)
        for page in ('old', 'new'):
            body = await self.visit(slug, page)
            self.assertIn('tel:0623334444', body, page)
            self.assertNotIn('19123', body, page)

    async def test_an_address_the_site_doesnt_have_wears_the_same_footer(self):
        from fastapi.responses import HTMLResponse
        from website_api.routers import public_pages as pp

        slug = await self.shop(show=("phone",))
        pp._rate_hits.clear()
        async with self.sm() as s:
            res = await pp.public_page(slug, 'nothing-here', request(), s)
        self.assertIsInstance(res, HTMLResponse)
        self.assertEqual(res.status_code, 404)
        self.assertIn('tel:0623334444', res.body.decode())

    async def test_a_site_without_a_footer_gets_one_for_what_is_shown(self):
        slug = await self.shop(show=("phone",), theme={})
        self.assertIn('href="tel:0623334444"', await self.visit(slug, 'old'))
        self.assertNotIn('<footer', await self.visit(await self.shop(theme={}), 'old'))

    async def test_the_short_footer_shows_the_pages_and_the_legal_numbers(self):
        body = await self.visit(await self.shop(show=ALL, variant='stacked'), 'new')
        for words in ("https://www.facebook.com/alnour", "https://instagram.com/alnour", "سجل تجاري", "55123", "123-456-789"):
            self.assertIn(words, body)
