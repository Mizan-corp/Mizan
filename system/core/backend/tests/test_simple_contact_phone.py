"""«فورم التواصل مفيهوش خانة موبايل: ضيفها؟» (owner trial round 6): the pure rules, no database."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def form(node_id, desktop, **devices):
    return {'id': node_id, 'type': 'form', 'settings': {'desktop': desktop, **devices}, 'content': {}}


def tree(*children):
    return {'id': 'n_root0001', 'type': 'section', 'settings': {}, 'content': {},
            'children': [{'id': 'n_col00001', 'type': 'column', 'settings': {}, 'content': {}, 'children': list(children)}]}


class ContactPhoneRules(unittest.TestCase):
    def test_which_forms_lack_the_phone_field(self):
        from app.platform.site.simple.contact_phone import forms_without_phone
        t = tree(form('n_old00001', {'field_name': True}), form('n_band0001', {'layout': 'inline'}),
                 form('n_new00001', {'field_name': True, 'field_phone': True}))
        self.assertEqual(forms_without_phone(t), ['n_old00001'])
        self.assertEqual(forms_without_phone(None), [])

    def test_the_field_goes_on_where_the_public_form_reads_it(self):
        from app.platform.site.simple.contact_phone import forms_without_phone, with_phone
        t = tree(form('n_old00001', {'field_name': True}, mobile={'field_phone': False, 'align': 'center'}),
                 form('n_band0001', {'layout': 'inline'}))
        out = with_phone(t)
        old, band = out['children'][0]['children']
        self.assertEqual(old['settings'], {'desktop': {'field_name': True, 'field_phone': True}, 'mobile': {'align': 'center'}})
        self.assertEqual(band, t['children'][0]['children'][1])
        self.assertEqual(forms_without_phone(out), [])
        self.assertEqual(forms_without_phone(t), ['n_old00001'])  # the input is untouched

    def test_the_survey_names_missing_forms_then_the_draft_waiting_for_publish(self):
        from app.platform.site.simple.contact_phone import survey, with_phone
        old = tree(form('n_old00001', {'field_name': True}))
        page = SimpleNamespace(status='published', slug='contact', titles={'ar': 'تواصل معنا', 'en': 'Contact'},
                               draft_tree=None, published_tree=old)
        archived = SimpleNamespace(status='archived', slug='old', titles={}, draft_tree=None, published_tree=old)
        self.assertEqual(survey([page, archived]), {'count': 1, 'pages': 1, 'draft': False,
                                                    'page': {'ar': 'تواصل معنا', 'en': 'Contact'}})
        page.draft_tree = with_phone(old)
        self.assertEqual(survey([page])['draft'], True)
        page.published_tree = page.draft_tree
        self.assertIsNone(survey([page]))


if __name__ == '__main__':
    unittest.main()
