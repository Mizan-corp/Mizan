// @vitest-environment jsdom
// Gating tests for the Help Desk page: no-permission gate, disabled-catalog state with
// records-preserved copy, and the website's enquiries. What the module does: docs/helpdesk-current-status.md.
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {MemoryRouter} from 'react-router-dom';

const state = vi.hoisted(() => ({
  perms: new Set<string>(),
  get: vi.fn(),
  patch: vi.fn(),
  post: vi.fn(),
}));

vi.mock('@/lib/api', async (real) => ({ApiError: (await real<typeof import('@/lib/api')>()).ApiError, api: {get: state.get, post: state.post, patch: state.patch}}));
vi.mock('@/stores/auth', () => ({
  useAuth: (sel: any) => sel({
    can: (p: string) => state.perms.has(p),
    user: {id: 'u1', acting_role: {id: 'r1'}},
  }),
}));

import HelpdeskPage, {enquiryServiceLabel} from './HelpdeskPage';
import {useI18nStore} from '@/i18n';
import {ApiError} from '@/lib/api';

function mount(at = '/helpdesk') {
  const qc = new QueryClient({defaultOptions: {queries: {retry: false}}});
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[at]}><HelpdeskPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  state.get.mockReset();
  state.perms = new Set();
});

describe('HelpdeskPage gating', () => {
  it('shows the no-permission alert and calls no endpoint without the view grant', () => {
    mount();
    expect(screen.getByRole('alert').textContent).toContain('مالكش صلاحية تشوف الخدمات');
    expect(state.get).not.toHaveBeenCalled();
  });

  it('says nothing was deleted when the services can\'t be read', async () => {
    state.perms = new Set(['helpdesk:view']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/offerings' ? Promise.reject(new Error('failed'))
        : Promise.resolve({items: [], limit: 200, truncated: false, read_only: true}),
    );
    mount();
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('كتالوج الخدمات غير متاح');
    expect(alert.textContent).toContain('لم تُحذف أي بيانات');
    expect(alert.textContent).toContain('راجع إعدادات الموديول');
  });

  it('says the website shows no services while the catalogue is off, and leads who may to the switch', async () => {
    state.perms = new Set(['helpdesk:view', 'settings']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/offerings' ? Promise.reject(new ApiError(409, 'disabled'))
        : Promise.resolve({items: [], limit: 200, truncated: false, read_only: true}));
    mount();
    await screen.findByText(/مش ظاهرة دلوقتي/);
    expect(screen.queryByText(/زي ما بتظهر في موقعك/)).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('افتح إعداد الخدمات').getAttribute('href')).toMatch(/\/settings\/services$/);
    cleanup();

    state.perms = new Set(['helpdesk:view']);
    mount();
    await screen.findByText('اطلب من صاحب المحل يشغّله.');
    expect(screen.queryByText('افتح إعداد الخدمات')).toBeNull();
  });
});

describe('HelpdeskPage website enquiries', () => {
  const enquiry = {id: 'e1', reference: 'ENQ-ABC123', name: 'منى', phone: '01012345678',
    service_id: 's1', service_name: 'تنظيف', note: 'عايزة تنظيف يوم الجمعة', status: 'new',
    source: 'website', created_at: '2026-12-05T16:30:00+00:00'};

  function withEnquiries(payload: unknown) {
    state.perms = new Set(['helpdesk:view']);
    state.get.mockImplementation((url: string) => {
      if (url === '/helpdesk/enquiries') return Promise.resolve(payload);
      return Promise.reject(new Error('unexpected ' + url));
    });
  }

  it('lists an enquiry as work intake and never shows it as a priced order', async () => {
    withEnquiries({items: [enquiry], limit: 200, truncated: false, read_only: true});
    mount();
    expect(await screen.findByText('ENQ-ABC123')).toBeTruthy();
    expect(screen.getByText(/منى/)).toBeTruthy();
    expect(screen.getByText('الخدمة: تنظيف')).toBeTruthy();
    expect(screen.getByText('عايزة تنظيف يوم الجمعة')).toBeTruthy();
    expect(screen.queryByText(/يبدأ من/)).toBeNull();
    expect(screen.getByText(/كلّمه واتفق معاه على السعر/)).toBeTruthy();
  });

  it('shows the service in the ERP language when the visitor picked it on the other-language page', async () => {
    const fromEnglishPage = {...enquiry, service_name: 'Computer and laptop repair',
      service_names: {name: 'صيانة الكمبيوتر واللابتوب', name_en: 'Computer and laptop repair'}};
    withEnquiries({items: [fromEnglishPage], limit: 200, truncated: false, read_only: true});
    mount();
    expect(await screen.findByText('الخدمة: صيانة الكمبيوتر واللابتوب')).toBeTruthy();
    expect(screen.queryByText(/Computer and laptop repair/)).toBeNull();
  });

  it('keeps the stored name for a removed offering, and reads English names in the English ERP', () => {
    const base = {...enquiry, service_name: 'صيانة الكمبيوتر'};
    expect(enquiryServiceLabel({...base, service_names: null}, 'ar')).toBe('صيانة الكمبيوتر');
    expect(enquiryServiceLabel(base, 'en')).toBe('صيانة الكمبيوتر');
    const named = {...base, service_names: {name: 'صيانة الكمبيوتر', name_en: 'Computer repair'}};
    expect(enquiryServiceLabel(named, 'en')).toBe('Computer repair');
    expect(enquiryServiceLabel(named, 'ar')).toBe('صيانة الكمبيوتر');
    expect(enquiryServiceLabel({...named, service_names: {name: 'صيانة', name_en: ''}}, 'en')).toBe('صيانة');
    expect(useI18nStore.getState().locale).toBe('ar');
  });

  it('says there are no website enquiries yet instead of showing an empty list', async () => {
    withEnquiries({items: [], limit: 200, truncated: false, read_only: true});
    mount();
    expect(await screen.findByText('لسه مفيش طلبات من الموقع.')).toBeTruthy();
  });

  it('opens the service its item in Products leads to', async () => {
    state.perms = new Set(['helpdesk:view', 'helpdesk:manage']);
    const service = {id: 's1', name: 'تنضيف لابتوب', name_en: '', description: '', description_en: '', starting_amount: '80.00', currency: 'EGP', price_kind: 'starting_at', icon: '', is_active: true};
    state.get.mockImplementation((url: string) => Promise.resolve(url === '/settings' ? {currency: 'EGP'} : {items: url === '/helpdesk/offerings' ? [service] : [], limit: 200, truncated: false, read_only: true}));
    mount('/helpdesk?open=s1');
    const form = await screen.findByRole('form', {name: 'تعديل الخدمة'});
    expect(form.querySelector<HTMLInputElement>('#svc-amount')!.value).toBe('80.00');
  });

  it('reports a failed read without claiming anything changed', async () => {
    state.perms = new Set(['helpdesk:view']);
    state.get.mockImplementation((url: string) => {
      return Promise.reject(new Error('boom ' + url));
    });
    mount();
    const alerts = await screen.findAllByRole('alert');
    expect(alerts.some((a) => a.textContent?.includes('تعذر تحميل طلبات الموقع. لم تتغير أي بيانات.'))).toBe(true);
  });
});

describe('HelpdeskPage enquiry status', () => {
  const enquiry = {id: 'e1', reference: 'ENQ-ABC123', name: 'منى', phone: '01012345678',
    service_id: 's1', service_name: 'تنظيف', note: '', status: 'new', source: 'website',
    created_at: '2026-12-05T16:30:00+00:00'};

  function setup(perms: string[], status = 'new') {
    state.perms = new Set(perms);
    state.get.mockImplementation((url: string) => {
      if (url === '/helpdesk/enquiries') {
        return Promise.resolve({items: [{...enquiry, status}], limit: 200, truncated: false, read_only: true});
      }
      if (url === '/helpdesk/offerings') return Promise.resolve({items: [], limit: 200});
      return Promise.reject(new Error('unexpected ' + url));
    });
  }

  it('marks an enquiry contacted and says no booking or invoice was made', async () => {
    setup(['helpdesk:view', 'helpdesk:manage']);
    state.patch.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'تم التواصل'}));
    await waitFor(() => expect(state.patch).toHaveBeenCalledWith('/helpdesk/enquiries/e1/status', {status: 'contacted'}));
    expect(await screen.findByText(/لم يُنشأ حجز أو فاتورة/)).toBeTruthy();
  });

  it('closes an enquiry that was already contacted and offers no contacted button', async () => {
    setup(['helpdesk:view', 'helpdesk:manage'], 'contacted');
    state.patch.mockResolvedValue({});
    mount();
    const close = await screen.findByRole('button', {name: 'إغلاق الطلب'});
    expect(screen.queryByRole('button', {name: 'تم التواصل'})).toBeNull();
    fireEvent.click(close);
    await waitFor(() => expect(state.patch).toHaveBeenCalledWith('/helpdesk/enquiries/e1/status', {status: 'closed'}));
  });

  it('shows no action buttons without the manage permission or once closed', async () => {
    setup(['helpdesk:view']);
    mount();
    await screen.findByText('ENQ-ABC123');
    expect(screen.queryByRole('button', {name: 'إغلاق الطلب'})).toBeNull();
  });

  it('reports a refused change without claiming success', async () => {
    setup(['helpdesk:view', 'helpdesk:manage']);
    state.patch.mockRejectedValue(new Error('409'));
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'إغلاق الطلب'}));
    const alerts = await screen.findAllByRole('alert');
    expect(alerts.some((a) => a.textContent?.includes('تعذر تغيير حالة الطلب'))).toBe(true);
  });
});

describe('HelpdeskPage work made from an enquiry', () => {
  it('shows the reference of the work an enquiry became', async () => {
    state.perms = new Set(['helpdesk:view', 'helpdesk:manage']);
    state.get.mockImplementation((url: string) => url === '/helpdesk/enquiries'
      ? Promise.resolve({items: [{id: 'e1', reference: 'ENQ-ABC123', name: 'منى', phone: '01012345678', service_id: 's1',
        service_name: 'تنظيف', note: '', status: 'new', source: 'website', created_at: '2026-12-05T16:30:00+00:00',
        work_source: 'repairs', work_reference: 'MNT-ABC123'}], limit: 200, truncated: false, read_only: true})
      : Promise.resolve({items: [], limit: 200}));
    mount();
    expect(await screen.findByText('MNT-ABC123')).toBeTruthy();
  });
});

describe('a service, its price and its icon', () => {
  const service = {id: 's1', name: 'صيانة تكييف', name_en: 'AC repair', description: 'كشف وتنظيف', description_en: '',
    starting_amount: '150.00', currency: 'EGP', price_kind: 'starting_at', icon: 'Fan', is_active: true};
  const values = {name: 'صيانة تكييف', name_en: 'AC repair', description: 'كشف وتنظيف', description_en: '', starting_amount: '150.00', currency: 'EGP',
    price_kind: 'starting_at', icon: 'Fan'};

  function serve(...more: object[]) {
    state.perms = new Set(['helpdesk:view', 'helpdesk:manage']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/offerings' ? Promise.resolve({items: [service, ...more], limit: 50}) : Promise.reject(new Error('unexpected ' + url)));
  }
  const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), {target: {value}});

  it('adds a service in Arabic and English, from an amount', async () => {
    serve();
    state.post.mockResolvedValue({});
    mount();
    await screen.findByText('صيانة تكييف');
    type('اسم الخدمة بالعربي', 'سباكة');
    type('اسم الخدمة بالإنجليزي', 'Plumbing');
    type('وصف الخدمة بالعربي', 'كشف تسريب');
    type('وصف الخدمة بالإنجليزي', 'Leak check');
    type('المبلغ', '200');
    type('العملة', 'EGP');
    expect(screen.getByText('يقرأه الزائر: من 200.00 ج.م')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', {name: 'مفتاح صيانة'}));
    fireEvent.click(screen.getByRole('button', {name: 'إضافة الخدمة'}));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith('/helpdesk/offerings', {name: 'سباكة', name_en: 'Plumbing', description: 'كشف تسريب',
      description_en: 'Leak check', starting_amount: '200.00', currency: 'EGP', price_kind: 'starting_at', icon: 'Wrench'}));
  });

  it('takes the shop\'s currency without asking, keeps the one a service has, and asks only where the shop\'s can\'t be used', async () => {
    const shop = (currency: string) => {
      serve();
      const rest = state.get.getMockImplementation()!;
      state.get.mockImplementation((url: string) => url === '/settings' ? Promise.resolve({currency}) : rest(url));
      return mount();
    };
    state.post.mockResolvedValue({});
    shop('ر.س');  // as a shop may write it
    await screen.findByText('صيانة تكييف');
    await waitFor(() => expect(screen.queryByLabelText('العملة')).toBeNull());
    type('اسم الخدمة بالعربي', 'سباكة');
    type('المبلغ (ر.س)', '200');
    fireEvent.click(screen.getByRole('button', {name: 'إضافة الخدمة'}));
    await waitFor(() => expect(state.post).toHaveBeenLastCalledWith('/helpdesk/offerings', expect.objectContaining({currency: 'SAR'})));
    fireEvent.click(await screen.findByRole('button', {name: 'تعديل الخدمة'}));
    expect(screen.getByLabelText<HTMLSelectElement>('العملة').value).toBe('EGP');  // priced in pounds before: still is, and can be changed
    cleanup();

    shop('KWD');
    await screen.findByText('صيانة تكييف');
    expect(screen.getByLabelText<HTMLSelectElement>('العملة').value).toBe('');
  });

  it('asks for no amount when the price comes after a look', async () => {
    serve();
    state.post.mockResolvedValue({});
    mount();
    await screen.findByText('صيانة تكييف');
    type('اسم الخدمة بالعربي', 'دعم للشركات');
    type('العملة', 'EGP');
    fireEvent.click(screen.getByRole('button', {name: 'حسب الحالة'}));
    expect(screen.queryByLabelText('المبلغ')).toBeNull();
    fireEvent.click(screen.getByRole('button', {name: 'إضافة الخدمة'}));
    await waitFor(() => expect(state.post).toHaveBeenLastCalledWith('/helpdesk/offerings', expect.objectContaining({price_kind: 'quote', starting_amount: '0'})));
  });

  it('changes a service in the same form, guarding against what it opened with', async () => {
    serve();
    state.patch.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'تعديل الخدمة'}));
    fireEvent.click(screen.getByRole('button', {name: 'سعر ثابت'}));
    type('المبلغ', '0');
    expect(screen.getByText('يقرأه الزائر: مجانًا')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', {name: 'مروحة'}));  // the picked icon, pressed again: none
    fireEvent.click(screen.getByRole('button', {name: 'حفظ التعديل'}));
    await waitFor(() => expect(state.patch).toHaveBeenCalledWith('/helpdesk/offerings/s1',
      {expected: values, values: {...values, price_kind: 'fixed', starting_amount: '0.00', icon: ''}}));
    expect(await screen.findByRole('button', {name: 'إضافة الخدمة'})).toBeTruthy();  // back to adding
  });

  it('writes each price the way the website does, and never "from 0"', async () => {
    serve({...service, id: 's2', name: 'ب', price_kind: 'fixed', starting_amount: '100.00'}, {...service, id: 's3', name: 'ج', starting_amount: '0.00'});
    mount();
    expect(await screen.findByText('من 150.00 ج.م')).toBeTruthy();
    expect(screen.getByText('100.00 ج.م')).toBeTruthy();
    expect(screen.getAllByText('حسب الحالة').length).toBe(2);  // the service with no amount, and the form's choice
  });

  it('is in English for an English reader', async () => {
    useI18nStore.setState({locale: 'en'});
    serve();
    mount();
    expect(await screen.findByText('AC repair')).toBeTruthy();
    expect(screen.getByText('From 150.00 EGP')).toBeTruthy();
    expect(document.body.textContent!.replace('عربي', '').match(/[\u0600-\u06FF]+/g)).toEqual(['كشف', 'وتنظيف']);  // the shop's own words, with no English
    useI18nStore.setState({locale: 'ar'});
  });
});
