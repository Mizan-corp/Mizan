// What the "your site is ready" list says about each page the kit makes: a plain name, what is
// on it, and what the build did with it (ADR-017 D2.4) in the owner's words.
import type { ChromePlan, KitState, PlanItem, RecordPlan, Role, SimplePage } from './simpleApi';
import type { Answers } from './wizardModel';
import { t, tf } from './simpleStrings';
import { getUILang } from '../studio/uiStrings';

export type Row = { key: string; roles: Role[]; title: string; detail: string; status: string; tone: 'ok' | 'info' | 'warn' };

/** The roles the kit makes for these answers, in the order the list shows them (D2.1). */
export function wantedRoles(a: Pick<Answers, 'sells'>, categoryCount: number): Role[] {
  const out: Role[] = ['home'];
  if (a.sells.products) {
    out.push('shop');
    if (categoryCount > 0) out.push('category');
    out.push('product', 'cart', 'checkout');
  }
  if (a.sells.services) out.push('services');
  if (a.sells.track) out.push('track');
  if (a.sells.accounts) out.push('account');
  out.push('contact', 'policies');
  return out;
}

export function roleTitle(role: Role, activity = ''): string {
  switch (role) {
    case 'home': return t('الرئيسية');
    case 'shop': return t('المتجر');
    case 'category': return t('صفحة لكل فئة');
    case 'product': return t('صفحة لكل منتج');
    case 'cart': case 'checkout': return t('السلة وإتمام الطلب');
    case 'services': return activity === 'healthcare' ? t('الخدمات وطلب ميعاد') : t('الخدمات وطلب خدمة');
    case 'track': return t('تتبع الصيانة بالكود');
    case 'account': return t('حساب للعميل');
    case 'contact': return t('تواصل معنا');
    case 'policies': return t('السياسات');
  }
}

export function roleDetail(role: Role, info: { products: number | null; categories: string[] }): string {
  switch (role) {
    case 'home': return t('بانر، الفئات، من منتجاتنا، الخدمات، وليه تشتري مننا');
    case 'shop': return info.products === null ? t('كل منتجاتك اللي في الموقع') : tf('كل الـ {n} منتج اللي في الموقع', { n: info.products });
    case 'category': return info.categories.length ? tf('{n} فئات: {names}', { n: info.categories.length, names: info.categories.slice(0, 8).join(getUILang() === 'ar' ? '، ' : ', ') }) : t('من فئات المخزن');
    case 'product': return t('بالصورة والسعر وزرار «أضف إلى السلة»');
    case 'cart': case 'checkout': return t('الدفع عند الاستلام');
    case 'services': return t('من الدعم الفني');
    case 'track': return t('العميل يكتب الكود ورقمه ويعرف جهازه وصل لفين');
    case 'account': return t('طلباتي وعناويني ومحفوظاتي');
    case 'contact': return t('رسالة، والواتساب ورقم التليفون');
    case 'policies': return t('الاسترجاع، الشحن، الضمان، الخصوصية: مكتوبة لنشاطك، راجعها');
  }
}

/** One plan entry in plain words. Unknown actions read as "left as it is", never as an error. */
export function planStatus(item: Pick<PlanItem, 'action' | 'reason'> & { skipped?: string }): { status: string; tone: Row['tone'] } {
  const reason = item.reason ?? '';
  if (item.action === 'skipped' || item.skipped === 'no_permission' || reason === 'no_permission') return { status: t('محتاجة صلاحية: اطلب من صاحب المحل'), tone: 'warn' };
  if (item.action === 'create') return { status: t('اتعملت'), tone: 'ok' };
  if (item.action === 'replace' || reason === 'replace' || reason === 'replaced') return { status: t('اتبدّلت بالجديدة، والقديمة محفوظة'), tone: 'ok' };
  if (item.action === 'refresh') return { status: t('اتحدّثت من بياناتك'), tone: 'ok' };
  if (item.action === 'unchanged') return { status: t('جاهزة، زي ما هي'), tone: 'ok' };
  if (reason === 'owner_edited') return { status: t('سبناها زي ما هي: إنت عدّلت فيها'), tone: 'info' };
  if (reason === 'owner_page') return { status: t('صفحة عملتها بنفسك، سبناها زي ما هي'), tone: 'info' };
  if (reason === 'archived') return { status: t('مؤرشفة، سبناها زي ما هي'), tone: 'info' };
  if (reason === 'not_wanted') return { status: t('مش مطلوبة دلوقتي، سبناها زي ما هي'), tone: 'info' };
  return { status: t('سبناها زي ما هي'), tone: 'info' };
}

export function pageStatus(p: Pick<SimplePage, 'kit_state' | 'status'>): { status: string; tone: Row['tone'] } {
  const state: Record<KitState, string> = {
    untouched: p.status === 'published' ? t('منشورة') : t('مسودة جاهزة'),
    edited: t('إنت عدّلت فيها'),
    owner: t('صفحة عملتها بنفسك'),
    archived: t('مؤرشفة'),
  };
  return { status: state[p.kit_state] ?? state.untouched, tone: p.kit_state === 'untouched' ? 'ok' : 'info' };
}

/** Rows for the list: cart and checkout share a line; the line's status is its worst page's. */
export function rows(roles: Role[], statusOf: (role: Role) => { status: string; tone: Row['tone'] } | null, info: { products: number | null; categories: string[]; activity: string }): Row[] {
  const out: Row[] = [];
  for (const role of roles) {
    if (role === 'checkout' && roles.includes('cart')) continue;
    const group: Role[] = role === 'cart' && roles.includes('checkout') ? ['cart', 'checkout'] : [role];
    const states = group.map(statusOf).filter((s): s is { status: string; tone: Row['tone'] } => !!s);
    const worst = states.find(s => s.tone === 'warn') ?? states.find(s => s.tone === 'info') ?? states[0] ?? { status: '', tone: 'ok' as const };
    out.push({ key: group.join('+'), roles: group, title: roleTitle(role, info.activity), detail: roleDetail(role, info), status: worst.status, tone: worst.tone });
  }
  return out;
}

/** The header, footer and colours line (D2.2, D2.4): the kit never touches them on a live site. */
export function chromeRow(c: ChromePlan): Row {
  const live = c.reason === 'kept_live_site', own = c.reason === 'owner_settings';
  const base = c.action === 'keep' ? { status: live ? t('زي ما هي، عشان موقعك شغّال دلوقتي') : own ? t('سبناها زي ما هي: إنت عملتها') : t('سبناها زي ما هي'), tone: 'info' as const } : planStatus(c);
  return { key: 'chrome', roles: [], title: t('الألوان والشعار والقائمة'), detail: t('فوق كل صفحة وتحتها'), ...base };
}

/** The products record line: how many products the build left on the site. */
export function productsRow(p: RecordPlan): Row {
  const n = typeof p.on_site === 'number' ? p.on_site : null;
  const detail = n === null ? t('اللي شغّلت «يظهر في الموقع» بتاعها') : tf('{n} منتج في الموقع', { n });
  if (p.action === 'skipped') {
    const status = p.reason === 'no_permission' ? t('محتاجة صلاحية: اطلب من صاحب المحل') : t('سبناها زي ما هي');
    return { key: 'products', roles: [], title: t('المنتجات في الموقع'), detail, status, tone: p.reason === 'no_permission' ? 'warn' : 'info' };
  }
  return { key: 'products', roles: [], title: t('المنتجات في الموقع'), detail, status: p.action === 'write' ? t('اتسجّلت') : t('جاهزة، زي ما هي'), tone: 'ok' };
}
