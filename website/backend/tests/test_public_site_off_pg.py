"""A site whose owner switched «الموقع الإلكتروني» off (QA, 29 December 2026: it still took an order), the whole app
over a real, migrated Postgres: every address of it answers with one plain page and takes nothing, and switching the
module on brings the site back as it was.
"""
import json
import unittest
import uuid

from tests import test_public_checkout_refused_pg as shop

CLOSED, PHONE = 'الموقع مقفول دلوقتي', '01012340000'
A_PAGE = {'accept': 'text/html,application/xhtml+xml'}
NODE = 'n_abcdef0123'
# What a visitor's browser sends each address that takes something. A new one needs its own here.
SENT = {
    '/cart/{slug}/{page_path}/add': {'product': '', 'qty': '1'},
    '/cart/{slug}/{page_path}/set': {'product': '', 'qty': '1'},
    '/cart/{slug}/{page_path}/checkout': shop.TYPED,
    '/forms/{slug}/{page_path}/{node_id}': {'name': 'منى', 'message': 'عندكم توصيل؟'},
    '/requests/{slug}/{page_path}/{node_id}': {'name': 'منى', 'phone': '01012345678'},
    '/track/{slug}/{page_path}': {'code': 'MNT-7K3Q9X2M', 'phone': '01012345678'},
    '/track/{slug}/{page_path}/answer': {'token': 'x' * 32, 'answer': 'approved'},
    '/account/{slug}/{page_path}/code': {'phone': '01012345678'},
    '/account/{slug}/{page_path}/verify': {'phone': '01012345678', 'code': '123456'},
    '/account/{slug}/{page_path}/signout': {},
    '/account/{slug}/{page_path}/delete': {'confirm': 'yes'},
    '/account/{slug}/{page_path}/address/save': {'label': 'البيت', 'recipient': 'منى', 'phone': '01012345678', 'address': 'السويس'},
    '/account/{slug}/{page_path}/address/delete': {'id': str(uuid.uuid4())},
    '/account/{slug}/{page_path}/address/default': {'id': str(uuid.uuid4())},
    '/account/{slug}/{page_path}/wishlist/add': {'product': ''},
    '/account/{slug}/{page_path}/wishlist/remove': {'product': ''},
}


@unittest.skipUnless(shop.DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class SiteOffTests(shop.Shop):
    async def modules(self, *names):
        await self.sql("UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :t", m=json.dumps(names))

    async def close(self):
        await self.modules('inventory', 'storefront')

    async def drop(self, shop_id):
        await self.sql("DELETE FROM tenants WHERE id = :o", o=shop_id)

    async def show_phone(self):
        for key, value in (('store_phone', PHONE), ('business_profile', json.dumps({'values': {}, 'show': {'phone': True}}))):
            await self.sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)", k=key, v=value)

    async def carts(self):
        return await self.sql("SELECT items::text FROM site_carts WHERE tenant_id = :t")

    def assert_closed(self, res, path):
        self.assertEqual(res.status_code, 503, path)
        self.assertIn(CLOSED, res.text, path)
        for name in self.p:
            self.assertNotIn(name, res.text, path)

    async def test_every_page_says_it_is_closed_and_comes_back_as_it_was(self):
        await self.show_phone()
        async with self.client() as c:
            before = {path: (await c.get(path, headers=A_PAGE)).status_code for path in ('/', '/cart', '/checkout', '/nothing', '/product/x')}
            self.assertEqual((before['/'], before['/cart'], before['/nothing']), (200, 200, 404))
            await self.close()
            for path in (*before, '/en', '/site/' + self.slug, f'/site/{self.slug}/cart', f'/site/{self.slug}/a/b/c'):
                res = await c.get(path, headers=A_PAGE, follow_redirects=True)
                self.assertEqual(res.status_code, 503, path)
                self.assertIn(f'href="tel:{PHONE}"', res.text, path)
                self.assertIn('The site is closed right now' if path == '/en' else CLOSED, res.text, path)
                self.assertEqual((res.headers['cache-control'], res.headers['x-robots-tag']), ('private, no-store', 'noindex, nofollow'))
            self.assertEqual((await c.get('/robots.txt')).text, 'User-agent: *\nDisallow: /\n')
            self.assertEqual((await c.get('/sitemap.xml')).status_code, 404)

            await self.modules('inventory', 'storefront', 'website')
            for path, status in before.items():
                self.assertEqual((await c.get(path, headers=A_PAGE)).status_code, status, path)

    async def test_no_phone_is_given_when_the_shop_shows_none(self):
        await self.sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'store_phone', :v)", v=PHONE)
        await self.close()
        async with self.client() as c:
            page = (await c.get('/', headers=A_PAGE)).text
        self.assertIn(CLOSED, page)
        self.assertNotIn(PHONE, page)
        self.assertNotIn('tel:', page)

    async def test_it_says_whose_site_it_is(self):
        """By the name and logo the site shows, in the page's language; one that never had a name has the shop's own."""
        async def said(lang='ar'):
            async with self.client() as c:
                res = await c.get('/en' if lang == 'en' else '/', headers=A_PAGE)
            self.assert_closed(res, lang) if lang == 'ar' else self.assertEqual(res.status_code, 503)
            title = res.text.split('<title>')[1].split('</title>')[0]
            head = res.text.split('<main>')[1].split('<span>')[0]
            return title, head

        async def theme(header):
            await self.sql("UPDATE site_activation SET theme = CAST(:h AS jsonb) WHERE tenant_id = :t", h=json.dumps({'header': header}))

        logo, other = f'/uploads/t/{self.t}/logo/logo-1.png', f'/uploads/t/{self.t}/logo/logo-2.png'
        await self.close()
        await theme({'brand': 'صيدلية <الشفاء>', 'brand_labels': {'ar': 'صيدلية <الشفاء>', 'en': 'Shifa'}, 'logo': logo})
        self.assertEqual(await said(), (f'صيدلية &lt;الشفاء&gt; · {CLOSED}',
                                        f'<header><img src="{logo}" alt=""><div dir="auto">صيدلية &lt;الشفاء&gt;</div></header>'))
        title, head = await said('en')
        self.assertEqual(title, 'Shifa · The site is closed right now')
        self.assertIn('>Shifa<', head)
        # A logo from anywhere but the shop's own files is no logo.
        for bad in ('https://elsewhere.example/a.png', '/uploads/../a.png', 'javascript:alert(1)'):
            await theme({'brand': 'صيدلية', 'logo': bad})
            self.assertEqual((await said())[1], '<header><div dir="auto">صيدلية</div></header>', bad)
        # Neither name nor logo on the site: the name on the shop's papers, else the workspace's own.
        await theme({})
        name = (await self.sql("SELECT name FROM tenants WHERE id = :t"))[0][0]
        self.assertEqual(await said(), (f'{name} · {CLOSED}', f'<header><div dir="auto">{name}</div></header>'))
        await self.sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'company_name_en', 'Papers')")
        self.assertIn('>Papers<', (await said('en'))[1])
        # A site built from sections says it in its own document.
        await self.sql("INSERT INTO site_pages (tenant_id, kind, status, published_tree) VALUES (:t, 'site', 'published', CAST(:d AS jsonb))",
                       d=json.dumps({'schema': 2, 'identity': {'name': {'ar': 'الشفاء', 'en': 'Al Shifa'}, 'logo': {'file': other}}}))
        self.assertEqual((await said())[1], f'<header><img src="{other}" alt=""><div dir="auto">الشفاء</div></header>')
        self.assertIn('>Al Shifa<', (await said('en'))[1])

    async def test_no_address_takes_anything(self):
        paths = {r.path for r in self.app.routes if '{slug}' in getattr(r, 'path', '') and 'POST' in getattr(r, 'methods', ())}
        self.assertEqual(paths, set(SENT), 'a public address that takes something: say what a visitor sends it')
        async with self.client() as c:
            await self.fill(c, mouse=1)
            cart = await self.carts()
            await self.close()
            for path in sorted(paths):
                sent = {**SENT[path]}
                if 'product' in sent:
                    sent['product'] = str(self.p[shop.CABLE])
                at = path.format(slug=self.slug, page_path='cart', node_id=NODE)
                self.assert_closed(await c.post(at, data=sent, headers=A_PAGE), path)
            # A script gets the same answer as data.
            res = await c.post(f'/cart/{self.slug}/cart/add', data={'product': str(self.p[shop.CABLE]), 'qty': '1'},
                               headers={'accept': 'application/json'})
            self.assertEqual(res.status_code, 503)
            self.assertEqual(res.json(), {'detail': 'The site is closed right now', 'said': {'ar': CLOSED, 'en': 'The site is closed right now'}})
            self.assertEqual(await self.orders(), [])
            self.assertEqual(await self.carts(), cart)

    async def test_a_page_another_shop_left_on_the_address_decides_nothing(self):
        """A site has a row for each of its pages, and the address in a row isn't tied to the shop that has it now."""
        other = uuid.uuid4()
        self.addAsyncCleanup(self.drop, other)
        await self.sql("INSERT INTO tenants (id, name, slug) VALUES (:o, 'محل تاني', :s)", o=other, s=f'{self.slug}-b')
        for page in ('a-page', 'zz-page'):  # one read before the shop's own, and one after
            await self.sql("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled) VALUES (:o, :h, :s, :p, true)",
                           o=other, h=self.host, s=self.slug, p=page)
        shut = ('inventory', 'storefront')
        for mine, theirs, status in (((*shut, 'website'), shut, 200), (shut, (*shut, 'website'), 503)):
            await self.modules(*mine)
            await self.sql("UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :o", m=json.dumps(theirs), o=other)
            async with self.client() as c:
                got = {path: (await c.get(path, headers=A_PAGE)).status_code for path in ('/', '/cart', '/nothing', '/a-page')}
            missing = 404 if status == 200 else 503
            self.assertEqual(got, {'/': status, '/cart': status, '/nothing': missing, '/a-page': missing})
        await self.drop(other)

    async def test_a_site_its_owner_closed_says_the_same_and_opens_only_for_him(self):
        from app.platform.site import closing, passes, tryout

        async def owner(value):
            await self.sql("DELETE FROM store_settings WHERE tenant_id = :t AND key = :k", k=closing.KEY)
            await self.sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)", k=closing.KEY, v=value)
        await self.show_phone()
        await owner(closing.CLOSED)
        async with self.client() as c, self.client() as his:
            for path in ('/', '/cart', '/nothing', '/en'):
                res = await c.get(path, headers=A_PAGE, follow_redirects=True)
                self.assertEqual(res.status_code, 503, path)
                self.assertIn(f'href="tel:{PHONE}"', res.text, path)
            res = await c.post(f'/cart/{self.slug}/cart/add', data={'product': str(self.p[shop.CABLE]), 'qty': '1'}, headers=A_PAGE)
            self.assert_closed(res, 'a visitor adding to the cart')
            self.assertEqual(await self.carts(), [])
            # The try-out's link opens it in the owner's browser: to look at, and nothing can be sent from there.
            link = passes.issue(tryout.LINK, self.t, 60)
            self.assertEqual((await c.get(f'/_try/{passes.issue(tryout.LINK, uuid.uuid4(), 60)}', headers=A_PAGE)).status_code, 503)
            his.cookies.set(tryout.COOKIE, passes.issue(tryout.KEPT, self.t, 60))
            self.assertEqual((await his.get(f'/_try/{link}', headers=A_PAGE)).status_code, 303)
            self.assertEqual((await his.get('/', headers=A_PAGE)).status_code, 200)
            self.assertIn('موقعك مقفول للزوار', (await his.get('/', headers=A_PAGE)).text)
            # An order or a message from there would be a real one: refused here, and the page says why.
            for path, sent in SENT.items():
                sent = {**sent, **({'product': str(self.p[shop.CABLE])} if 'product' in sent else {})}
                at = path.format(slug=self.slug, page_path='cart', node_id=NODE)
                res = await his.post(at, data=sent, headers=A_PAGE)
                self.assertEqual(res.status_code, 503, path)
                self.assertIn('موقعك مقفول، فمفيش حاجة اتبعتت', res.text, path)
                self.assertIn('href="/">ارجع للتجربة', res.text, path)
                res = await his.post(at, data=sent, headers={'accept': 'application/json'})
                self.assertEqual(res.status_code, 503, path)
                self.assertTrue(res.json()['said']['en'].startswith('Your site is closed, so nothing was sent.'), path)
            self.assertEqual((await self.orders(), await self.carts()), ([], []))
            self.assertEqual(await self.sql('SELECT id FROM site_form_submissions WHERE tenant_id = :t'), [])
            self.assertEqual((await c.get('/', headers=A_PAGE)).status_code, 503)
            await self.close()  # the module is off as well: then nobody sees it
            self.assertEqual((await his.get('/', headers=A_PAGE)).status_code, 503)
            await self.modules()
            await owner('false')
            self.assertEqual((await c.get('/', headers=A_PAGE)).status_code, 200)

    async def test_a_shop_that_never_chose_its_modules_keeps_its_site(self):
        await self.modules()
        async with self.client() as c:
            self.assertEqual((await c.get('/', headers=A_PAGE)).status_code, 200)


if __name__ == '__main__':
    unittest.main()
