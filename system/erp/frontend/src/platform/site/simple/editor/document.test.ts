import { describe, expect, it } from 'vitest';
import { drawn, duplicate, firstWords, isSectionsPage, move, newId, remove, withField, withWords, type SectionType, type SiteDocument } from './document';

const section = (id: string, more = {}) => ({
  id, type: 'faq', type_version: 1, variant: 'open', variant_phone: null, content: {}, settings: {}, show_on: ['phone', 'computer'] as const, languages: [], ...more,
});
const doc = (...sections: object[]) => ({ schema: 2, kind: 'page', template: null, sections }) as unknown as SiteDocument;
const type = {
  id: 'faq', content: { 'x-order': ['eyebrow', 'title', 'photo'], properties: { eyebrow: { 'x-kind': 'text' }, title: { 'x-kind': 'text' }, photo: { 'x-kind': 'media' } } },
  variants: [{ id: 'open', renders: ['title'] }, { id: 'photo', renders: ['title', 'photo'] }],
} as unknown as SectionType;

describe('a page of sections', () => {
  it('is told from an older page', () => {
    expect(isSectionsPage(doc())).toBe(true);
    for (const other of [null, {}, { type: 'Page', children: [] }, { schema: 2 }]) expect(isSectionsPage(other)).toBe(false);
  });

  it('moves a section and stops at the ends', () => {
    const page = doc(section('s_a'), section('s_b'));
    expect(move(page, 's_a', 1).sections.map((s) => s.id)).toEqual(['s_b', 's_a']);
    expect(move(page, 's_a', -1)).toBe(page);
    expect(move(page, 's_b', 1)).toBe(page);
    expect(remove(page, 's_a').sections.map((s) => s.id)).toEqual(['s_b']);
  });

  it('copies a section with ids of its own, and the records of an item go with its new id', () => {
    const page = doc(section('s_a', {
      origin: { kit: 'x' }, content: { items: [{ id: 'i_aaaa', title: { ar: 'سؤال' } }], photo: { file: '/p.jpg' } }, data: { 'items.i_aaaa': { source: 'manual' }, products: { source: 'newest' } },
    }), section('s_b'));
    const [next, id] = duplicate(page, 's_a');
    const copy = next.sections[1]!;
    expect(next.sections.map((s) => s.id)).toEqual(['s_a', id, 's_b']);
    const item = (copy.content.items as { id: string; title: object }[])[0]!;
    expect(item.id).not.toBe('i_aaaa');
    expect(item.id).toMatch(/^i_[a-z0-9]{4,16}$/);
    expect(item.title).toEqual({ ar: 'سؤال' });
    expect(Object.keys(copy.data!)).toEqual([`items.${item.id}`, 'products']);
    expect(copy).not.toHaveProperty('origin');
    expect(page.sections[0]!.content.items).toEqual([{ id: 'i_aaaa', title: { ar: 'سؤال' } }]);
  });

  it('gives ids the server takes', () => {
    for (let n = 0; n < 50; n++) expect(newId('s')).toMatch(/^s_[a-z0-9]{10}$/);
  });

  it('keeps no empty words and no empty field', () => {
    expect(withWords({ ar: 'أ', en: 'a' }, 'en', ' ')).toEqual({ ar: 'أ' });
    expect(withWords({ ar: 'أ' }, 'ar', '')).toBeUndefined();
    expect(withField({ a: 1, b: 2 }, 'a', undefined)).toEqual({ b: 2 });
  });

  it('names what the layout draws, and what it only keeps', () => {
    const s = section('s_a', { content: { title: { ar: 'عنوان' }, photo: { file: '/p.jpg' } } }) as never;
    expect(drawn(type, s)).toEqual({ shown: ['title'], kept: ['photo'] });
    expect(drawn(type, { ...(s as object), variant_phone: 'photo' } as never)).toEqual({ shown: ['title', 'photo'], kept: [] });
    expect(firstWords(s, type, 'en')).toBe('عنوان');
  });
});
