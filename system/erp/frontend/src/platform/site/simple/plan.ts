// What the site lists say about each page: its real name and address, what is on it, and what
// the build did with it (ADR-017 D2.4) in the owner's words. One row per page. A page the build
// left alone says so in words and with its own mark, never only with a colour.
import type { ChromePlan, PlanItem, RecordPlan, Role, SimplePage } from './simpleApi';
import type { Answers } from './wizardModel';
import { t, tf } from './simpleStrings';
import { getUILang } from '../studio/uiStrings';

/** new: the build made it · updated: it rewrote it · same: nothing to change · kept: the owner's
    page or edit, left alone · warn: needs someone else · pending: not built yet. */
export type Kind = 'new' | 'updated' | 'same' | 'kept' | 'warn' | 'pending';
export type Row = { key: string; title: string; address?: string; detail: string; status: string; kind: Kind };
export type PageNames = Map<string, Record<string, string>>;

export const ORDER: Role[] = ['home', 'shop', 'category', 'product', 'cart', 'checkout', 'services', 'track', 'account', 'contact', 'policies'];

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
    case 'cart': return t('السلة');
    case 'checkout': return t('إتمام الطلب');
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
    case 'cart': return t('المنتجات اللي العميل اختارها');
    case 'checkout': return t('الدفع عند الاستلام');
    case 'services': return t('من الدعم الفني');
    case 'track': return t('العميل يكتب الكود ورقمه ويعرف جهازه وصل لفين');
    case 'account': return t('طلباتي وعناويني ومحفوظاتي');
    case 'contact': return t('رسالة، والواتساب ورقم التليفون');
    case 'policies': return t('الاسترجاع، الشحن، الضمان، الخصوصية: مكتوبة لنشاطك، راجعها');
  }
}

/** A page's own title in the screen's language, then the other one. */
export function pageName(titles: Record<string, string> | undefined, lang = getUILang()): string {
  if (!titles) return '';
  const pick = (l: string) => (typeof titles[l] === 'string' ? titles[l].trim() : '');
  return pick(lang) || pick(lang === 'ar' ? 'en' : 'ar') || Object.values(titles).find(v => typeof v === 'string' && v.trim())?.trim() || '';
}

const keptWhy = (reason: string | undefined): string =>
  reason === 'owner_page' ? t('صفحة عملتها بنفسك') : reason === 'owner_edited' ? t('إنت عدّلت فيها') : reason === 'archived' ? t('مؤرشفة') : reason === 'not_wanted' ? t('مش مطلوبة في إجاباتك دلوقتي') : '';

/** One plan entry in plain words. Unknown actions read as "left as it is", never as an error. */
export function planStatus(item: Pick<PlanItem, 'action' | 'reason'> & { skipped?: string }): { status: string; kind: Kind } {
  const reason = item.reason ?? '';
  if (item.action === 'skipped' || item.skipped === 'no_permission' || reason === 'no_permission') return { status: t('محتاجة صلاحية: اطلب من صاحب المحل'), kind: 'warn' };
  if (item.action === 'create') return { status: t('صفحة جديدة'), kind: 'new' };
  if (item.action === 'replace' || reason === 'replace' || reason === 'replaced') return { status: t('اتبدّلت بالجديدة، والقديمة محفوظة'), kind: 'updated' };
  if (item.action === 'refresh') return { status: t('اتحدّثت من بياناتك'), kind: 'updated' };
  if (item.action === 'unchanged') return { status: t('جاهزة، زي ما هي'), kind: 'same' };
  return { status: t('سبناها زي ما هي، ما اتغيّرتش'), kind: 'kept' };
}

/** Rows for what a build did: one per page, in the site's order. A page the build kept shows its
    own name and address and why it was kept, never what the kit would have put there. */
export function planRows(plan: PlanItem[], names: PageNames, info: { products: number | null; categories: string[]; activity: string }): Row[] {
  const rank = (r: Role) => { const i = ORDER.indexOf(r); return i < 0 ? ORDER.length : i; };
  return [...plan].sort((a, b) => rank(a.role) - rank(b.role)).map(item => {
    const s = planStatus(item);
    const own = pageName(names.get(item.slug));
    if (s.kind === 'kept') {
      return { key: item.slug, title: own || roleTitle(item.role, info.activity), address: '/' + item.slug, detail: keptWhy(item.reason), ...s };
    }
    return { key: item.slug, title: own || roleTitle(item.role, info.activity), address: '/' + item.slug, detail: roleDetail(item.role, info), ...s };
  });
}

/** Rows for the pages the wizard is about to make (the build list while it runs). */
export function pendingRows(roles: Role[], info: { products: number | null; categories: string[]; activity: string }, names: PageNames = new Map()): Row[] {
  // A page that already exists at the kit's address keeps its own name here too.
  return roles.map(role => ({ key: role, title: pageName(names.get(role)) || roleTitle(role, info.activity), address: '/' + role, detail: roleDetail(role, info), status: '', kind: 'pending' as const }));
}

/** The build list while it runs, once the preview said what will happen: the owner's pages that
    stay are named as theirs, never described with what the kit would have put there. */
export function pendingFromPlan(plan: PlanItem[], names: PageNames, info: { products: number | null; categories: string[]; activity: string }, replace: string[] = []): Row[] {
  return planRows(plan.map(x => (x.action === 'keep' && (x.reason === 'owner_page' || x.reason === 'owner_edited') && replace.includes(x.role) ? { ...x, action: 'replace' } : x)), names, info)
    .map(r => ({ ...r, status: '', kind: 'pending' as const }));
}

/** The owner's pages a build would keep although the kit has a newer page for them: the ones the
    replace step offers, on a first build and on «حدّث من بياناتي» alike. A server without `newer`
    (older) offers every page the owner made, as before. */
export function replaceOffers(plan: PlanItem[]): PlanItem[] {
  return plan.filter(x => x.action === 'keep' && (x.reason === 'owner_page' || x.reason === 'owner_edited') && x.newer !== false);
}

/** Whether a build wrote anything the owner has to publish: a page made, refreshed or replaced, or
    the header and footer. Only then may the ready box speak of new drafts. */
export function madeDrafts(plan: PlanItem[], chrome?: { action: string } | null): boolean {
  return plan.some(x => x.action === 'create' || x.action === 'refresh' || x.action === 'replace')
    || (!!chrome && ['create', 'refresh', 'replace'].includes(chrome.action));
}

/** Rows for the site as it is (coming back later): every page by its own name and address. */
/** A page's place in the site's order: its kit role, or the role its address names (an owner's
    own /home or /cart sits where the kit's would). */
export function pageRank(p: Pick<SimplePage, 'role' | 'slug'>): number {
  const i = ORDER.indexOf((p.role ?? p.slug) as Role);
  return i < 0 ? ORDER.length : i;
}

export function pageRows(pages: SimplePage[], names: PageNames, info: { products: number | null; categories: string[]; activity: string }): Row[] {
  return pages.filter(p => p.status !== 'archived').sort((a, b) => pageRank(a) - pageRank(b)).map(p => {
    const own = pageName(names.get(p.slug));
    const state = p.status === 'published' ? (p.has_draft ? t('منشورة، وفيها تعديلات لسه مش منشورة') : t('منشورة')) : t('مسودة، لسه مش منشورة');
    const origin = p.kit_state === 'owner' ? t('صفحة عملتها بنفسك') : p.kit_state === 'edited' ? t('عملها المعالج، وإنت عدّلت فيها') : t('عملها المعالج');
    const kind: Kind = p.kit_state === 'owner' || p.kit_state === 'edited' ? 'kept' : 'same';
    return { key: p.id, title: own || (p.role ? roleTitle(p.role, info.activity) : '/' + p.slug), address: '/' + p.slug,
             detail: p.role && p.kit_state !== 'owner' ? roleDetail(p.role, info) : '', status: origin + ' · ' + state, kind };
  });
}

/** The header, footer and colours line (D2.2, D2.4): the kit never touches them on a live site. */
export function chromeRow(c: ChromePlan): Row {
  const live = c.reason === 'kept_live_site', own = c.reason === 'owner_settings';
  const base = c.action === 'keep'
    ? { status: live ? t('زي ما هي، عشان موقعك شغّال دلوقتي') : own ? t('سبناها زي ما هي: إنت عملتها') : t('سبناها زي ما هي، ما اتغيّرتش'), kind: 'kept' as const }
    : c.action === 'create' ? { status: t('اتعملت'), kind: 'new' as const } : planStatus(c);
  // Phase 3: on a live site the kit's header and footer wait as a draft for «انشر», and pages a
  // visitor must reach join the menu.
  const added = c.menu_added?.length ?? 0;
  const status = c.draft || (added && live) ? t('جاهزة، وهتظهر للناس لما تنشر') : base.status;
  return { key: 'chrome', title: t('الألوان والشعار والقائمة'), detail: added ? tf('فوق كل صفحة وتحتها · اتضاف للقائمة {n}', { n: added }) : t('فوق كل صفحة وتحتها'), ...base, status };
}

/** The products record line: how many products the build left on the site. */
export function productsRow(p: RecordPlan): Row {
  const n = typeof p.on_site === 'number' ? p.on_site : null;
  const detail = n === null ? t('اللي شغّلت «يظهر في الموقع» بتاعها') : tf('{n} منتج في الموقع', { n });
  if (p.action === 'skipped') {
    return { key: 'products', title: t('المنتجات في الموقع'), detail,
             status: p.reason === 'no_permission' ? t('محتاجة صلاحية: اطلب من صاحب المحل') : t('سبناها زي ما هي، ما اتغيّرتش'),
             kind: p.reason === 'no_permission' ? 'warn' : 'kept' };
  }
  return { key: 'products', title: t('المنتجات في الموقع'), detail, status: p.action === 'write' ? t('اتسجّلت') : t('جاهزة، زي ما هي'), kind: p.action === 'write' ? 'updated' : 'same' };
}
