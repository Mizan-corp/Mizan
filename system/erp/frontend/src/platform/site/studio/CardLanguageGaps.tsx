// Publish-time notice: a product-card section set up in one language only.
//
// A card section keeps one plan per content language. The public renderer gives a visitor in
// the other language the plan the section does have, so the page publishes and stays up; the
// owner still has to know that is what those visitors get. The backend works the gaps out from
// the saved draft (manifest.page_card_language_gaps, sent as card_language_gaps on the page
// detail); this names each section the way the owner sees it and never blocks publishing.
import type {PageNode} from './pagetree';
import {getUILang,t} from './uiStrings';

export type CardLanguageGap = {node: string; missing: 'ar' | 'en'; fallback: 'ar' | 'en'};

function headingText(node: PageNode): string {
  const lang = getUILang();
  for (const code of [lang, lang === 'ar' ? 'en' : 'ar']) {
    const text = node.content?.[code]?.text;
    if (typeof text === 'string' && text.trim()) {
      const plain = text.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
      return plain.length > 40 ? plain.slice(0, 40) + '…' : plain;
    }
  }
  return '';
}

function firstHeading(node: PageNode, skip: string): string {
  if (node.id === skip || node.card) return '';
  if (node.type === 'heading') return headingText(node);
  for (const child of node.children ?? []) {
    const found = firstHeading(child, skip);
    if (found) return found;
  }
  return '';
}

/** "3 «Our products»": the section's place on the page, and the title the owner gave it (a
    heading beside the card in the same section, or in the section right above it). The card's
    own headings are product names, so they never name the section. */
export function cardSectionLabel(tree: PageNode | null | undefined, nodeId: string): string {
  const rows = tree?.children ?? [];
  const holds = (node: PageNode): boolean => node.id === nodeId || (node.children ?? []).some(holds);
  const at = rows.findIndex(holds);
  if (at < 0) return '';
  const title = firstHeading(rows[at], nodeId) || (at > 0 ? firstHeading(rows[at - 1], nodeId) : '');
  return title ? `${at + 1} «${title}»` : String(at + 1);
}

export function cardLanguageGapLines(tree: PageNode | null | undefined, gaps: CardLanguageGap[] | undefined): string[] {
  return (gaps ?? []).filter(gap => gap && typeof gap.node === 'string').map(gap => {
    const label = cardSectionLabel(tree, gap.node);
    return gap.missing === 'en'
      ? t('قسم كروت المنتجات رقم ') + label + t(' متظبط بالعربية بس. زوار النسخة الإنجليزية هيشوفوا إعداده العربي بداله. لو عايز إعداد إنجليزي، حوّل لغة المحتوى للإنجليزية واختار الكارت وظبّطه هناك.')
      : t('قسم كروت المنتجات رقم ') + label + t(' متظبط بالإنجليزية بس. زوار النسخة العربية هيشوفوا إعداده الإنجليزي بداله. لو عايز إعداد عربي، حوّل لغة المحتوى للعربية واختار الكارت وظبّطه هناك.');
  });
}

export default function CardLanguageGaps({tree, gaps}: {tree: PageNode | null | undefined; gaps: CardLanguageGap[] | undefined}) {
  const lines = cardLanguageGapLines(tree, gaps);
  if (!lines.length) return null;
  return <div className="mz-publish-missing mz-publish-card-language" role="note">
    {lines.map((line, i) => <p key={i}>{line}</p>)}
    <p>{t('الصفحة بتنشر عادي.')}</p>
  </div>;
}
