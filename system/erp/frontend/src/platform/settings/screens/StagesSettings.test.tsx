// @vitest-environment jsdom
// Settings › Stages (ERP-GAPS G3): the activity's stages listed in order, renaming one (only the
// names that changed are sent), hiding one that isn't required, and a required one can't be hidden.
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';

const state = vi.hoisted(() => ({get: vi.fn(), put: vi.fn(), del: vi.fn()}));
vi.mock('@/lib/api', () => ({api: {get: state.get, put: state.put, del: state.del}, ApiError: class extends Error {}}));

import StagesSettings, {type Stage} from './StagesSettings';

function stage(id: string, name: string, over: Partial<Stage> = {}): Stage {
  const base = {id, name, name_en: null, kind: 'active' as const, public: 1, notify: false, required: false, hidden: false, changed: false};
  return {...base, declared: {name, name_en: null, public: 1}, ...over};
}

const listing = {records: [{record: 'website_order', label: 'طلبات الموقع', label_en: 'Website orders', stages: [
  stage('pending', 'جديد', {kind: 'open', required: true}),
  stage('confirmed', 'مؤكد', {required: true, notify: true}),
  stage('preparing', 'بيتحضّر'),
  stage('cancelled', 'ملغي', {kind: 'cancelled', required: true}),
]}]};

function mount() {
  const qc = new QueryClient({defaultOptions: {queries: {retry: false}}});
  return render(<QueryClientProvider client={qc}><StagesSettings /></QueryClientProvider>);
}

afterEach(() => { cleanup(); for (const f of Object.values(state)) f.mockReset(); });

describe('StagesSettings', () => {
  it('renames «مؤكد» and hides a stage that is not required', async () => {
    state.get.mockResolvedValue(listing);
    state.put.mockResolvedValue({});
    mount();
    const rows = await screen.findAllByRole('listitem');
    expect(rows.map((r) => within(r).getByText(/جديد|مؤكد|بيتحضّر|ملغي/, {selector: 'p'}).textContent)).toEqual(['جديد', 'مؤكد', 'بيتحضّر', 'ملغي']);
    // Required stages offer no «إخفاء».
    expect(within(rows[1]).queryByRole('button', {name: 'إخفاء'})).toBeNull();

    fireEvent.click(within(rows[1]).getByRole('button', {name: 'تغيير الاسم'}));
    fireEvent.change(screen.getByLabelText('الاسم'), {target: {value: 'اتأكد'}});
    fireEvent.change(screen.getByLabelText('الاسم بالإنجليزي'), {target: {value: 'Accepted'}});
    expect((screen.getByRole('checkbox', {name: /إخفاء المرحلة/}) as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', {name: 'حفظ'}));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith('/settings/stages/website_order/confirmed',
      {name: 'اتأكد', name_en: 'Accepted', hidden: false, customer_sees: null}));

    fireEvent.click(within(rows[2]).getByRole('button', {name: 'إخفاء'}));
    await waitFor(() => expect(state.put).toHaveBeenLastCalledWith('/settings/stages/website_order/preparing',
      {name: '', name_en: '', hidden: true, customer_sees: null}));
  });

  it('says what customers read when the activity words a stage for them, and that a new name is for them too', async () => {
    state.get.mockResolvedValue({records: [{...listing.records[0], stages: [stage('received', 'تم الاستلام', {kind: 'open', required: true}),
      stage('quote_sent', 'مستني موافقة العميل', {kind: 'waiting', customer_name: 'بانتظار موافقتك على التكلفة'})]}]});
    mount();
    const [received, quote] = await screen.findAllByRole('listitem');
    expect(within(received).queryByText(/العميل بيقراها/)).toBeNull();
    expect(within(quote).getByText('العميل بيقراها: «بانتظار موافقتك على التكلفة»')).toBeTruthy();
    fireEvent.click(within(quote).getByRole('button', {name: 'تغيير الاسم'}));
    expect(screen.getByText(/هيقرا الاسم الجديد/)).toBeTruthy();
  });

  it('always shows a closed stage to customers: no way to keep «ملغي» from them', async () => {
    state.get.mockResolvedValue(listing);
    state.put.mockResolvedValue({});
    mount();
    const rows = await screen.findAllByRole('listitem');
    expect(within(rows[3]).getByText('العميل يشوفها')).toBeTruthy();
    fireEvent.click(within(rows[3]).getByRole('button', {name: 'تغيير الاسم'}));
    const sees = screen.getByRole('checkbox', {name: /العميل يشوف/}) as HTMLInputElement;
    expect(sees.checked && sees.disabled).toBe(true);
    expect(screen.getByText(/العميل بيشوفها دايمًا/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', {name: 'حفظ'}));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith('/settings/stages/website_order/cancelled',
      {name: '', name_en: '', hidden: false, customer_sees: null}));
  });

  it('keeps a stage from customers and resets a changed one', async () => {
    const changed = {records: [{...listing.records[0], stages: [
      listing.records[0].stages[0],
      stage('confirmed', 'اتأكد', {required: true, changed: true, declared: {name: 'مؤكد', name_en: null, public: 1}}),
    ]}]};
    state.get.mockResolvedValue(changed);
    state.put.mockResolvedValue({});
    state.del.mockResolvedValue(undefined);
    mount();
    const rows = await screen.findAllByRole('listitem');
    expect(within(rows[1]).getByText(/اسمها في النشاط/).textContent).toContain('مؤكد');
    fireEvent.click(within(rows[1]).getByRole('button', {name: 'تغيير الاسم'}));
    fireEvent.click(screen.getByRole('checkbox', {name: /العميل يشوف/}));
    fireEvent.click(screen.getByRole('button', {name: 'حفظ'}));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith('/settings/stages/website_order/confirmed',
      {name: 'اتأكد', name_en: '', hidden: false, customer_sees: false}));
    fireEvent.click(within(rows[1]).getByRole('button', {name: 'رجّعها زي النشاط'}));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', {name: 'رجّعها زي النشاط'}));
    await waitFor(() => expect(state.del).toHaveBeenCalledWith('/settings/stages/website_order/confirmed'));
  });
});
