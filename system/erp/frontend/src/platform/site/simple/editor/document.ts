// A page made of sections as the editor changes it (ADR-021 D2, D4), and the server's description of each section type
// (GET /site/sections), which every form is built from. Pure: no React, no fetch.

export type Lang = 'ar' | 'en';
export type Words = Partial<Record<Lang, string>>;
export type Place = 'phone' | 'computer';

export type Section = {
  id: string; type: string; type_version: number; variant: string; variant_phone: string | null;
  content: Record<string, unknown>; settings: Record<string, unknown>;
  show_on: Place[]; languages: string[]; data?: Record<string, unknown>; motion?: Record<string, string>;
};
export type SiteDocument = { schema: 2; kind: string; template: string | null; sections: Section[] };

export type Field = {
  'x-kind': string; 'x-label'?: Words; 'x-max'?: number; 'x-min'?: number; 'x-required'?: boolean; 'x-marks'?: string[];
  'x-names'?: Record<string, Words>; 'x-order'?: string[]; enum?: (string | number)[]; default?: unknown; maxItems?: number;
  properties?: Record<string, unknown>;
  items?: { properties?: Record<string, Field>; enum?: string[]; 'x-names'?: Record<string, Words> };
};
export type Fields = { properties: Record<string, Field>; 'x-order': string[] };
export type Variant = { id: string; name: Words; renders: string[]; items_max: number | null; phone_alternative: boolean };
export type SectionType = {
  id: string; version: number; name: Words; group: string; module: string | null;
  content: Fields; settings: Fields; variants: Variant[]; allowed_in: string[];
};
export type Registry = { schema: 2; types: SectionType[]; icons: Record<string, string> };

export const isSectionsPage = (tree: unknown): tree is SiteDocument =>
  !!tree && typeof tree === 'object' && (tree as { schema?: unknown }).schema === 2 && Array.isArray((tree as { sections?: unknown }).sections);

/** The words in this language, else in the other one. */
export const pick = (words: Words | undefined | null, lang: Lang): string => words?.[lang] || words?.[lang === 'ar' ? 'en' : 'ar'] || '';

const plain = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim();

/** A section's own first words, as the owner tells it from another of the same type. */
export function firstWords(section: Section, type: SectionType | undefined, lang: Lang): string {
  const order = ['title', ...(type?.content['x-order'] ?? [])];
  for (const name of order) {
    const kind = type?.content.properties[name]?.['x-kind'];
    if (kind !== 'text' && kind !== 'rich_text') continue;
    const said = plain(pick(section.content[name] as Words | undefined, lang));
    if (said) return said;
  }
  return '';
}

/** A new id as the server wants it: a letter, then lowercase letters and digits. */
export function newId(letter: 's' | 'i'): string {
  const from = 'abcdefghijklmnopqrstuvwxyz0123456789';
  return `${letter}_${Array.from(crypto.getRandomValues(new Uint8Array(10)), (n) => from[n % from.length]).join('')}`;
}

const withSections = (doc: SiteDocument, sections: Section[]): SiteDocument => ({ ...doc, sections });
const at = (doc: SiteDocument, id: string) => doc.sections.findIndex((s) => s.id === id);

export function change(doc: SiteDocument, id: string, how: (section: Section) => Section): SiteDocument {
  return withSections(doc, doc.sections.map((s) => (s.id === id ? how(s) : s)));
}

export function move(doc: SiteDocument, id: string, by: -1 | 1): SiteDocument {
  const from = at(doc, id), to = from + by;
  if (from < 0 || to < 0 || to >= doc.sections.length) return doc;
  const sections = [...doc.sections];
  [sections[from], sections[to]] = [sections[to]!, sections[from]!];
  return withSections(doc, sections);
}

export function remove(doc: SiteDocument, id: string): SiteDocument {
  return withSections(doc, doc.sections.filter((s) => s.id !== id));
}

/** The same section again below itself. Every id in it is new, and what names an item of it (its records) follows. */
export function duplicate(doc: SiteDocument, id: string): [SiteDocument, string] {
  const from = at(doc, id);
  if (from < 0) return [doc, id];
  const ids = new Map<string, string>();
  const again = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(again);
    if (!value || typeof value !== 'object') return value;
    return Object.fromEntries(Object.entries(value).map(([key, inner]) => {
      if (key !== 'id' || typeof inner !== 'string' || !inner.startsWith('i_')) return [key, again(inner)];
      const fresh = newId('i');
      ids.set(inner, fresh);
      return [key, fresh];
    }));
  };
  const was = doc.sections[from]!;
  const content = again(was.content) as Section['content'];
  const data = was.data && Object.fromEntries(Object.entries(was.data).map(([slot, records]) =>
    [slot.split('.').map((part) => ids.get(part) ?? part).join('.'), records]));
  const copy: Section = { ...was, id: newId('s'), content, ...(data ? { data } : {}) };
  delete (copy as { origin?: unknown }).origin; // it is the owner's now, not the kit's
  return [withSections(doc, [...doc.sections.slice(0, from + 1), copy, ...doc.sections.slice(from + 1)]), copy.id];
}

/** The language's words changed; a language left empty is not kept. */
export function withWords(words: Words | undefined, lang: Lang, value: string): Words | undefined {
  const next: Words = { ...words, [lang]: value };
  if (!value.trim()) delete next[lang];
  return Object.keys(next).length ? next : undefined;
}

/** `values` with one field set, or without it. */
export function withField(values: Record<string, unknown>, name: string, value: unknown): Record<string, unknown> {
  const next = { ...values, [name]: value };
  if (value === undefined || value === null) delete next[name];
  return next;
}

/** The fields a layout draws, and those it doesn't but that still hold something: kept, never lost. */
export function drawn(type: SectionType, section: Section): { shown: string[]; kept: string[] } {
  const renders = new Set([section.variant, section.variant_phone].flatMap((id) => type.variants.find((v) => v.id === id)?.renders ?? []));
  const shown = type.content['x-order'].filter((name) => renders.has(name));
  return { shown, kept: type.content['x-order'].filter((name) => !renders.has(name) && section.content[name] !== undefined) };
}
