"""«فورم التواصل مفيهوش خانة موبايل: ضيفها؟» against a real migrated Postgres (owner trial round 6).

A site published with a contact form made before kits asked for a phone (as Wirya's is):
- the publish checklist and «اللي وصلك من موقعك» name it;
- one tap turns the optional phone field on in the page's draft only (snapshotted first, audited),
  leaves a one-line request band alone, and the public page keeps its form until «انشر»;
- both then say it waits for «انشر»; a second tap is a 409; after «انشر» the public form asks for
  a phone and neither says anything more.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (see test_simple_publish_pg.py).
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_simple_menu_pg as base

BAND = {'id': 'n_band00001', 'type': 'form', 'settings': {'desktop': {'layout': 'inline'}},
        'content': {'ar': {'message_label': 'عايز إيه؟', 'submit_label': 'ابعت'}}}


def forms(tree):
    out = []

    def walk(node):
        if node.get('type') == 'form':
            out.append(node)
        for child in node.get('children') or []:
            walk(child)
    walk(tree)
    return out


def parent(tree, node_id):
    for child in tree.get('children') or []:
        if child.get('id') == node_id:
            return tree
        found = parent(child, node_id)
        if found is not None:
            return found
    return None


class ContactPhoneTests(base.LiveMenuTests):
    test_menu_draft_join_conflict_and_translations = None

    async def page(self, slug):
        pages = {p['slug']: p for p in (await self.ok('GET', '/site/pages'))['items']}
        return await self.ok('GET', f"/site/pages/{pages[slug]['id']}")

    async def test_the_old_contact_form_gets_its_phone_field(self):
        await self.build()
        # The live contact form as sites built before #439 have it: no phone, plus a request band.
        contact = await self.page('contact')
        tree = contact['draft_tree']
        form = forms(tree)[0]
        form['settings']['desktop']['field_phone'] = False
        form['settings']['mobile'] = {'field_phone': False}
        parent(tree, form['id'])['children'].append(BAND)
        await self.ok('PUT', f"/site/pages/{contact['id']}/draft", {'tree': tree})
        self.assertEqual((await self.press()).status_code, 200)

        view = await self.ok('GET', '/site/simple/publish')
        item = next(i for i in view['checklist'] if i['id'] == 'contact_phone')
        self.assertEqual((item['ok'], item['level'], item['count'], item['draft']), (False, 'can_wait', 1, False))
        self.assertEqual(item['fix'], {'kind': 'action', 'action': 'contact_phone'})
        today = await self.ok('GET', '/site/simple/today')
        self.assertEqual(today['suggestions'], [{'id': 'contact_phone', 'count': 1, 'pages': 1, 'draft': False,
                                                 'page': contact['titles']}])

        stale = await self.call('POST', '/site/simple/contact-phone', {'state_token': '0' * 64})
        self.assertEqual(stale.status_code, 409)
        after = await self.ok('POST', '/site/simple/contact-phone', {'state_token': view['state_token']})
        item = next(i for i in after['checklist'] if i['id'] == 'contact_phone')
        self.assertEqual((item['ok'], item['draft'], item['fix']), (True, True, None))
        self.assertIn('contact', [p['slug'] for p in after['pending']])

        contact = await self.page('contact')
        form, band = forms(contact['draft_tree'])
        self.assertEqual((form['settings']['desktop']['field_phone'], form['settings']['mobile']), (True, {}))
        self.assertEqual(band, BAND)
        self.assertFalse(forms(contact['published_tree'])[0]['settings']['desktop']['field_phone'])
        rows = await self.rows_of("SELECT count(*) AS n FROM site_page_draft_snapshots WHERE page_id = :p", contact['id'])
        self.assertGreaterEqual(rows[0]['n'], 1)
        audit = await self.rows_of("SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'site_simple_contact_phone'")
        self.assertEqual(json.loads(audit[0]['details'])['pages'], ['contact'])

        # «اللي وصلك» says it waits for «انشر»; the tap with no list token (as it sends) is a 409 now.
        today = await self.ok('GET', '/site/simple/today')
        self.assertTrue(today['suggestions'][0]['draft'])
        self.assertEqual((await self.call('POST', '/site/simple/contact-phone', {})).status_code, 409)

        self.assertEqual((await self.press()).status_code, 200)
        contact = await self.page('contact')
        self.assertTrue(forms(contact['published_tree'])[0]['settings']['desktop']['field_phone'])
        view = await self.ok('GET', '/site/simple/publish')
        self.assertNotIn('contact_phone', [i['id'] for i in view['checklist']])
        self.assertEqual((await self.ok('GET', '/site/simple/today'))['suggestions'], [])

    async def rows_of(self, sql, page_id=None):
        from sqlalchemy import text
        async with self.engine.connect() as conn:
            import uuid
            res = await conn.execute(text(sql), {'t': self.tid, 'p': uuid.UUID(page_id) if page_id else None})
            return [dict(r._mapping) for r in res]


if __name__ == '__main__':
    unittest.main()
