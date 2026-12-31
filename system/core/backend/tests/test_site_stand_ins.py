"""Words of ours in a customer's place (site/stand_ins.py): what stops publishing a page, and what a visitor never gets."""
import copy
import json
import os
import sys
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import stand_ins  # noqa: E402
from app.platform.site.sections import registry  # noqa: E402
from app.platform.site.simple import sections as ready  # noqa: E402

HIS = 'الجهاز رجع زي الجديد، وقالوا لي السعر الأول'


def older(count=2):
    """An older page: a heading and a line of the shop's, then the reviews section as «ضيف قسم» makes it."""
    p = {'id': 'n_line0001', 'type': 'text', 'settings': {}, 'content': {'ar': {'html': '<p>كلام المحل</p>'}, 'en': {'html': '<p>The shop</p>'}}}
    row = {'id': 'n_cols0001', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_colm0001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [p]}]}
    return {'id': 'n_root0001', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        row, *ready.build('reviews', {'count': count}, {'languages': ('ar', 'en'), 'activity': 'retail'})]}


def cards(tree):
    return tree['children'][-1]['children']


def write(card, quote=None, name=None, langs=('ar', 'en')):
    for leaf, words in zip(card['children'], (quote, name), strict=True):
        for lang in langs if words else ():
            leaf['content'][lang]['html'] = f'<p>{words}</p>'


def new(*items, title=True):
    head = {'title': {'ar': 'قالوا عننا', 'en': 'What customers say'}} if title else {}
    return {'schema': 2, 'kind': 'page', 'template': None, 'sections': [
        {'id': 's_other00001', 'type': 'rich-text', 'content': {'body': {'ar': '<p>كلام المحل</p>'}}},
        {'id': 's_reviews001', 'type': 'reviews', 'content': {**head, 'items': list(items)}}]}


def item(n, quote=stand_ins.QUOTE, name=stand_ins.NAME):
    return {'id': f'i_said{n:02d}', **{k: {lang: words for lang, words in zip(('ar', 'en'), v, strict=True) if words} for k, v in (('quote', quote), ('name', name))}}


def test_a_ready_made_reviews_section_stops_publishing_and_never_reaches_a_visitor():
    tree = older()
    before = copy.deepcopy(tree)
    assert stand_ins.added(tree) == [({'ar': 'قالوا عننا', 'en': 'What customers say'}, None)]
    assert stand_ins.shown(tree)['children'] == before['children'][:1]  # its heading goes with it
    assert tree == before
    said = stand_ins.refusal(stand_ins.added(tree)[0][0])
    assert 'قسم «قالوا عننا»' in said and 'امسح القسم' in said
    page = new(item(1), item(2))
    assert stand_ins.added(page) == [({'ar': 'قالوا عننا', 'en': 'What customers say'}, 1)]
    assert [s['type'] for s in stand_ins.shown(page)['sections']] == ['rich-text']
    assert 'الصفحة' in stand_ins.refusal(stand_ins.added(new(item(1), title=False))[0][0])


def test_a_customers_own_words_go_out_as_they_are():
    tree = older()
    for card, name in zip(cards(tree), ('منى', 'كريم'), strict=True):
        write(card, HIS, name)
    assert stand_ins.added(tree) == [] and stand_ins.shown(tree) is tree
    page = new(item(1, (HIS, None), ('منى', None)), item(2, (None, 'Fast and honest. The detail made all the difference.'), (None, 'Tom')))
    assert stand_ins.added(page) == [] and stand_ins.shown(page) is page


def test_one_card_left_as_an_example_stops_it_and_only_the_others_are_shown():
    tree = older(3)
    write(cards(tree)[0], HIS, 'منى')
    write(cards(tree)[1], HIS)  # the words are his, the name is still ours
    assert len(stand_ins.added(tree)) == 1
    seen = json.dumps(stand_ins.shown(tree), ensure_ascii=False)
    assert seen.count(HIS) == 4 and 'اسم العميل' not in seen and 'اكتب هنا' not in seen
    row = stand_ins.shown(tree)['children'][-1]
    assert row['settings']['desktop']['columns'] == len(row['children']) == 2
    page = new(item(1, (HIS, None), ('منى', None)), item(2, (HIS, None)), item(3))
    assert stand_ins.added(page) and [i['name'] for i in stand_ins.shown(page)['sections'][1]['content']['items']] == [{'ar': 'منى'}, {}]


def test_our_line_is_known_however_it_was_pasted():
    for words in ('اكتب هنا كلام العميل زي ما قاله', '«اكتب هنا <b>كلام</b> العميل زي ما قاله!»', 'اكْتب هنا كلام العميل  زي ما قاله 😊', "WRITE the customer's words here, as they said them"):
        assert stand_ins.added(new(item(1, (words, None), ('منى', None)))), words


def test_the_quotes_the_advanced_editor_made_up_are_ours_too():
    def card(*leaves):
        kids = [{'id': f'n_leaf{n:04d}', 'type': t, 'settings': {'desktop': {'level': 3}} if t == 'heading' else {},
                 'content': {'en': {'text' if t == 'heading' else 'html': words}}} for n, (t, words) in enumerate(leaves)]
        return {'id': 'n_root0001', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_cols0001', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
                {'id': 'n_colm0001', 'type': 'column', 'settings': {}, 'content': {}, 'children': kids}]}]}
    made = ('heading', '“The detail made all the difference.”')
    for under in ('<p>Customer name · Role</p>', '<p>Ahmed, Suez</p>'):
        assert stand_ins.added(card(made, ('text', under))), under
        assert stand_ins.shown(card(made, ('text', under)))['children'] == []
    assert stand_ins.added(card(('heading', '“They were quick.”'), ('text', '<p>Customer name · Role</p>')))
    assert not stand_ins.added(card(('heading', 'Good work starts with a different question.')))  # a headline, said by nobody


def test_a_page_that_is_out_with_them_goes_on_being_published():
    for tree, more in ((older(), older(3)), (new(item(1)), new(item(1), item(2)))):
        assert stand_ins.added(tree, copy.deepcopy(tree)) == []
        assert stand_ins.sections(tree) and stand_ins.added(more, None)
    live = new(item(1))
    assert stand_ins.added(new(item(1), item(2)), live)  # one more isn't out yet


def test_a_line_in_a_language_the_site_does_not_have_waits():
    page = new(item(1, (HIS, stand_ins.QUOTE[1]), ('منى', stand_ins.NAME[1])))
    assert stand_ins.added(page, None, ('ar', 'en')) and not stand_ins.added(page, None, ('ar',))
    assert stand_ins.QUOTE[1] not in json.dumps(stand_ins.shown(page), ensure_ascii=False)
    assert stand_ins.added(new(item(1, (None, stand_ins.QUOTE[1]), ('منى', None))), None, ('ar',))  # all there is, so it would be read


def test_every_ready_made_card_says_a_line_known_here():
    presets = registry().types['reviews'].presets
    assert presets
    for preset in presets:
        for said in preset['content']['items']:
            assert tuple(' '.join(said['quote'][k].replace('<p>', '').replace('</p>', '').split()) for k in ('ar', 'en')) == stand_ins.QUOTE
            assert tuple(said['name'][k] for k in ('ar', 'en')) == stand_ins.NAME
