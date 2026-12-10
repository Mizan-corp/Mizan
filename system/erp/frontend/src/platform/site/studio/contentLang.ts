// Content editing language selection for the native tree editor.
// Keeps the editor's chosen content language across in-app page switches:
// switching pages must never silently drop the user's language, or text
// typed for one language lands in another language's fields. Page TITLES
// are not the gate: a page with an English-only title still holds Arabic
// content, so availability is judged by titles only when picking the
// default on the very first load. After that the selection always stays.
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
type ContentNode = {
  content?: Record<string, Record<string, unknown> | undefined>;
  children?: ContentNode[];
};

function hasCopy(node: ContentNode, lang: string): boolean {
  const fields = node.content?.[lang];
  if (!fields || typeof fields !== 'object') return false;
  return Object.values(fields).some(v => typeof v === 'string' && v.trim() !== '');
}

export function missingCopyCounts(tree: ContentNode | null | undefined, languages: ContentLang[] = ['ar', 'en']): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const lang of languages) counts[lang] = 0;
  const walk = (node: ContentNode | null | undefined) => {
    if (!node || typeof node !== 'object') return;
    const present = languages.filter(lang => hasCopy(node, lang));
    if (present.length) for (const lang of languages) if (!present.includes(lang)) counts[lang] += 1;
    for (const child of node.children ?? []) walk(child);
  };
  walk(tree);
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
  const walk = (node: NamedNode | null | undefined) => {
    if (!node || typeof node !== 'object') return;
    const has = (l: ContentLang) => {
      const fields = node.content?.[l];
      return !!fields && typeof fields === 'object' && Object.values(fields).some(v => typeof v === 'string' && v.trim() !== '');
    };
    if (has(other) && !has(lang)) {
      const text = firstCopyText(node, other);
      const type = node.type ?? '';
      found.push({
        id: node.id ?? '',
        type,
        label: text ? `${type} «${text.length > 40 ? text.slice(0, 40) + '…' : text}»` : type,
      });
    }
    for (const child of node.children ?? []) walk(child as NamedNode);
  };
  walk(tree as NamedNode);
  return found.slice(0, limit);
}
