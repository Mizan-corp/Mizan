// What the server refuses or finds missing in a page (site/documents.py), said as the owner sees the page: the section, the
// field and what to do. A message this file doesn't know says that the field needs another look.
import { firstWords, pick, type Field, type Lang, type SectionType, type SiteDocument } from './document';
import { t, tf } from '../simpleStrings';
import { SITE_PARTS } from './SiteForm';

export type Problem = { path: string; message: string; level?: string; document?: { id: string; kind: string; slug: string } };
export type Said = { section: string | null; where: string; what: string };

const SAYS: [RegExp, string][] = [
  [/^is required$/, 'لازم يتكتب'],
  [/^is longer than (\d+) characters$/, 'أطول من {n} حرف'],
  [/^needs at least (\d+) items$/, 'محتاج {n} على الأقل'],
  [/^holds at most (\d+)/, 'أقصى عدد {n}'],
  [/^is empty in this language$|^has no label in this language$/, 'مش مكتوب باللغة دي'],
  [/^has no alt text$/, 'محتاج وصف للصورة'],
  [/^still has our example words$/, 'القسم ده لسه فيه كلام المثال'],
  [/^has our words in a customer's place$/, 'فيه كلام مثال مكان كلام العملاء. اكتب كلام عميل حقيقي واسمه، أو امسح القسم'],
];
const LANGUAGE: Record<string, string> = { ar: 'عربي', en: 'English' };

export function say(problem: Problem, doc: SiteDocument | null, types: Map<string, SectionType>, ui: Lang): Said {
  const steps = problem.path.split('.');
  const section = steps[0] === 'sections' ? doc?.sections[Number(steps[1])] : undefined;
  const type = section && types.get(section.type);
  const part = SITE_PARTS.find(([id]) => id === steps[0]);
  const where: string[] = part ? [t(part[1]), LANGUAGE[steps.at(-1)!] ?? ''] : [];
  if (section) where.push(firstWords(section, type, ui) || pick(type?.name, ui));
  let fields: Record<string, Field> | undefined = type?.[steps[2] === 'settings' ? 'settings' : 'content'].properties;
  for (const step of steps.slice(3)) {
    const field = fields?.[step];
    if (field) {
      where.push(pick(field['x-label'], ui));
      fields = field.items?.properties;
    } else if (/^\d+$/.test(step)) {
      where.push((Number(step) + 1).toLocaleString(ui === 'ar' ? 'ar-EG' : 'en'));
    } else if (LANGUAGE[step]) {
      where.push(LANGUAGE[step]);
    }
  }
  let what = t('محتاج يتراجع');
  for (const [pattern, words] of SAYS) {
    const found = pattern.exec(problem.message);
    if (found) what = tf(words, { n: Number(found[1] ?? 0).toLocaleString(ui === 'ar' ? 'ar-EG' : 'en') });
  }
  return { section: section?.id ?? part?.[0] ?? null, where: where.filter(Boolean).join(' · '), what };
}
