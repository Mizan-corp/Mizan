/**
 * A page title printed twice: the page's level-1 heading, and right after it a function block
 * (cart, checkout, the services list…) with a title of its own. Pages made before #417 have both
 * («السلة» then «سلة التسوق», "Checkout" then "Checkout"). Nothing is hidden at render time: the
 * publish dialog names the pair and offers to clear the block's title, an ordinary edit the
 * owner sees on the canvas, saves and can undo.
 */
import type {PageNode} from './pagetree';
import {editNativeTree, nativeNodes} from './nativeTree';
import {PRESET_COPY, isPresetDefault} from './presetCopy';

const CONTAINERS = new Set(['section', 'columns', 'column', 'card']);

export type DuplicateTitle = {blockId: string; blockType: string; pageTitle: string; blockTitle: string};

function plain(value: unknown): string {
  return typeof value === 'string' ? value.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim() : '';
}

/** The field in `lang`, else in the language the page falls back to, as a visitor reads it: a
 * block's untouched preset title from the other language prints in `lang` (render.py _PRESET_COPY),
 * so an Arabic page quotes «سلة التسوق», never "Shopping cart". */
function shown(node: PageNode, field: string, lang: string): string {
  for (const code of [lang, 'ar', 'en']) {
    const value = plain(node.content?.[code]?.[field]);
    if (!value) continue;
    const pair = PRESET_COPY[node.type]?.[field];
    if (code !== lang && pair && isPresetDefault(node.type, field, code, value) && (lang === 'ar' || lang === 'en')) {
      return lang === 'ar' ? pair[0] : pair[1];
    }
    return value;
  }
  return '';
}

/** The first level-1 heading followed directly (no other element between) by a titled function block. */
export function duplicateTitle(tree: PageNode | null | undefined, lang: string): DuplicateTitle | null {
  if (!tree) return null;
  const leaves = nativeNodes(tree).filter(n => !CONTAINERS.has(n.type));
  const at = leaves.findIndex(n => n.type === 'heading' && n.settings?.desktop?.level === 1 && !!shown(n, 'text', lang));
  const next = at < 0 ? undefined : leaves[at + 1];
  if (!next || !PRESET_COPY[next.type]?.title) return null;
  const blockTitle = shown(next, 'title', lang);
  if (!blockTitle) return null;
  return {blockId: next.id, blockType: next.type, pageTitle: shown(leaves[at], 'text', lang), blockTitle};
}

/** The tree with that block's title cleared in every language (the page's own title stays). */
export function withoutBlockTitle(tree: PageNode, blockId: string): PageNode {
  const node = nativeNodes(tree).find(n => n.id === blockId);
  if (!node) throw Error('Node not found.');
  let next = tree;
  for (const [lang, values] of Object.entries(node.content ?? {})) {
    const title = values?.title;
    if ((lang === 'ar' || lang === 'en') && typeof title === 'string' && title !== '') {
      next = editNativeTree(next, {kind: 'content', id: blockId, lang, field: 'title', value: ''});
    }
  }
  return next;
}
