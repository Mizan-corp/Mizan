// @vitest-environment jsdom
// Settings in English (E1-06b part 2). The page lays out left to right in English and writes its
// own words in English; Settings › Fields names the built-in fields by the English their module
// declares (they were Arabic only), and Settings › Stages names stages by their English names. The
// owner's field with no English name shows as written, marked lang="ar".
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {arabicShown} from '@app/testing/arabicShown';

const state = vi.hoisted(() => ({get: vi.fn(), post: vi.fn()}));
vi.mock('@/lib/api', () => ({api: {get: state.get, post: state.post, put: vi.fn(), del: vi.fn(), patch: vi.fn()}, ApiError: class extends Error {}}));
vi.mock('@/stores/auth', () => ({
  useAuth: (sel: any) => sel({can: () => true, user: {id: 'u1', acting_role: {id: 'r1'}}}),
}));
vi.mock('./WorkspaceSettings', () => ({default: () => null}));

import SettingsPage from './SettingsPage';
import {useI18nStore} from '@/i18n';

const custom = (key: string, label: string, label_en: string) => ({key, label, label_en, type: 'text', required: false, searchable: false,
  sensitive: false, public: false, own: true, changed: false, hidden: false, options: []});
const FIELDS = {types: ['text', 'number', 'choice'], records: [
  {record: 'product', label: 'المنتجات', label_en: 'Products', builtin: [
    {key: 'name', label: 'الاسم', label_en: 'Name'}, {key: 'barcode', label: 'الباركود', label_en: 'Barcode'},
    {key: 'retail_price', label: 'سعر التجزئة', label_en: 'Retail price'}],
   fields: [custom('imei', 'رقم IMEI', 'IMEI'), custom('cover', 'لون الغلاف', '')]},
  {record: 'customer', label: 'العملاء', label_en: 'Customers', builtin: [{key: 'name', label: 'اسم العميل أو المؤسسة', label_en: 'Customer or company name'}], fields: []},
]};
const stage = (id: string, name: string, name_en: string, over: object = {}) => ({id, name, name_en, kind: 'active', public: 1, notify: false,
  required: false, hidden: false, changed: false, declared: {name, name_en, public: 1}, ...over});
const STAGES = {records: [{record: 'website_order', label: 'طلبات الموقع', label_en: 'Website orders', stages: [
  stage('pending', 'جديد', 'New', {kind: 'open', required: true}), stage('confirmed', 'مؤكد', 'Confirmed', {required: true, notify: true}),
  stage('cancelled', 'ملغي', 'Cancelled', {kind: 'cancelled', required: true})]}]};
const CATALOG = {catalog: [
  {id: 'helpdesk', name: 'مكتب الدعم', name_en: 'Help Desk', is_installed: true},
  {id: 'loyalty', name: 'الولاء', name_en: 'Loyalty', is_installed: false},
]};

function serve() {
  state.get.mockImplementation(async (url: string) => {
    if (url === '/modules') return CATALOG;
    if (url === '/settings/fields') return FIELDS;
    if (url === '/settings/stages') return STAGES;
    if (url === '/modules/helpdesk/settings') return {module_id: 'helpdesk', module_name: 'مكتب الدعم', schema: [], values: {},
      variation: {id: 'standard', source: 'activity', editable: false}};
    throw new Error('unexpected ' + url);
  });
}

async function mount(locale: 'ar' | 'en') {
  useI18nStore.getState().setLocale(locale);
  serve();
  const qc = new QueryClient({defaultOptions: {queries: {retry: false}}});
  render(<QueryClientProvider client={qc}><SettingsPage /></QueryClientProvider>);
  await screen.findByRole('button', {name: locale === 'en' ? /Help Desk/ : /مكتب الدعم/});
}

afterEach(() => {
  cleanup();
  useI18nStore.getState().setLocale('ar');
  vi.clearAllMocks();
});

describe('Settings in English', () => {
  it('lays the page out left to right and lists the modules by their English names', async () => {
    await mount('en');
    expect(screen.getByRole('heading', {name: 'Settings'})).toBeTruthy();
    expect(screen.getByRole('heading', {name: 'Settings'}).closest('[dir]')?.getAttribute('dir')).toBe('ltr');
    const nav = screen.getByRole('navigation', {name: 'Module settings'});
    expect(within(nav).getAllByRole('button').map((b) => b.textContent)).toEqual(['Help Desk', 'LoyaltyNot turned on in this workspace']);
    expect(arabicShown()).toEqual([]);
    fireEvent.click(within(nav).getByRole('button', {name: /Help Desk/}));
    expect(await screen.findByText('No options are registered for this module yet. That does not mean it is off.')).toBeTruthy();
    expect(screen.getByRole('heading', {name: 'Help Desk'})).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });

  it('names the built-in fields in English in Settings › Fields', async () => {
    await mount('en');
    fireEvent.click(screen.getByRole('button', {name: /^Fields/}));
    expect(await screen.findByText('Name, Barcode, Retail price')).toBeTruthy();
    expect(screen.getByText('IMEI')).toBeTruthy();
    expect(screen.getAllByText('لون الغلاف')[0].closest('[lang="ar"]')).toBeTruthy();
    expect(arabicShown(document.body, ['لون الغلاف'])).toEqual([]);
  });

  it('names stages in English in Settings › Stages', async () => {
    await mount('en');
    fireEvent.click(screen.getByRole('button', {name: /^Stages/}));
    await screen.findByText('Confirmed');
    await waitFor(() => expect(arabicShown()).toEqual([]));
  });

  it('keeps the Arabic page as it was', async () => {
    await mount('ar');
    expect(screen.getByRole('heading', {name: 'الإعدادات'}).closest('[dir]')?.getAttribute('dir')).toBe('rtl');
    fireEvent.click(screen.getByRole('button', {name: /^الحقول/}));
    expect(await screen.findByText('الاسم، الباركود، سعر التجزئة')).toBeTruthy();
  });
});
