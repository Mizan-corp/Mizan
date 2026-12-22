// Content editing language selection for the native tree editor.
// Keeps the editor's chosen content language across in-app page switches:
// switching pages must never silently drop the user's language, or text
// typed for one language lands in another language's fields. Page TITLES
// are not the gate: a page with an English-only title still holds Arabic
// content, so availability is judged by titles only when picking the
// default on the very first load. After that the selection always stays.
import { PRESET_COPY, isPresetDefault } from './presetCopy';

export type ContentLang = 'en' | 'ar';

export function pickContentLanguage(available: string[], previous: ContentLang, firstLoad: boolean): ContentLang {
  if (!firstLoad) return previous;
  if (available.includes(previous)) return previous;
  return available.includes('en') ? 'en' : 'ar';
}

// Nodes whose copy exists in one language but not in another. The renderer
// falls back per node, so a page with a gap still serves; this count is the
// diagnostic the studio shows before publishing. A node with no copy in any
// language is an empty placeholder, not a translation gap, and is not counted.
//
// Copy that comes from data is not a gap: an element connected to a product (or to
// the product the page link names) in a language gets its text, price or picture
// from that product there, and a product card's name, price and picture are filled
// from each product in both languages (a card section falls back to the plan it has).
// Counting their placeholders as missing warned about elements that render fine.
type ContentNode = {
  id?: string;
  content?: Record<string, Record<string, unknown> | undefined>;
  children?: ContentNode[];
  bindings?: { content?: Record<string, unknown> };
  repeat?: { slots?: Record<string, unknown>; content?: Record<string, unknown> };
  card?: { content?: Record<string, { targets?: Record<string, unknown> } | undefined> };
};

const declared = (content: Record<string, unknown> | undefined, lang: string) =>
  !!content && typeof content === 'object' && content[lang] !== undefined && content[lang] !== null;

function hasCopy(node: ContentNode, lang: string): boolean {
  const fields = node.content?.[lang];
  if (!fields || typeof fields !== 'object') return false;
  return Object.values(fields).some(v => typeof v === 'string' && v.trim() !== '');
}

// An interactive block (cart, checkout, contact form, services, account…) is never hidden
// for a missing language: its labels have built-in defaults in both languages, and its
// title or intro that is still the preset's untouched line renders as the preset's line
// in the page's language (render.py _block_copy and _PRESET_COPY). What can still be
// missing is a title or intro the owner wrote in one language only, so only that counts.
function presetCovered(node: ContentNode & { type?: string }, lang: string): boolean {
  const keys = node.type ? PRESET_COPY[node.type] : undefined;
  if (!keys || (lang !== 'ar' && lang !== 'en')) return false;
  for (const [other, fields] of Object.entries(node.content ?? {})) {
    if (other === lang || !fields || typeof fields !== 'object') continue;
    for (const key of Object.keys(keys)) {
      const value = fields[key];
      if (typeof value === 'string' && value.trim() !== '' && !isPresetDefault(node.type, key, other, value)) return false;
    }
  }
  return true;
}

// Walks the tree with, for every node, the languages its copy is supplied in:
// written copy, data filling it in that language, or an interactive block's defaults.
function walkSupplied(tree: ContentNode | null | undefined, languages: readonly string[],
                      visit: (node: ContentNode, supplied: (lang: string) => boolean) => void) {
  const walk = (node: ContentNode | null | undefined, fromParent: readonly string[]) => {
    if (!node || typeof node !== 'object') return;
    const data = new Set(fromParent);
    for (const lang of languages) {
      if (declared(node.bindings?.content, lang)) data.add(lang);
      if (!node.repeat?.slots && declared(node.repeat?.content, lang)) data.add(lang);
    }
    visit(node, lang => hasCopy(node, lang) || data.has(lang) || presetCovered(node, lang));
    const plans = Object.values(node.card?.content ?? {}).filter(Boolean);
    const targets = new Set(plans.flatMap(plan => Object.values(plan?.targets ?? {})));
    const repeated = node.repeat?.slots ? languages.filter(lang => declared(node.repeat?.content, lang)) : [];
    for (const child of node.children ?? []) {
      const filled = child && targets.has(child.id) ? languages : repeated;
      walk(child, filled);
    }
  };
  walk(tree, []);
}

export function missingCopyCounts(tree: ContentNode | null | undefined, languages: ContentLang[] = ['ar', 'en']): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const lang of languages) counts[lang] = 0;
  walkSupplied(tree, languages, (_node, supplied) => {
    const present = languages.filter(supplied);
    if (present.length) for (const lang of languages) if (!present.includes(lang)) counts[lang] += 1;
  });
  return counts;
}

// The elements behind a missing-copy count, named so the owner can go fix each
// one. A label is the element's type plus the copy it does have in the other
// language: that is what the owner recognises on the page. Never the count alone.
export type MissingCopyElement = { id: string; type: string; label: string };

type NamedNode = ContentNode & { id?: string; type?: string };

function firstCopyText(node: NamedNode, lang: string): string {
  const fields = node.content?.[lang];
  if (!fields || typeof fields !== 'object') return '';
  for (const value of Object.values(fields)) {
    if (typeof value === 'string' && value.trim() !== '') return value.trim();
  }
  return '';
}

export function missingCopyElements(
  tree: ContentNode | null | undefined,
  lang: ContentLang,
  other: ContentLang,
  limit = 8,
): MissingCopyElement[] {
  const found: MissingCopyElement[] = [];
  walkSupplied(tree, [lang, other], (node: NamedNode, supplied) => {
    if (supplied(other) && !supplied(lang)) {
      const text = firstCopyText(node, other);
      const type = node.type ?? '';
      found.push({
        id: node.id ?? '',
        type,
        label: text ? `${type} «${text.length > 40 ? text.slice(0, 40) + '…' : text}»` : type,
      });
    }
  });
  return found.slice(0, limit);
}
