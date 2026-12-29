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
  'x-kind': string; 'x-label'?: Words; 'x-max'?: number; 'x-min'?: number; 'x-required'?: boolean; 'x-marks'?: string[]; 'x-words'?: number;
  'x-names'?: Record<string, Words>; 'x-order'?: string[]; enum?: (string | number)[]; default?: unknown; maxItems?: number;
  properties?: Record<string, unknown>;
  items?: { properties?: Record<string, Field>; enum?: string[]; 'x-names'?: Record<string, Words> };
};
export type Fields = { properties: Record<string, Field>; 'x-order': string[] };
export type Variant = { id: string; name: Words; renders: string[]; items_max: number | Record<string, number> | null; phone_alternative: boolean; motion: Record<string, string[]> };
export type Preset = { id: string; name: Words; variant: string; content?: Record<string, unknown>; settings?: Record<string, unknown>; data?: Record<string, unknown> };
/** Where a part of a section may take its records from; `by_hand`: or the owner writes them himself. */
export type Slot = { sources: string[]; modes: string[]; limit: number; by_hand: boolean };
export type Binding = { source: string; mode: string; ids?: string[]; limit?: number };
/** A source as its module names it: the records, which ones come by themselves, and one of them where a link may lead to it. */
export type Offer = { source: string; name: Words; first: Words; link?: Words };
export type SectionType = {
  id: string; version: number; name: Words; group: string; module: string | null;
  content: Fields; settings: Fields; data: Record<string, Slot>; variants: Variant[]; presets: Preset[]; allowed_in: string[];
};
/** What belongs to the whole site (site/site_document.py): one document, drafted and published like the pages. */
export type SiteSheet = {
  schema: 2; theme: { id: string; overrides?: Record<string, unknown>; reduce_motion?: boolean }; identity: Record<string, unknown>;
  languages: { list: Lang[]; default: Lang }; search_engines?: boolean; menus?: Record<string, { name?: Words; items: unknown[] }>;
};
export type SiteOffer = {
  themes: { id: string; name: Words; says: Words; colors: Record<string, string | null> }[];
  typefaces: { id: string; name: string; scripts: string[] }[]; identity: Fields; menu: Field;
};
export type Registry = { schema: 2; types: SectionType[]; motion: Record<string, Words>; icons: Record<string, string>; site: SiteOffer; records: Offer[] };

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

/** Words, items and records as another section holds them: every id is new, and what names an item (its records) follows. */
function renewed(was: { content?: unknown; data?: Record<string, unknown> }): Pick<Section, 'content' | 'data'> {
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
  const content = again(was.content ?? {}) as Section['content'];
  const data = was.data && Object.fromEntries(Object.entries(was.data).map(([slot, records]) =>
    [slot.split('.').map((part) => ids.get(part) ?? part).join('.'), records]));
  return { content, ...(data ? { data } : {}) };
}

/** `section` below the one with this id, or at the end. */
const below = (doc: SiteDocument, id: string | null, section: Section): [SiteDocument, string] => {
  const place = id === null || at(doc, id) < 0 ? doc.sections.length : at(doc, id) + 1;
  return [withSections(doc, [...doc.sections.slice(0, place), section, ...doc.sections.slice(place)]), section.id];
};

/** The same section again below itself. */
export function duplicate(doc: SiteDocument, id: string): [SiteDocument, string] {
  const was = doc.sections[at(doc, id)];
  if (!was) return [doc, id];
  const copy: Section = { ...was, id: newId('s'), ...renewed(was) };
  delete (copy as { origin?: unknown }).origin; // it is the owner's now, not the kit's
  return below(doc, id, copy);
}

/** The whole document again with ids of its own: what names a section or an item of it (a link, its records) follows. */
export function copyOf(doc: SiteDocument): SiteDocument {
  const text = JSON.stringify(withSections(doc, doc.sections.map((s) => { const { origin: _kit, ...own } = s as Section & { origin?: unknown }; return own; })));
  const ids = new Map([...text.matchAll(/"id":"(([si])_[a-z0-9]+)"/g)].map(([, id, letter]) => [id!, newId(letter as 's' | 'i')]));
  return JSON.parse(text.replace(/[si]_[a-z0-9]+/g, (id) => ids.get(id) ?? id)) as SiteDocument;
}

/** A ready-made section below the one with this id, or at the end of the page. */
export function add(doc: SiteDocument, type: SectionType, preset: Preset, after: string | null, languages: string[]): [SiteDocument, string] {
  return below(doc, after, {
    id: newId('s'), type: type.id, type_version: type.version, variant: preset.variant, variant_phone: null,
    show_on: ['phone', 'computer'], languages, settings: { ...preset.settings }, ...renewed(preset),
  });
}

/** Whether a section of this type may sit in the document (SectionType.allowed_in). */
export const fits = (type: SectionType, doc: SiteDocument): boolean =>
  type.allowed_in.some((place) => place === doc.kind || place === `${doc.kind}:*` || place === `${doc.kind}:${doc.template}`);

/** The section with another choice of records in one of its slots (none: they go). */
export function withRecords(section: Section, key: string, binding: Binding | undefined): Section {
  const { data: was, ...rest } = section, data = withField({ ...was }, key, binding);
  return Object.keys(data).length ? { ...rest, data } : rest;
}

/** The section with another value in one of its fields. The records of an item that was taken away go with it. */
export function withContent(section: Section, name: string, value: unknown): Section {
  const next = { ...section, content: withField(section.content, name, value) };
  const kept = new Set(Array.isArray(value) ? value.map((item) => (item as { id?: string } | null)?.id) : []);
  return Object.keys(section.data ?? {}).filter((key) => key.startsWith(`${name}.`) && !kept.has(key.split('.')[1]))
    .reduce((now, key) => withRecords(now, key, undefined), next as Section);
}

/** The section in another layout: nothing it holds changes. A phone layout that is now the same as this one goes. */
export function relayout(section: Section, variant: string): Section {
  return { ...section, variant, variant_phone: section.variant_phone === variant ? null : section.variant_phone };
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
