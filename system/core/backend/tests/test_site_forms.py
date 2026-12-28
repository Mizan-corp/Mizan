"""A visitor's form, how to reach the shop, and the page that isn't there (ADR-021, PLAN M1-23c):
site/form_posts.py, the `form`, `contact` and `empty-state` sections, site/not_found.py."""
import copy
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import form_posts, not_found, shop_details  # noqa: E402
from app.platform.site.assemble import PageRender, render_page  # noqa: E402
from app.platform.site.gallery import CONTACTS, DETAILS  # noqa: E402
from app.platform.site.sections import registry  # noqa: E402

TYPES = registry().types
FORM = TYPES['form'].fixtures[1]
CONTENT = FORM['content']
GOOD = {'i_fname': ' منى ', 'i_fphone': '٠١٠ ١٢٣٤ ٥٦٧٨', 'i_femail': '', 'i_fsubject': 'سؤال', 'i_ftopic': 'i_orepair',
        'i_fdate': '2027-01-03', 'i_fmessage': 'سطر\r\nوسطر', 'i_fagree': 'yes'}


def section(type_id, variant=None, settings=None, **content):
    s = copy.deepcopy(TYPES[type_id].fixtures[1])
    s['variant'] = variant or s['variant']
    s['settings'].update(settings or {})
    s['content'].update(content)
    return s


def draw(s, lang='ar', kind='page', details=DETAILS, home='/', **page):
    p = PageRender(lang=lang, languages=('ar', 'en'), contacts=CONTACTS, details=details, path='/x',
                   form_base='/forms/shop/contact', **{'served': None, **page})
    doc = {'schema': 2, 'kind': kind, 'sections': [s]}
    if kind == 'template':
        doc['template'] = 'not-found'
    return render_page(doc, p, types=TYPES, home=home, title={'ar': 'تواصل معنا', 'en': 'Contact'}, site={'identity': {'name': {'ar': 'متجر'}}})


def main_of(html):
    return html.split('<main')[1].split('</main>')[0]


def without(content, *kinds):
    return {**content, 'fields': [f for f in content['fields'] if f['kind'] not in kinds]}


class WhatIsKeptTests(unittest.TestCase):
    def test_the_inboxs_own_names_and_every_other_field_with_its_label(self):
        payload, state = form_posts.read(CONTENT, GOOD)
        self.assertTrue(state.sent)
        self.assertEqual({k: payload[k] for k in ('name', 'phone', 'email', 'message')},
                         {'name': 'منى', 'phone': '+201012345678', 'email': '', 'message': 'سطر\nوسطر'})
        self.assertEqual([(f['label']['en'], f['value']) for f in payload['fields']], [
            ('Subject', 'سؤال'), ('What is it about?', {'ar': 'تصليح', 'en': 'A repair'}), ('A day that suits you', '2027-01-03'),
            ('You may call me on this number', True)])

    def test_an_empty_extra_field_is_not_kept_but_a_box_left_empty_is_an_answer(self):
        payload, _ = form_posts.read(CONTENT, {**GOOD, 'i_fsubject': '', 'i_ftopic': '', 'i_fdate': '', 'i_fagree': None})
        self.assertEqual([(f['kind'], f['value']) for f in payload['fields']], [('consent', False)])

    def test_a_second_field_of_a_kind_is_kept_with_its_label(self):
        twice = {**CONTENT, 'fields': [*CONTENT['fields'], {'id': 'i_fmore', 'kind': 'phone', 'label': {'ar': 'رقم تاني'}}]}
        payload, _ = form_posts.read(twice, {**GOOD, 'i_fmore': '01112345678'})
        self.assertEqual(payload['phone'], '+201012345678')
        self.assertEqual(payload['fields'][-1]['value'], '+201112345678')

    def test_a_control_character_never_reaches_the_database(self):
        self.assertEqual(form_posts.read(CONTENT, {**GOOD, 'i_fname': 'من\x00ى'})[0]['name'], 'منى')

    def test_the_whole_message_in_words(self):
        payload, _ = form_posts.read(CONTENT, GOOD)
        self.assertEqual(form_posts.message_text(payload, 'en').split('\n'), [
            'سطر', 'وسطر', 'Subject: سؤال', 'What is it about?: A repair', 'A day that suits you: 2027-01-03',
            'You may call me on this number: Yes'])
        self.assertEqual(form_posts.message_text({'message': 'قديمة'}, 'ar'), 'قديمة')
        self.assertEqual(form_posts.message_text(None, 'ar'), '')


class WhatIsRefusedTests(unittest.TestCase):
    def refused(self, content=CONTENT, **posted):
        payload, state = form_posts.read(content, {**GOOD, **posted})
        self.assertEqual(payload, {})
        return dict(state.errors)

    def test_each_problem_at_its_field_and_every_word_kept(self):
        payload, state = form_posts.read(CONTENT, {**GOOD, 'i_fname': '', 'i_fphone': '0123', 'i_femail': 'x', 'i_fdate': '2027-02-31',
                                                   'i_ftopic': 'i_other'})
        self.assertEqual(payload, {})
        self.assertEqual(state.errors, {'i_fname': 'required', 'i_fphone': 'invalid', 'i_femail': 'invalid',
                                        'i_ftopic': 'invalid', 'i_fdate': 'invalid'})
        self.assertEqual((state.values['i_fphone'], state.values['i_fmessage']), ('0123', 'سطر\nوسطر'))

    def test_the_phone_or_the_email_one_is_needed(self):
        self.assertEqual(self.refused(i_fphone='', i_femail=''), {'i_fphone': 'one_of'})
        self.assertTrue(form_posts.read(CONTENT, {**GOOD, 'i_fphone': '', 'i_femail': 'a@example.com'})[1].sent)
        # One of them alone, or one that is required anyway, follows its own setting.
        self.assertTrue(form_posts.read(without(CONTENT, 'email'), {**GOOD, 'i_fphone': ''})[1].sent)
        needed = {**CONTENT, 'fields': [{**f, 'required': f['required'] if 'required' in f else f['kind'] == 'email'} for f in CONTENT['fields']]}
        self.assertEqual(self.refused(needed), {'i_femail': 'required'})

    def test_a_number_the_country_does_not_take(self):
        for raw in ('0623334444', '+14155550100', '01312345678'):
            self.assertEqual(self.refused(i_fphone=raw), {'i_fphone': 'invalid'}, raw)

    def test_too_long_is_said_and_not_cut(self):
        self.assertEqual(self.refused(i_fmessage='س' * 2001), {'i_fmessage': 'too_long'})
        # A browser counts a line break as one letter and sends two.
        self.assertTrue(form_posts.read(CONTENT, {**GOOD, 'i_fmessage': 'س' * 999 + '\r\n' + 'س' * 1000})[1].sent)

    def test_a_box_that_must_be_ticked(self):
        must = {**CONTENT, 'fields': [{**f, 'required': f['kind'] == 'consent'} for f in CONTENT['fields']]}
        self.assertEqual(self.refused(must, i_fagree=''), {'i_fagree': 'required'})

    def test_a_list_with_nothing_to_choose_is_neither_drawn_nor_asked_for(self):
        empty = {**CONTENT, 'fields': [{'id': 'i_fnone', 'kind': 'choice', 'label': {'ar': 'س'}, 'required': True}]}
        self.assertEqual(form_posts.fields_of(empty), [])
        self.assertTrue(form_posts.read(empty, {})[1].sent)


class FormPageTests(unittest.TestCase):
    def test_it_works_without_script(self):
        html = main_of(draw(section('form'), lang='en'))
        self.assertIn('method="post" action="/forms/shop/contact/s_formfixture?lang=en"', html)
        for f in CONTENT['fields']:
            self.assertIn(f'name="{f["id"]}"', html)
        self.assertRegex(html, r'<input class="mz-input" type="tel" inputmode="tel" autocomplete="tel" dir="ltr"[^>]* maxlength="40"')
        self.assertRegex(html, r'type="email" inputmode="email" autocomplete="email"')
        self.assertIn('name="website" tabindex="-1" autocomplete="off"', html)
        self.assertNotIn('<script', html)

    def test_every_control_has_its_label_and_a_place_for_its_problem(self):
        for variant in ('stacked', 'side-title-card', 'beside-contact'):
            html = main_of(draw(section('form', variant)))
            ids = re.findall(r'<(?:input|textarea|select)[^>]* id="([^"]+)"', html)
            self.assertEqual(len(ids), len(CONTENT['fields']), variant)
            for i in ids:
                self.assertTrue(f'for="{i}"' in html or i.endswith('i_fagree'), i)
                self.assertIn(f'id="{i}-error" hidden', html)

    def test_what_is_optional_is_said_and_one_of_two_is_explained_once(self):
        html = main_of(draw(section('form')))
        self.assertEqual(html.count('(اختياري)'), 3)  # the subject, the topic, the day
        self.assertEqual(html.count('واحد منهم يكفي'), 1)
        self.assertEqual(html.count('aria-describedby="s_formfixture-reach"'), 2)
        self.assertNotIn('واحد منهم يكفي', main_of(draw(section('form', fields=without(CONTENT, 'email')['fields']))))

    def test_the_browser_gets_the_same_rules_and_words(self):
        html = main_of(draw(section('form')))
        self.assertIn('data-mz-needed="اكتب اسمك."', html)
        self.assertIn('data-mz-wrong="اكتب رقم موبايل مصري، زي 01012345678."', html)
        self.assertIn('{&#34;cc&#34;: &#34;20&#34;', html)
        self.assertIn('data-mz-one-of="i_fphone i_femail"', html)
        self.assertIn('forms', re.search(r'data-mz-runtime="([^"]*)"', draw(section('form')))[1].split())

    def test_sent_back_with_each_problem_at_its_field_and_the_words_kept(self):
        _, state = form_posts.read(CONTENT, {**GOOD, 'i_fname': '', 'i_fphone': '"><b>0123'})
        html = main_of(draw(section('form'), forms={'s_formfixture': state}))
        self.assertNotIn('<b>0123', html)
        self.assertIn('value="&#34;&gt;&lt;b&gt;0123"', html)
        self.assertRegex(html, r'id="s_formfixture-i_fname"[^>]* aria-invalid="true" autofocus aria-describedby="s_formfixture-i_fname-error"')
        self.assertEqual(html.count(' autofocus'), 1)
        self.assertRegex(html, r'aria-describedby="s_formfixture-reach s_formfixture-i_fphone-error"')
        self.assertIn('>اكتب اسمك.</p>', html)
        self.assertRegex(html, r'role="alert">راجع الخانات')
        self.assertIn('سطر\nوسطر</textarea>', html)
        self.assertRegex(html, r'<option value="i_orepair" selected>')
        self.assertIn(' checked>', html)

    def test_sent_shows_the_owners_thanks_in_the_forms_place(self):
        html = main_of(draw(section('form'), forms={'s_formfixture': form_posts.State(sent=True)}))
        self.assertRegex(html, r'id="s_formfixture-sent" role="status" tabindex="-1">')
        self.assertIn('وصلتنا رسالتك', html)
        self.assertNotIn('<form', html)

    def test_a_preview_posts_nowhere(self):
        p = PageRender(lang='ar', languages=('ar', 'en'))
        html = render_page({'schema': 2, 'kind': 'page', 'sections': [section('form')]}, p, types=TYPES)
        self.assertNotIn(' action="', main_of(html))
        self.assertIn('type="button"', main_of(html))

    def test_a_label_missing_in_a_language_never_leaves_a_control_without_a_name(self):
        html = main_of(draw(section('form', fields=[{'id': 'i_fonly', 'kind': 'text', 'label': {'en': 'Only English'}}])))
        self.assertIn('Only English', html)


class ReachTheShopTests(unittest.TestCase):
    def test_only_what_the_profile_shows_in_the_owners_order(self):
        kinds = [f['kind'] for f in shop_details.facts(DETAILS, ['email', 'phone', 'hours'])]
        self.assertEqual(kinds, ['email', 'phone'])
        self.assertEqual([f['kind'] for f in shop_details.facts(DETAILS)], ['phone', 'whatsapp', 'email', 'address', 'socials'])
        self.assertEqual(shop_details.facts({}), [])

    def test_every_layout_draws_the_same_facts(self):
        for variant in ('info-tiles', 'help-panel', 'quick-cards'):
            html = main_of(draw(section('contact', variant)))
            for words in ('tel:01000000000', 'https://wa.me/201000000000', 'mailto:shop@example.com', 'شارع التحرير',
                          'https://maps.google.com/', 'السبت – الخميس', 'facebook.com/example', 'instagram.com/example'):
                self.assertEqual(html.count(words), 1, (variant, words))

    def test_with_nothing_to_show_there_is_no_empty_band(self):
        bare = section('contact')
        bare['content'] = {}
        self.assertNotIn('mz-s--contact', draw(bare, details={}))

    def test_the_form_beside_them_stands_alone_without_any(self):
        html = main_of(draw(section('form', 'beside-contact')))
        self.assertIn('mz-facts--column', html)
        self.assertRegex(html, r'mz-fact--email.*?mz-fact-below.*?facebook')  # the shop's pages sit under its email
        self.assertNotIn('mz-fact--socials', html)
        alone = main_of(draw(section('form', 'beside-contact', hours=[]), details={}))
        self.assertIn('mz-form-beside--alone', alone)
        self.assertNotIn('mz-facts', alone)


class NotFoundTests(unittest.TestCase):
    def test_the_platforms_own_can_be_published_as_it_is(self):
        from app.platform.site.documents import document_problems
        doc, titles = not_found.default_document()
        self.assertEqual(document_problems(doc, kind='template', template='not-found', types=TYPES, site_languages=('ar', 'en'), publish=True), [])
        self.assertEqual(set(titles), {'ar', 'en'})

    def test_its_title_is_the_pages_h1_and_links_lead_only_to_what_the_site_has(self):
        doc, _ = not_found.default_document()
        html = main_of(draw(doc['sections'][0], kind='template', served=frozenset({'shop'})))
        self.assertRegex(html, r'<h1 class="mz-empty-title"[^>]*>الصفحة غير موجودة</h1>')
        self.assertIn('>404</p>', html)
        self.assertIn('href="/shop"', html)
        self.assertIn('href="/"', html)
        self.assertNotIn('/book', html)
        self.assertNotIn('href="/"', main_of(draw(doc['sections'][0], kind='template', served=frozenset({'shop'}), home=None)))

    def test_another_notice_of_the_site(self):
        doc, titles = not_found.notice_document({'ar': ('استنى', 'شوية'), 'en': ('Wait', 'A little')}, 'Clock', [])
        self.assertEqual(titles, {'ar': 'استنى', 'en': 'Wait'})
        html = main_of(draw(doc['sections'][0], kind='template', lang='en'))
        self.assertIn('>Wait</h1>', html)
        self.assertNotIn('404', html)


class RequestBoxTests(unittest.TestCase):
    """`request-form`: what the shop doesn't have, asked for in one line."""

    def test_the_whatsapp_button_names_the_field_it_takes_along(self):
        html = main_of(draw(section('request-form')))
        carried = re.search(r'<a class="mz-link mz-link--whatsapp mz-tap" href="https://wa\.me/[^"]+" rel="noopener" data-mz-carry="([^"]+)"', html)[1]
        self.assertRegex(html, rf'<input(?=[^>]* type="text")[^>]* id="{re.escape(carried)}"')

    def test_without_a_whatsapp_number_the_request_can_still_be_sent(self):
        s = section('request-form')
        p = PageRender(lang='ar', languages=('ar', 'en'), contacts={}, details=DETAILS, path='/x', form_base='/forms/shop/contact', served=None)
        html = main_of(render_page({'schema': 2, 'kind': 'page', 'sections': [s]}, p, types=TYPES, home='/', title={'ar': 'س'},
                                   site={'identity': {'name': {'ar': 'متجر'}}}))
        self.assertNotIn('mz-link--whatsapp', html)
        self.assertIn('<form class="mz-form" method="post"', html)

    def test_an_example_is_shown_inside_the_field_in_the_pages_language(self):
        self.assertIn('placeholder="e.g. 8 GB laptop RAM"', draw(section('request-form'), lang='en'))


if __name__ == '__main__':
    unittest.main()
