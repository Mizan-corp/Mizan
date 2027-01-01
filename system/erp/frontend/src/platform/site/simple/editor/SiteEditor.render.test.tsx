// @vitest-environment jsdom
// The editor of a site made of sections: every kind of field is changed, saved as the page's draft, and shown again by the
// preview; the layout can change and nothing written is lost.
import { readdirSync, readFileSync } from 'node:fs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { hasString, syncUILang } from '../../studio/uiStrings';
import { SIMPLE_LANG_KEY } from '../simpleStrings';
import { EditorError, type EditorClient } from './api';
import type { Registry, SiteDocument } from './document';
import SiteEditor from './SiteEditor';

const label = (ar: string) => ({ 'x-label': { ar, en: ar } });
const REGISTRY = {
  schema: 2, motion: { entrance: { ar: 'لما القسم يظهر' }, fade: { ar: 'يظهر بهدوء' }, rise: { ar: 'يطلع من تحت' } }, icons: { star: '<svg data-icon="star"></svg>', phone: '<svg data-icon="phone"></svg>' },
  types: [{
    id: 'faq', version: 1, name: { ar: 'الأسئلة', en: 'Questions' }, group: 'text', module: null, allowed_in: ['page'],
    content: {
      'x-order': ['title', 'lead', 'icon', 'link', 'items', 'photo'],
      properties: {
        title: { 'x-kind': 'text', 'x-max': 20, 'x-required': true, ...label('العنوان') },
        lead: { 'x-kind': 'rich_text', 'x-marks': ['b', 'i'], ...label('مقدمة') },
        icon: { 'x-kind': 'icon', enum: ['star', 'phone'], ...label('الأيقونة') },
        link: { 'x-kind': 'link', ...label('الرابط') },
        items: { 'x-kind': 'list', 'x-min': 0, maxItems: 3, 'x-order': ['q'], ...label('الأسئلة'), items: { properties: { id: {}, q: { 'x-kind': 'text', ...label('السؤال') } } } },
        photo: { 'x-kind': 'media', ...label('الصورة') },
      },
    },
    data: { rows: { sources: ['inventory.category_rows', 'inventory.shop_products'], modes: ['query', 'pick'], limit: 2, by_hand: false }, 'items.*.goods': { sources: ['inventory.products'], modes: ['query', 'pick'], limit: 1, by_hand: false } },
    settings: {
      'x-order': ['surface', 'columns', 'exclusive', 'fields'],
      properties: {
        surface: { 'x-kind': 'surface', enum: ['default', 'ink'], 'x-names': { default: { ar: 'زي الصفحة' }, ink: { ar: 'غامق' } }, default: 'default', ...label('الخلفية') },
        columns: { 'x-kind': 'choice', enum: [1, 2], default: 1, ...label('الأعمدة') },
        exclusive: { 'x-kind': 'bool', default: false, ...label('سؤال واحد مفتوح') },
        fields: { 'x-kind': 'options', items: { enum: ['name', 'phone'], 'x-names': { name: { ar: 'الاسم' }, phone: { ar: 'الهاتف' } } }, ...label('الخانات') },
      },
    },
    variants: [{ id: 'open', name: { ar: 'مفتوحة' }, renders: ['title', 'lead', 'icon', 'link', 'items'], motion: { entrance: ['none', 'fade', 'rise'] } },
      { id: 'photo', name: { ar: 'بصورة' }, renders: ['title', 'photo'], motion: {}, phone_alternative: true }],
    presets: [{ id: 'questions', name: { ar: 'أسئلة التوصيل' }, variant: 'photo', settings: { surface: 'ink' }, content: { title: { ar: 'أسئلة بتتكرر' }, items: [{ id: 'i_ready1', q: { ar: 'إمتى؟' } }] } }],
  }],
} as unknown as Registry;

(REGISTRY as { records: unknown }).records = [
  { source: 'inventory.category_rows', name: { ar: 'المنتجات' }, first: { ar: 'شوية من كل فئة' } }, { source: 'inventory.shop_products', name: { ar: 'المنتجات' }, first: { ar: 'أحدث المنتجات' } },
  { source: 'inventory.products', name: { ar: 'المنتجات' }, first: { ar: 'منتجات من الموقع' }, link: { ar: 'منتج' } }];
const SHOP = [{ id: 'p1', name: 'مكواة لحام', image: '/uploads/a.webp' }, { id: 'p2', name: 'جهاز قياس', image: null }, { id: 'p3', name: 'كاوية', image: null }];
(REGISTRY as { site: unknown }).site = {
  themes: [{ id: 'classic', name: { ar: 'الأساسي' }, says: {}, colors: { primary: '#0E7490', ink: null, background: null, accent: null } }, { id: 'tech', name: { ar: 'تقني داكن' }, says: {}, colors: { primary: '#00A8E8' } }],
  typefaces: [{ id: 'cairo', name: 'Cairo', scripts: ['arabic', 'latin'] }, { id: 'exo-2', name: 'Exo 2', scripts: ['latin'] }],
  identity: { 'x-order': ['name'], properties: { name: { 'x-kind': 'text', 'x-max': 60, ...label('اسم الموقع') } } },
  menu: { 'x-kind': 'list', maxItems: 12, 'x-order': ['link'], ...label('اللينكات'), items: { properties: { id: {}, link: { 'x-kind': 'link', 'x-words': 40, ...label('اللينك') } } } },
};
const SHEET = { schema: 2, theme: { id: 'classic', overrides: {} }, identity: { name: { ar: 'محل' } }, languages: { list: ['ar', 'en'], default: 'ar' }, search_engines: false, menus: { main: { items: [] } } };

const PAGE = (): SiteDocument => ({
  schema: 2, kind: 'page', template: null,
  sections: [
    { id: 's_first', type: 'faq', type_version: 1, variant: 'open', variant_phone: null, show_on: ['phone', 'computer'], languages: ['ar', 'en'], settings: { surface: 'default' },
      content: { title: { ar: 'أسئلة الناس', en: 'Questions' }, link: { label: { ar: 'كلمنا' }, to: { kind: 'whatsapp' } }, items: [{ id: 'i_aaaa', q: { ar: 'بتوصلوا فين؟' } }, { id: 'i_bbbb', q: { ar: 'بكام؟' } }],
        photo: { file: '/uploads/p.jpg', kind: 'image' } } },
    { id: 's_second', type: 'gone', type_version: 1, variant: 'x', variant_phone: null, show_on: ['phone'], languages: ['ar', 'en'], settings: {}, content: {} },
  ],
});

let stored: SiteDocument, saves: SiteDocument[], token: number;
let client: EditorClient;
const VERSIONS = [
  { id: 'v1', kind: 'draft', at: '2026-12-29T13:40:00Z', by: null, live: false }, { id: 'v2', kind: 'published', at: '2026-12-29T12:05:00Z', by: 'سارة', live: true },
  { id: 'v3', kind: 'published', at: '2026-12-20T09:00:00Z', by: 'سارة', live: false },
];
beforeEach(() => {
  syncUILang('ar');
  localStorage.clear();
  vi.stubGlobal('ResizeObserver', class { constructor(private go: () => void) {} observe() { this.go(); } disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1000);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(700);
  stored = PAGE(); saves = []; token = 1;
  const page = (id: string) => ({ id, slug: id, titles: { ar: id === 'home' ? 'الرئيسية' : 'من إحنا' }, status: 'published', is_home: id === 'home', has_draft: false, published: id !== 'fresh', place: id === 'shop' ? 'shop' : 'page', hidden: false, created_at: null, updated_at: null }) as const;
  const HEADER = { ...page('header'), slug: null, kind: 'group', template: 'header' };
  client = {
    registry: async () => REGISTRY,
    pages: vi.fn(async (kind?: string) => (kind === 'group' ? [HEADER] : [page('about'), page('home'), page('shop')])),
    create: vi.fn(async (made: { slug?: string }) => ({ ...page('fresh'), ...made, id: 'fresh', edit_token: 't1' })),
    rename: vi.fn(async (id: string) => page(id)), address: vi.fn(async (_id: string, slug: string) => ({ slug })), hide: vi.fn(async (_id: string, hidden: boolean) => ({ hidden })),
    makeHome: vi.fn(async (id: string) => page(id)), remove: vi.fn(async (id: string) => page(id)), bringBack: vi.fn(async (id: string) => page(id)),
    site: async () => ({ ...page('site'), draft_tree: SHEET, published_tree: null, edit_token: 't' }),
    page: async (id: string) => ({ ...page(id), ...(id === 'site' ? { kind: 'site' } : {}), draft_tree: id === 'site' ? SHEET : id === 'home' ? stored : id === 'header' ? { ...stored, kind: 'group', template: 'header', sections: [{ ...PAGE().sections[0]!, id: 's_header', content: { title: { ar: 'شريط العروض' } } }] } : { ...stored, sections: [] }, published_tree: null, edit_token: `t${token}` }),
    save: vi.fn(async (id: string, tree: unknown, was: string) => {
      if (was !== `t${token}`) throw new EditorError(409, '', []);
      token += 1; saves.push(tree as SiteDocument); stored = tree as SiteDocument;
      return { ...page(id), draft_tree: tree, published_tree: null, edit_token: `t${token}` };
    }),
    records: () => vi.fn(async (_source: string, { q = '', ids = [] as string[] }) => ({ offered: true, items: SHOP.filter((one) => (ids.length ? ids.includes(one.id) : one.name.includes(q))) })),
    showLeftOut: vi.fn(async () => ({ shown: 3 })),
    check: vi.fn(async () => ({ documents: [{ id: 'home' }], first_shown: [], problems: [], search_engines: false })),
    publish: vi.fn(async () => ({ result: 'published' as const, documents: [] })),
    versions: vi.fn(async () => VERSIONS), keepVersion: vi.fn(async () => null), discard: vi.fn(async () => ({ documents: ['home'] })),
    version: vi.fn(async () => ({ ...PAGE(), sections: PAGE().sections.map((s) => ({ ...s, content: { ...s.content, title: { ar: 'أسئلة زمان' } } })) })),
    preview: async () => ({ base: 'https://shop-c.example/_preview/pass', minutes: 60 }),
  } as unknown as EditorClient;
});
const dialogs = HTMLDialogElement.prototype as { showModal?: () => void }; // jsdom has none, so a dialog in it stays closed
afterEach(() => { delete dialogs.showModal; cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const open = async () => { render(<SiteEditor apiBase="/api" name="محل" home="/" client={client} />); await screen.findByRole('button', { name: /الأسئلة أسئلة الناس/ }, { timeout: 5000 }); };
const pick = async () => { await open(); fireEvent.click(screen.getByRole('button', { name: /الأسئلة أسئلة الناس/ })); return screen.getByRole('complementary', { name: 'القسم اللي اخترته' }); };
const last = () => saves.at(-1)!.sections[0]!;
const saved = (n = 1) => waitFor(() => expect(saves.length).toBeGreaterThanOrEqual(n));
const box = (form: HTMLElement, name: string | RegExp) => within(form).getByRole('textbox', { name });

describe('the section editor', () => {
  it('opens on the home page and lists its sections by their own words', async () => {
    await open();
    expect((screen.getByRole('combobox', { name: 'الصفحة' }) as HTMLSelectElement).value).toBe('home');
    expect(screen.getByRole('button', { name: /gone/ }).textContent).toContain('الموبايل بس');
  });

  it('saves Arabic and English words, a choice, a switch, options, an icon and a list, one draft at a time', async () => {
    const form = await pick();
    fireEvent.change(box(form, 'العنوان عربي'), { target: { value: 'عنوان جديد' } });
    fireEvent.change(box(form, 'العنوان English'), { target: { value: 'New title' } });
    fireEvent.click(within(form).getByRole('button', { name: 'غامق' }));
    fireEvent.click(within(form).getByRole('button', { name: '٢' }));
    fireEvent.click(within(form).getByRole('checkbox', { name: 'سؤال واحد مفتوح' }));
    fireEvent.click(within(form).getByRole('button', { name: 'الهاتف' }));
    fireEvent.click(within(form).getByRole('button', { name: 'star' }));
    fireEvent.click(within(form).getByRole('button', { name: 'نزّل «بتوصلوا فين؟» لتحت' }));
    fireEvent.change(box(form, 'الرابط: الكلام English'), { target: { value: 'Talk to us' } });
    fireEvent.click(within(form).getByRole('button', { name: 'الموبايل بس' }));
    await saved();
    await screen.findByText('محفوظ');
    expect(last().content.title).toEqual({ ar: 'عنوان جديد', en: 'New title' });
    expect(last().settings).toEqual({ surface: 'ink', columns: 2, exclusive: true, fields: ['phone'] });
    expect(last().content.icon).toBe('star');
    expect((last().content.items as { id: string }[]).map((i) => i.id)).toEqual(['i_bbbb', 'i_aaaa']);
    expect(last().content.link).toEqual({ label: { ar: 'كلمنا', en: 'Talk to us' }, to: { kind: 'whatsapp' } });
    expect(last().show_on).toEqual(['phone']);
    expect(client.save).toHaveBeenCalledTimes(saves.length);
  });

  it('writes rich text and keeps what the layout does not draw', async () => {
    const form = await pick();
    const rich = box(form, 'مقدمة عربي');
    rich.innerHTML = '<p>أهلا <b>بيكم</b></p>';
    fireEvent.input(rich);
    const kept = within(form).getByText('مش ظاهر في الشكل ده').closest('details')!;
    expect(within(kept).getByRole('textbox', { name: /الصورة فيها إيه؟.*عربي/ })).toBeTruthy();
    await saved();
    expect(last().content.lead).toEqual({ ar: '<p>أهلا <b>بيكم</b></p>' });
    expect(last().content.photo).toEqual({ file: '/uploads/p.jpg', kind: 'image' });
  });

  it('adds to a list up to its limit, and takes away', async () => {
    const form = await pick();
    fireEvent.click(within(form).getByRole('button', { name: '+ ضيف واحد' }));
    fireEvent.change(box(form, 'السؤال عربي'), { target: { value: 'فاتحين امتى؟' } });
    expect(within(form).queryByRole('button', { name: '+ ضيف واحد' })).toBeNull();
    fireEvent.click(within(form).getByRole('button', { name: 'شيل «بكام؟»' }));
    await saved();
    await screen.findByText('محفوظ');
    expect((last().content.items as { q: object }[]).map((i) => i.q)).toEqual([{ ar: 'بتوصلوا فين؟' }, { ar: 'فاتحين امتى؟' }]);
  });

  it('changes the layout, the phone layout, the motion and the languages, and nothing written is lost', async () => {
    const form = await pick();
    fireEvent.click(within(form).getByRole('button', { name: /شكل القسم مفتوحة/ }));
    const small = form.querySelectorAll('iframe');
    expect([...small].map((f) => f.getAttribute('src'))).toEqual(['open', 'photo'].map((v) => `https://shop-c.example/_preview/pass/home/section?lang=ar&section=s_first&variant=${v}&v=0`));
    fireEvent.click(within(within(form).getByRole('group', { name: 'على الموبايل' })).getByRole('button', { name: 'بصورة' }));
    fireEvent.click(within(within(form).getByRole('group', { name: 'لما القسم يظهر', hidden: true })).getByText('يطلع من تحت'));
    fireEvent.click(within(within(form).getByRole('group', { name: 'يظهر في' })).getByRole('button', { name: 'العربي بس' }));
    await saved();
    await screen.findByText('محفوظ');
    expect(last()).toMatchObject({ variant: 'open', variant_phone: 'photo', motion: { entrance: 'rise' }, languages: ['ar'] });
    fireEvent.click(form.querySelectorAll('.se-card')[1]!);
    await waitFor(() => expect(last().variant).toBe('photo'));
    expect(last().variant_phone).toBeNull();
    expect(last().content).toEqual(PAGE().sections[0]!.content);
  });

  it('adds a ready-made section below the chosen one, with ids of its own', async () => {
    await pick();
    fireEvent.click(screen.getByRole('button', { name: '+ ضيف قسم' }));
    const dialog = document.querySelector('dialog')!;
    expect(dialog.textContent).toContain('هينزل تحت «أسئلة الناس»');
    await waitFor(() => expect(dialog.querySelector('iframe')?.getAttribute('src')).toBe('https://shop-c.example/_preview/pass/home/section?lang=ar&type=faq&preset=questions'));
    fireEvent.click(within(dialog).getByText('أسئلة التوصيل'));
    await saved();
    const added = saves.at(-1)!.sections[1]!;
    expect(saves.at(-1)!.sections).toHaveLength(3);
    expect(added).toMatchObject({ type: 'faq', type_version: 1, variant: 'photo', variant_phone: null, show_on: ['phone', 'computer'], languages: ['ar', 'en'], settings: { surface: 'ink' } });
    expect((added.content.items as { id: string }[])[0]!.id).not.toBe('i_ready1');
    expect(document.querySelector('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: /الأسئلة أسئلة بتتكرر/ }).getAttribute('aria-current')).toBe('true');
  });

  it('leads a link to a page, a section, a number of its own or a trusted address, and refuses the rest', async () => {
    const form = await pick();
    const to = () => within(within(form).getByRole('group', { name: 'الرابط' })).getByRole('combobox') as HTMLSelectElement;
    const kept = async (target: object) => { await waitFor(() => expect((last().content.link as { to: object }).to).toEqual(target)); await screen.findByText('محفوظ'); };
    expect(to().value).toBe('whatsapp');
    fireEvent.change(to(), { target: { value: 'page:about' } });
    await kept({ kind: 'page', page: 'about' });
    fireEvent.change(to(), { target: { value: 'anchor:s_second' } });
    await kept({ kind: 'anchor', section: 's_second' });
    fireEvent.change(to(), { target: { value: 'phone' } });
    fireEvent.change(box(form, /رقم تاني غير رقم المحل/), { target: { value: '01012345678' } });
    await kept({ kind: 'phone', number: '01012345678' });
    fireEvent.change(to(), { target: { value: 'record:inventory.products' } });
    fireEvent.click(await within(form).findByRole('button', { name: 'مكواة لحام' }));
    await kept({ kind: 'record', source: 'inventory.products', id: 'p1' });
    expect(await within(form).findByText('مكواة لحام')).toBeTruthy();
    fireEvent.change(to(), { target: { value: 'outside' } });
    fireEvent.change(box(form, /اللينك/), { target: { value: 'https://www.facebook.com/shop' } });
    await kept({ kind: 'outside', url: 'https://www.facebook.com/shop' });
    const before = saves.length;
    fireEvent.change(box(form, /اللينك/), { target: { value: 'https://evil.example/x' } });
    expect(within(form).getByRole('alert').textContent).toContain('واتساب وخرايط جوجل');
    cleanup(); // leaving the editor sends at once whatever is still waiting: nothing is
    expect(saves).toHaveLength(before);
  });

  it('edits what sits on every page over the page that is open, from the list or from the preview', async () => {
    await open();
    fireEvent.change(screen.getByRole('combobox', { name: 'الصفحة' }), { target: { value: 'part:header' } });
    await screen.findByRole('button', { name: /شريط العروض/ });
    const phone = screen.getByTitle('المعاينة على الموبايل') as HTMLIFrameElement;
    expect(phone.src).toBe('https://shop-c.example/_preview/pass/home?lang=ar');
    act(() => { window.dispatchEvent(new MessageEvent('message', { data: { mz: 'preview', at: 'pick', section: 's_first' }, origin: 'https://shop-c.example', source: phone.contentWindow })); });
    await screen.findByRole('heading', { name: 'الأسئلة' });
    expect((screen.getByRole('combobox', { name: 'الصفحة' }) as HTMLSelectElement).value).toBe('home');
    expect(screen.getByRole('button', { name: /الأسئلة أسئلة الناس/ }).getAttribute('aria-current')).toBe('true');
    fireEvent.change(screen.getByRole('combobox', { name: 'الصفحة' }), { target: { value: 'part:footer' } });
    await waitFor(() => expect(client.create).toHaveBeenCalledWith({ kind: 'group', template: 'footer', titles: { ar: 'آخر الموقع', en: 'footer' }, tree: { schema: 2, kind: 'group', template: 'footer', sections: [] } }));
  });

  it('changes the look, the colours, the menu, the languages and Google for the whole site', async () => {
    await open();
    fireEvent.change(screen.getByRole('combobox', { name: 'الصفحة' }), { target: { value: 'site' } });
    const form = await screen.findByRole('complementary', { name: 'القسم اللي اخترته' });
    await within(form).findByRole('heading', { name: 'شكل الموقع' });
    const kept = () => saves.at(-1) as unknown as typeof SHEET;
    await waitFor(() => expect(form.querySelectorAll('iframe')).toHaveLength(2));
    expect(form.querySelectorAll('iframe')[1]!.getAttribute('src')).toBe('https://shop-c.example/_preview/pass/home/section?lang=ar&theme=tech&v=0');
    fireEvent.click(within(form).getByRole('button', { name: /تقني داكن/ }));
    fireEvent.change(within(form).getByLabelText('اللون الأساسي'), { target: { value: '#112233' } });
    fireEvent.click(within(within(form).getByRole('group', { name: 'خط العربي' })).getByRole('button', { name: 'Cairo' }));
    expect(within(within(form).getByRole('group', { name: 'خط العربي' })).queryByRole('button', { name: 'Exo 2' })).toBeNull();
    await saved();
    await screen.findByText('محفوظ');
    expect(kept().theme).toEqual({ id: 'tech', overrides: { primary: '#112233', arabic: 'cairo' } });
    fireEvent.click(within(form).getByRole('button', { name: 'رجّعه زي الشكل' }));
    fireEvent.click(screen.getByRole('button', { name: 'الظهور في جوجل' }));
    fireEvent.click(within(form).getByRole('checkbox', { name: 'يظهر في جوجل' }));
    fireEvent.click(screen.getByRole('button', { name: 'القوايم' }));
    expect(within(form).getByRole('heading', { name: 'لينكات آخر الموقع' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'اللغات' }));
    fireEvent.click(within(form).getByRole('button', { name: 'الإنجليزي بس' }));
    await waitFor(() => expect(kept()).toMatchObject({ theme: { overrides: { arabic: 'cairo' } }, search_engines: true, languages: { list: ['en'], default: 'en' } }));
    expect(kept().theme.overrides).toEqual({ arabic: 'cairo' });
    expect(kept().identity).toEqual(SHEET.identity);
  });

  it('makes a page as another one is, with an address of its own', async () => {
    await open();
    fireEvent.click(screen.getByRole('button', { name: 'الصفحات: جديدة، اسم، إخفاء' }));
    const dialog = document.querySelector('dialog')!;
    fireEvent.click(within(dialog).getByText('+ صفحة جديدة'));
    const make = within(dialog).getByText('اعمل الصفحة') as HTMLButtonElement;
    const [ar, en, address] = [...dialog.querySelectorAll('input')] as HTMLInputElement[];
    expect([make.disabled, address!.value]).toEqual([true, 'page']);
    fireEvent.change(ar!, { target: { value: 'عن الشركة' } });
    fireEvent.change(en!, { target: { value: 'About' } });
    expect(address!.value).toBe('about-2');
    fireEvent.change(address!, { target: { value: 'home' } });
    expect(within(dialog).getByText('العنوان ده مستخدم.')).toBeTruthy();
    expect(make.disabled).toBe(true);
    fireEvent.change(address!, { target: { value: 'company' } });
    fireEvent.change(dialog.querySelector('select')!, { target: { value: 'home' } });
    fireEvent.click(make);
    await waitFor(() => expect(client.create).toHaveBeenCalled());
    const made = vi.mocked(client.create).mock.calls[0]![0];
    expect(made).toMatchObject({ slug: 'company', titles: { ar: 'عن الشركة', en: 'About' } });
    expect(made.tree.sections.map((s) => s.content)).toMatchObject(PAGE().sections.map((s) => (s.type === 'faq' ? { title: s.content.title } : {})));
    expect(made.tree.sections.some((s) => PAGE().sections.some((was) => was.id === s.id))).toBe(false);
    await waitFor(() => expect(document.querySelector('dialog')).toBeNull());
  });

  it('hides, renames and deletes a page, and keeps the home page and the site’s own pages', async () => {
    await open();
    fireEvent.click(screen.getByRole('button', { name: 'الصفحات: جديدة، اسم، إخفاء' }));
    const dialog = document.querySelector('dialog')!;
    const row = (address: string) => within(dialog).getByText(address).closest('li')!;
    expect(within(row('/')).queryByText('احذفها')).toBeNull();
    expect(within(row('/')).queryByText('اخفيها عن الزوار')).toBeNull();
    fireEvent.click(within(dialog).getByText('/shop'));
    expect(within(row('/shop')).queryByText('احذفها')).toBeNull();
    fireEvent.click(within(row('/shop')).getByText('اخفيها عن الزوار'));
    await waitFor(() => expect(client.hide).toHaveBeenCalledWith('shop', true));
    fireEvent.click(within(dialog).getByText('/about'));
    fireEvent.change(row('/about').querySelector('input')!, { target: { value: 'حكايتنا' } });
    fireEvent.click(within(row('/about')).getByText('احفظ الاسم'));
    await waitFor(() => expect(client.rename).toHaveBeenCalledWith('about', { ar: 'حكايتنا' }));
    await waitFor(() => expect((within(row('/about')).getByText('احذفها') as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(within(row('/about')).getByText('احذفها'));
    fireEvent.click(await within(dialog).findByText('رجّع الصفحة تاني'));
    await waitFor(() => expect(client.bringBack).toHaveBeenCalledWith('about'));
  });

  it('shows the records that come by themselves, or the owner’s own choice in his order', async () => {
    const form = await pick();
    const goods = within(form).getByRole('group', { name: 'المنتجات' });
    fireEvent.click(within(goods).getByRole('button', { name: 'شوية من كل فئة' }));
    await waitFor(() => expect(last()?.data).toEqual({ rows: { source: 'inventory.category_rows', mode: 'query' } }));
    const most = screen.getByRole('textbox', { name: 'أقصى عدد يظهر' });
    fireEvent.change(most, { target: { value: '٩' } });
    expect(screen.getByText('اكتب عدد من 1 لحد 2.')).toBeTruthy();
    fireEvent.change(most, { target: { value: '١' } });
    expect(screen.queryByText('اكتب عدد من 1 لحد 2.')).toBeNull();
    await waitFor(() => expect(last().data).toEqual({ rows: { source: 'inventory.category_rows', mode: 'query', limit: 1 } }));
    fireEvent.click(within(goods).getByRole('button', { name: 'أختارها بنفسي' }));
    fireEvent.change(await within(goods).findByRole('searchbox'), { target: { value: 'قياس' } });
    await waitFor(() => expect(within(goods).queryByRole('button', { name: 'كاوية' })).toBeNull());
    fireEvent.click(await within(goods).findByRole('button', { name: 'جهاز قياس' }));
    fireEvent.change(within(goods).getByRole('searchbox'), { target: { value: '' } });
    fireEvent.click(await within(goods).findByRole('button', { name: 'كاوية' }));
    fireEvent.click(await within(goods).findByRole('button', { name: 'طلّع «كاوية» لفوق' }));
    expect(within(goods).queryByRole('searchbox')).toBeNull(); // as many as fit
    await waitFor(() => expect(last().data).toEqual({ rows: { source: 'inventory.shop_products', mode: 'pick', ids: ['p3', 'p2'] } }));
    // An item of a list has records of its own, and they go with it.
    fireEvent.click(within(form).getByRole('button', { name: 'بكام؟' }));
    fireEvent.click(within(form).getByRole('button', { name: 'منتجات من الموقع' }));
    await waitFor(() => expect(last().data).toMatchObject({ 'items.i_bbbb.goods': { source: 'inventory.products', mode: 'query' } }));
    fireEvent.click(within(form).getByRole('button', { name: 'شيل «بكام؟»' }));
    await waitFor(() => expect(Object.keys(last().data!)).toEqual(['rows']));
  });

  it('undoes a run of typing in one step, and puts it back', async () => {
    const form = await pick();
    const title = () => box(form, 'العنوان عربي') as HTMLTextAreaElement;
    vi.spyOn(Date, 'now').mockReturnValue(Date.now()); // however long the machine takes, he typed without a pause
    for (const value of ['ع', 'عن', 'عنو']) fireEvent.change(title(), { target: { value } });
    fireEvent.keyDown(window, { key: 'z', ctrlKey: true });
    expect(title().value).toBe('أسئلة الناس');
    expect((screen.getByRole('button', { name: 'تراجع' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'رجّعها' }));
    expect(title().value).toBe('عنو');
  });

  it('duplicates, moves and deletes a section', async () => {
    await pick();
    fireEvent.click(screen.getByRole('button', { name: 'كرّره' }));
    await waitFor(() => expect(saves.at(-1)?.sections).toHaveLength(3));
    expect(screen.getAllByRole('button', { name: /الأسئلة أسئلة الناس/ })[1]!.getAttribute('aria-current')).toBe('true');
    fireEvent.click(screen.getByRole('button', { name: 'احذفه' }));
    await waitFor(() => expect(saves.at(-1)?.sections.map((s) => s.id)).toEqual(['s_first', 's_second']));
    expect(screen.getByText('اختار قسم من القايمة أو دوس عليه في المعاينة.')).toBeTruthy();
  });

  it('shows both screens, puts a saved draft on them, and opens the section pressed there', async () => {
    await open();
    const phone = (await screen.findByTitle('المعاينة على الموبايل')) as HTMLIFrameElement, computer = screen.getByTitle('المعاينة على الكمبيوتر') as HTMLIFrameElement;
    expect(phone.src).toBe('https://shop-c.example/_preview/pass/home?lang=ar');
    const heard: unknown[] = [];
    vi.spyOn(computer.contentWindow!, 'postMessage').mockImplementation(((message: unknown, to: unknown) => { heard.push([message, to]); }) as never);
    const from = (data: object, origin = 'https://shop-c.example', source: Window | null = phone.contentWindow) => act(() => { window.dispatchEvent(new MessageEvent('message', { data, origin, source })); });
    from({ mz: 'preview', at: 'pick', section: 's_first' }, 'https://elsewhere.example');
    from({ mz: 'preview', at: 'pick', section: 's_first' }, 'https://shop-c.example', window);
    expect(screen.getByText('اختار قسم من القايمة أو دوس عليه في المعاينة.')).toBeTruthy();
    from({ mz: 'preview', at: 'ready' });
    from({ mz: 'preview', at: 'pick', section: 's_first' });
    const form = screen.getByRole('complementary', { name: 'القسم اللي اخترته' });
    expect(heard).toContainEqual([{ mz: 'editor', do: 'show', section: 's_first' }, 'https://shop-c.example']);
    fireEvent.change(box(form, 'العنوان عربي'), { target: { value: 'عنوان' } });
    await waitFor(() => expect(heard).toContainEqual([{ mz: 'editor', do: 'refresh' }, 'https://shop-c.example']));
  });

  it('puts on a draft that was saved while the page was still opening, once', async () => {
    const form = await pick();
    const computer = (await screen.findByTitle('المعاينة على الكمبيوتر')) as HTMLIFrameElement;
    const heard: unknown[] = [];
    vi.spyOn(computer.contentWindow!, 'postMessage').mockImplementation(((message: unknown) => { heard.push(message); }) as never);
    const asked = () => heard.filter((m) => (m as { do: string }).do === 'refresh').length;
    const ready = () => act(() => { window.dispatchEvent(new MessageEvent('message', { data: { mz: 'preview', at: 'ready' }, origin: 'https://shop-c.example', source: computer.contentWindow })); });
    ready();
    expect(asked()).toBe(0);
    fireEvent.change(box(form, 'العنوان عربي'), { target: { value: 'عنوان' } });
    await waitFor(() => expect(asked()).toBe(1));
    ready();
    ready();
    expect(asked()).toBe(2);
  });

  it('shows the page in the language he writes in, and opens it again only when that changes', async () => {
    const form = await pick();
    const page = () => screen.getByTitle('المعاينة على الكمبيوتر') as HTMLIFrameElement;
    const shown = () => new URL(page().src).searchParams.get('lang');
    await waitFor(() => expect(shown()).toBe('ar'));
    const first = page();
    const [arabic, english] = [box(form, 'العنوان عربي'), box(form, 'العنوان English')];
    fireEvent.input(arabic, { target: { value: 'عنوان' } });
    fireEvent.focus(english);
    fireEvent.click(english);
    expect(page()).toBe(first);
    fireEvent.input(english, { target: { value: 'N' } });
    expect(shown()).toBe('en');
    const second = page();
    fireEvent.input(english, { target: { value: 'New title' } });
    fireEvent.focus(arabic);
    expect(page()).toBe(second);
  });

  it('says which field was refused, and that the page was changed somewhere else', async () => {
    const form = await pick();
    vi.mocked(client.save).mockRejectedValueOnce(new EditorError(422, '', [{ path: 'sections.0.content.title.ar', message: 'is longer than 20 characters' }]));
    fireEvent.change(box(form, 'العنوان عربي'), { target: { value: 'ك'.repeat(21) } });
    expect(await screen.findByText(/أطول من ٢٠ حرف/, undefined)).toBeTruthy();
    expect(screen.getByText('ما اتحفظش')).toBeTruthy();
    token += 1; // someone else saved
    fireEvent.change(box(form, 'العنوان عربي'), { target: { value: 'قصير' } });
    fireEvent.click(await screen.findByRole('button', { name: 'افتح آخر نسخة' }));
    await screen.findByText('محفوظ');
    expect(await screen.findByRole('button', { name: /الأسئلة أسئلة الناس/ })).toBeTruthy();
  });

  it('lists what is missing and what can wait before publishing, and publishes what was typed a moment ago', async () => {
    const form = await pick();
    fireEvent.change(box(form, 'العنوان عربي'), { target: { value: 'آخر كلمة' } });
    const missing = { document: { id: 'home', kind: 'page', slug: 'home' }, path: 'sections.0.content.title.en', message: 'is empty in this language', level: 'must' };
    const waits = { document: { id: 'site', kind: 'site', slug: null }, path: 'identity.name.en', message: 'is empty in this language', level: 'can_wait' } as const;
    vi.mocked(client.check).mockResolvedValueOnce({ documents: [{ id: 'home' }], first_shown: [], problems: [missing, waits as never], search_engines: true });
    fireEvent.click(screen.getByRole('button', { name: 'انشر' }));
    const dialog = document.querySelector('dialog')!;
    const [first] = await within(dialog).findAllByText('مش مكتوب باللغة دي', undefined);
    expect(last().content.title).toEqual({ ar: 'آخر كلمة', en: 'Questions' });
    expect(within(dialog).getByText('ممكن تستنى')).toBeTruthy();
    expect(within(dialog).getByText('الموقع كله · الاسم واللوجو · English')).toBeTruthy();
    expect(within(dialog).queryByText('انشر')).toBeNull();
    expect(within(dialog).queryByText('موقعك مش ظاهر في جوجل.')).toBeNull();
    expect(first!.closest('button')!.textContent).toContain('افتح القسم');
    fireEvent.click(first!);
    expect(document.querySelector('dialog')).toBeNull();
    expect(box(screen.getByRole('complementary', { name: 'القسم اللي اخترته' }), 'العنوان عربي')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'انشر' }));
    fireEvent.click(await within(document.querySelector('dialog')!).findByText('انشر'));
    expect(await screen.findByText('الناس شايفة آخر نسخة من موقعك دلوقتي.')).toBeTruthy();
    expect(within(document.querySelector('dialog')!).getByText('افتح موقعك').getAttribute('href')).toBe('https://shop-c.example/');
    fireEvent.click(within(document.querySelector('dialog')!).getByText('غيّرها'));
    expect(await screen.findByRole('checkbox', { name: 'يظهر في جوجل' })).toBeTruthy();
  });

  it('says which services the site doesn’t show, and puts them there only when the owner presses', async () => {
    await open();
    const nothing = { documents: [], first_shown: [], problems: [], search_engines: true };
    const left = { source: 'helpdesk.service_prices', line: { ar: 'خدمات مش ظاهرة في الموقع: 2', en: 'Services not shown on the site: 2' }, detail: { ar: 'خدماتك التانية ظاهرة.', en: 'Your other services show.' }, agree: null, can: true, live: true };
    vi.mocked(client.check).mockResolvedValueOnce({ ...nothing, left_out: [left, { ...left, source: 'x.y', line: { ar: 'مش من حقه', en: '' }, can: false }] }).mockResolvedValue({ ...nothing, left_out: [] });
    fireEvent.click(screen.getByRole('button', { name: 'انشر' }));
    const dialog = document.querySelector('dialog')!;
    expect(await within(dialog).findByText('خدمات مش ظاهرة في الموقع: 2')).toBeTruthy();
    expect(within(dialog).getByText('مش من حقه')).toBeTruthy();
    expect(client.showLeftOut).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByText('اعرضها في الموقع')); // one only: he may press for the first, not for the second
    await waitFor(() => expect(client.showLeftOut).toHaveBeenCalledWith(left));
    expect(await within(dialog).findByText('بقت ظاهرة على موقعك.')).toBeTruthy();
    expect(within(dialog).queryByText('خدمات مش ظاهرة في الموقع: 2')).toBeNull();
  });

  it('names the pages that go public for the first time, and keeps the one the owner hides there', async () => {
    await open();
    const all = { documents: [{ id: 'home' }], problems: [], search_engines: true };
    vi.mocked(client.check).mockResolvedValueOnce({ ...all, first_shown: [{ id: 'home', slug: 'home' }, { id: 'about', slug: 'about', empty: true }] })
      .mockResolvedValue({ ...all, first_shown: [{ id: 'home', slug: 'home' }] });
    fireEvent.click(screen.getByRole('button', { name: 'انشر' }));
    const dialog = document.querySelector('dialog')!;
    expect(await within(dialog).findByText('صفحات هتظهر للناس لأول مرة')).toBeTruthy();
    expect(within(dialog).getAllByText('لسه فاضية')).toHaveLength(1);
    const hides = within(dialog).getAllByText('سيبها مخفية');
    expect(hides).toHaveLength(1); // the home page can't be hidden
    fireEvent.click(hides[0]!);
    await waitFor(() => expect(client.hide).toHaveBeenCalledWith('about', true));
    await waitFor(() => expect(within(dialog).queryByText('/about')).toBeNull());
    // Another page appeared since the list was drawn: nothing is published, and the list is shown again.
    vi.mocked(client.publish).mockRejectedValueOnce(new EditorError(409, '', []));
    fireEvent.click(await within(dialog).findByText('انشر'));
    expect(await within(dialog).findByText('القايمة اتغيّرت. راجعها وانشر تاني.')).toBeTruthy();
    fireEvent.click(within(dialog).getByText('انشر'));
    await waitFor(() => expect(client.publish).toHaveBeenLastCalledWith(['home']));
    expect(await screen.findByText('الناس شايفة آخر نسخة من موقعك دلوقتي.')).toBeTruthy();
  });

  it('shows an older version as it was, and brings it back as an edit that can be undone', async () => {
    dialogs.showModal = function (this: HTMLDialogElement) { this.open = true; };
    await open();
    fireEvent.click(document.querySelector('.se-layer')!);
    expect(document.querySelector('.se-panes.on-form')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'النسخ القديمة' }));
    const list = await screen.findByRole('dialog', { name: 'النسخ القديمة: الرئيسية' });
    const live = await within(list).findByRole('button', { name: /المنشور دلوقتي · سارة/ });
    expect(live.getAttribute('aria-pressed')).toBe('false');
    expect(within(list).getAllByRole('heading', { level: 3 })).toHaveLength(2);
    fireEvent.click(within(list).getByRole('button', { name: /اتنشرت/ }));
    expect([...list.querySelectorAll('iframe')].map((f) => new URL(f.src).searchParams.get('version'))).toEqual(['v3', 'v3']);
    fireEvent.click(within(list).getByRole('button', { name: 'رجّع النسخة دي' }));
    await saved();
    expect(client.version).toHaveBeenCalledWith('home', 'v3');
    expect(client.keepVersion).toHaveBeenCalledWith('home');
    expect(last().content.title).toEqual({ ar: 'أسئلة زمان' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.querySelector('.se-panes.on-page')).toBeTruthy(); // a phone shows the page that came back
    fireEvent.click(screen.getByRole('button', { name: 'تراجع' }));
    await saved(2);
    expect(last().content.title).toMatchObject({ ar: 'أسئلة الناس' });
  });

  it('puts the whole site back to what is published after naming what would go', async () => {
    dialogs.showModal = function (this: HTMLDialogElement) { this.open = true; };
    client.versions = vi.fn(async () => []);
    await open();
    fireEvent.click(screen.getByRole('button', { name: 'النسخ القديمة' }));
    const list = await screen.findByRole('dialog', { name: /النسخ القديمة/ });
    await within(list).findByText(/لسه مفيش نسخ قديمة/);
    fireEvent.click(within(list).getByRole('button', { name: 'رجّع الموقع كله زي ما هو منشور' }));
    await within(list).findByText('التعديلات اللي ما اتنشرتش هتتشال من: الرئيسية. وهتفضل موجودة في النسخ القديمة.');
    expect(client.discard).not.toHaveBeenCalled();
    fireEvent.click(within(list).getByRole('button', { name: 'رجّع الموقع' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(client.discard).toHaveBeenCalledTimes(1);
  });

  it('is one screen at a time on a phone: the page, its sections, then the fields of the chosen one', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('max-width'), media: q, addEventListener() {}, removeEventListener() {} }));
    await open();
    const at = () => screen.getByRole('group', { name: 'إيه اللي على الشاشة' }).querySelector('[aria-pressed=true]')?.textContent;
    const tab = (name: string) => within(screen.getByRole('group', { name: 'إيه اللي على الشاشة' })).getByRole('button', { name }) as HTMLButtonElement;
    expect(at()).toBe('المعاينة');
    expect(tab('تعديل القسم').disabled).toBe(true);
    expect(screen.queryByTitle('المعاينة على الكمبيوتر')).toBeNull();
    fireEvent.click(tab('الأقسام'));
    fireEvent.click(screen.getByRole('button', { name: /الأسئلة أسئلة الناس/ }));
    expect(at()).toBe('تعديل القسم');
    fireEvent.click(tab('الأقسام'));
    fireEvent.click(screen.getByRole('button', { name: 'احذفه' }));
    expect(at()).toBe('الأقسام');
    expect(tab('تعديل القسم').disabled).toBe(true);
  });

  it('resizes a pane from the keyboard and remembers it', async () => {
    await open();
    const line = screen.getByRole('separator', { name: 'عرض خانات القسم' });
    fireEvent.keyDown(line, { key: 'ArrowRight' });
    expect(Number(line.getAttribute('aria-valuenow'))).not.toBe(420);
    expect(localStorage.getItem('mizan.editor.end')).toBe(line.getAttribute('aria-valuenow'));
  });

  it('speaks English when it was chosen here', async () => {
    localStorage.setItem(SIMPLE_LANG_KEY, 'en');
    render(<SiteEditor apiBase="/api" name="Shop" home="/" client={client} />);
    fireEvent.click(await screen.findByRole('button', { name: /Questions/ }));
    expect(screen.getByRole('button', { name: 'Publish' })).toBeTruthy();
    expect(document.documentElement.dir).toBe('ltr');
  });

  it('has English words for everything it says', () => {
    const here = 'src/platform/site/simple/editor';
    const source = readdirSync(here).filter((f) => /\.tsx?$/.test(f) && !/test|editorStrings/.test(f)).map((f) => readFileSync(`${here}/${f}`, 'utf8')).join('\n')
      .replace(/\/\/.*$/gm, '').replace(/(ar|en): '[^']*'/g, '');
    const words = [...source.matchAll(/'([^'\n]*[\u0600-\u06FF][^'\n]*)'/g)].map((m) => m[1]!).filter((w) => w !== 'عربي');
    expect(words.length).toBeGreaterThan(60);
    expect(words.filter((w) => !hasString(w))).toEqual([]);
  });
});
