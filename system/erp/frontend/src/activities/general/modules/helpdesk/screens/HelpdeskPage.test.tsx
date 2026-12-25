// @vitest-environment jsdom
// Gating tests for the Help Desk page: no-permission gate, disabled-catalog state with
// records-preserved copy, and work-completion feature gating on the unified work list.
// Backend and hosted acceptance: docs/helpdesk-current-status.md.
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';

const state = vi.hoisted(() => ({
  perms: new Set<string>(),
  get: vi.fn(),
  patch: vi.fn(),
  post: vi.fn(),
}));

vi.mock('@/lib/api', () => ({api: {get: state.get, post: state.post, patch: state.patch}}));
vi.mock('@/stores/auth', () => ({
  useAuth: (sel: any) => sel({
    can: (p: string) => state.perms.has(p),
    user: {id: 'u1', acting_role: {id: 'r1'}},
  }),
}));
vi.mock('./ExecutionWorksheet', () => ({default: () => null}));

import HelpdeskPage, {enquiryServiceLabel} from './HelpdeskPage';
import {useI18nStore} from '@/i18n';

const workRow = {source_module: 'field_service', source_id: 'w1', reference: 'WO-1', description: 'تسريب', source_status: 'dispatched'};
function workPayload(overrides: Record<string, unknown> = {}) {
  return {
    items: [workRow],
    read_only: true,
    source_modules: ['field_service'],
    truncated_sources: [],
    invalid_source_rows: {},
    work_completion_enabled: false,
    work_intake_enabled: false,
    work_actuals_enabled: false,
    ...overrides,
  };
}

function mount() {
  const qc = new QueryClient({defaultOptions: {queries: {retry: false}}});
  return render(
    <QueryClientProvider client={qc}>
      <HelpdeskPage />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  state.get.mockReset();
  state.perms = new Set();
});

describe('HelpdeskPage gating', () => {
  it('shows the no-permission alert and calls no endpoint without view/work grants', () => {
    mount();
    expect(screen.getByRole('alert').textContent).toContain('ليست لديك صلاحية عرض خدمات مكتب الدعم');
    expect(state.get).not.toHaveBeenCalled();
  });

  it('shows the disabled-catalog state with records-preserved copy when offerings fail (409)', async () => {
    state.perms = new Set(['helpdesk:view']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/offerings' ? Promise.reject(new Error('409 disabled')) : Promise.reject(new Error('unexpected ' + url)),
    );
    mount();
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('كتالوج الخدمات غير متاح');
    expect(alert.textContent).toContain('لم تُحذف أي بيانات');
    expect(alert.textContent).toContain('راجع إعدادات الموديول');
  });

  it('keeps the work list read-only and hides completion when work_completion is off', async () => {
    state.perms = new Set(['helpdesk:work:view', 'operations', 'helpdesk:work:complete']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/work' ? Promise.resolve(workPayload()) : Promise.reject(new Error('unexpected ' + url)),
    );
    mount();
    expect(await screen.findByText(/عرض موحّد للقراءة فقط/)).toBeTruthy();
    expect(await screen.findByText('WO-1')).toBeTruthy();
    expect(screen.queryByRole('button', {name: 'مراجعة إنهاء أمر الصيانة'})).toBeNull();
  });

  it('offers completion for a completable field-service row only when the feature is on', async () => {
    state.perms = new Set(['helpdesk:work:view', 'operations', 'helpdesk:work:complete']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/work'
        ? Promise.resolve(workPayload({work_completion_enabled: true}))
        : Promise.reject(new Error('unexpected ' + url)),
    );
    mount();
    expect(await screen.findByRole('button', {name: 'مراجعة إنهاء أمر الصيانة'})).toBeTruthy();
  });

  it('hides completion without the completion grant even when the feature is on', async () => {
    state.perms = new Set(['helpdesk:work:view', 'operations']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/work'
        ? Promise.resolve(workPayload({work_completion_enabled: true}))
        : Promise.reject(new Error('unexpected ' + url)),
    );
    mount();
    await screen.findByText('WO-1');
    expect(screen.queryByRole('button', {name: 'مراجعة إنهاء أمر الصيانة'})).toBeNull();
  });
});

describe('HelpdeskPage website enquiries', () => {
  const enquiry = {id: 'e1', reference: 'ENQ-ABC123', name: 'منى', phone: '01012345678',
    service_id: 's1', service_name: 'تنظيف', note: 'عايزة تنظيف يوم الجمعة', status: 'new',
    source: 'website', created_at: '2026-12-05T16:30:00+00:00'};

  function withEnquiries(payload: unknown) {
    state.perms = new Set(['helpdesk:work:view', 'operations']);
    state.get.mockImplementation((url: string) => {
      if (url === '/helpdesk/work') return Promise.resolve(workPayload());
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
    expect(screen.getByText(/لا يوجد سعر ولا فاتورة ولا حجز/)).toBeTruthy();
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
    expect(await screen.findByText('لا توجد طلبات خدمة من الموقع بعد.')).toBeTruthy();
  });

  it('reports a failed read without claiming anything changed', async () => {
    state.perms = new Set(['helpdesk:work:view', 'operations']);
    state.get.mockImplementation((url: string) => {
      if (url === '/helpdesk/work') return Promise.resolve(workPayload());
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
      if (url === '/helpdesk/work') return Promise.resolve(workPayload());
      if (url === '/helpdesk/enquiries') {
        return Promise.resolve({items: [{...enquiry, status}], limit: 200, truncated: false, read_only: true});
      }
      if (url === '/helpdesk/offerings') return Promise.resolve({items: [], limit: 200});
      return Promise.reject(new Error('unexpected ' + url));
    });
  }

  it('marks an enquiry contacted and says no booking or invoice was made', async () => {
    setup(['helpdesk:work:view', 'operations', 'helpdesk:view', 'helpdesk:manage']);
    state.patch.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'تم التواصل'}));
    await waitFor(() => expect(state.patch).toHaveBeenCalledWith('/helpdesk/enquiries/e1/status', {status: 'contacted'}));
    expect(await screen.findByText(/لم يُنشأ حجز أو فاتورة/)).toBeTruthy();
  });

  it('closes an enquiry that was already contacted and offers no contacted button', async () => {
    setup(['helpdesk:work:view', 'operations', 'helpdesk:view', 'helpdesk:manage'], 'contacted');
    state.patch.mockResolvedValue({});
    mount();
    const close = await screen.findByRole('button', {name: 'إغلاق الطلب'});
    expect(screen.queryByRole('button', {name: 'تم التواصل'})).toBeNull();
    fireEvent.click(close);
    await waitFor(() => expect(state.patch).toHaveBeenCalledWith('/helpdesk/enquiries/e1/status', {status: 'closed'}));
  });

  it('shows no action buttons without the manage permission or once closed', async () => {
    setup(['helpdesk:work:view', 'operations', 'helpdesk:view']);
    mount();
    await screen.findByText('ENQ-ABC123');
    expect(screen.queryByRole('button', {name: 'إغلاق الطلب'})).toBeNull();
  });

  it('reports a refused change without claiming success', async () => {
    setup(['helpdesk:work:view', 'operations', 'helpdesk:view', 'helpdesk:manage']);
    state.patch.mockRejectedValue(new Error('409'));
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'إغلاق الطلب'}));
    const alerts = await screen.findAllByRole('alert');
    expect(alerts.some((a) => a.textContent?.includes('تعذر تغيير حالة الطلب'))).toBe(true);
  });
});

describe('HelpdeskPage enquiry to work request', () => {
  const enquiry = {id: 'e1', reference: 'ENQ-ABC123', name: 'منى', phone: '01012345678',
    service_id: 's1', service_name: 'تنظيف', note: '', status: 'new', source: 'website',
    created_at: '2026-12-05T16:30:00+00:00', work_source: null, work_reference: null};
  const full = ['helpdesk:work:view', 'operations', 'helpdesk:work:create', 'helpdesk:manage'];

  function setup(item: Record<string, unknown>, intake = true) {
    state.perms = new Set(full);
    state.get.mockImplementation((url: string) => {
      if (url === '/helpdesk/work') return Promise.resolve(workPayload({work_intake_enabled: intake, source_modules: ['real_estate']}));
      if (url === '/helpdesk/enquiries') return Promise.resolve({items: [item], limit: 200, truncated: false, read_only: true});
      if (url === '/helpdesk/work/real_estate/units') {
        return Promise.resolve({items: [{id: 'u1', unit_number: '12', property_name: 'برج النيل'}], truncated: false});
      }
      return Promise.reject(new Error('unexpected ' + url));
    });
  }

  it('creates the request on a chosen unit with a stable operation id and no price words', async () => {
    setup(enquiry);
    state.post.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'إنشاء طلب عمل'}));
    fireEvent.change(await screen.findByLabelText('وحدة طلب العمل'), {target: {value: 'u1'}});
    fireEvent.click(screen.getByRole('button', {name: 'تأكيد إنشاء الطلب'}));
    await waitFor(() => expect(state.post).toHaveBeenCalledTimes(1));
    const [url, body] = state.post.mock.calls[0];
    expect(url).toBe('/helpdesk/enquiries/e1/work-request');
    expect(body.unit_id).toBe('u1');
    expect(body.category).toBe('تنظيف');
    expect(Object.keys(body).sort()).toEqual(['category', 'operation_id', 'unit_id']);
    expect(await screen.findByText(/لم يُرسل فني ولم يُنشأ سعر أو فاتورة أو حجز/)).toBeTruthy();
  });

  it('shows the linked reference and no create button once work exists', async () => {
    setup({...enquiry, work_source: 'real_estate', work_reference: 'HD-ABC123'});
    mount();
    expect(await screen.findByText('HD-ABC123')).toBeTruthy();
    expect(screen.queryByRole('button', {name: 'إنشاء طلب عمل'})).toBeNull();
  });

  it('offers nothing when work intake is off', async () => {
    setup(enquiry, false);
    mount();
    await screen.findByText('ENQ-ABC123');
    expect(screen.queryByRole('button', {name: 'إنشاء طلب عمل'})).toBeNull();
  });

  it('keeps the same operation id when a failed attempt is retried', async () => {
    setup(enquiry);
    state.post.mockRejectedValueOnce(new Error('500')).mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'إنشاء طلب عمل'}));
    fireEvent.change(await screen.findByLabelText('وحدة طلب العمل'), {target: {value: 'u1'}});
    fireEvent.click(screen.getByRole('button', {name: 'تأكيد إنشاء الطلب'}));
    fireEvent.click(await screen.findByRole('button', {name: 'إعادة المحاولة'}));
    await waitFor(() => expect(state.post).toHaveBeenCalledTimes(2));
    expect(state.post.mock.calls[1][1].operation_id).toBe(state.post.mock.calls[0][1].operation_id);
  });
});

describe('services in two languages (E1-06)', () => {
  const service = {id: 's1', name: 'صيانة تكييف', name_en: 'AC repair', description: 'كشف وتنظيف', description_en: '',
    starting_amount: '150.00', currency: 'EGP', price_kind: 'starting_at', is_active: true};

  function serve() {
    state.perms = new Set(['helpdesk:view', 'helpdesk:manage']);
    state.get.mockImplementation((url: string) =>
      url === '/helpdesk/offerings' ? Promise.resolve({items: [service], limit: 50}) : Promise.reject(new Error('unexpected ' + url)));
  }

  it('adds a service with its name and description in Arabic and English side by side', async () => {
    serve();
    state.post.mockResolvedValue({});
    mount();
    await screen.findByText('صيانة تكييف');
    fireEvent.change(screen.getByLabelText('اسم الخدمة'), {target: {value: 'سباكة'}});
    fireEvent.change(screen.getByLabelText('اسم الخدمة بالإنجليزية'), {target: {value: 'Plumbing'}});
    const en = screen.getByLabelText('وصف الخدمة بالإنجليزية') as HTMLTextAreaElement;
    expect([en.tagName, en.dir, en.lang]).toEqual(['TEXTAREA', 'ltr', 'en']);
    fireEvent.change(screen.getByLabelText('وصف الخدمة'), {target: {value: 'كشف تسريب'}});
    fireEvent.change(en, {target: {value: 'Leak check'}});
    fireEvent.change(screen.getByLabelText('السعر يبدأ من'), {target: {value: '200'}});
    fireEvent.change(screen.getByLabelText('العملة'), {target: {value: 'EGP'}});
    fireEvent.click(screen.getByRole('button', {name: 'إضافة الخدمة'}));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith('/helpdesk/offerings', expect.objectContaining({
      name: 'سباكة', name_en: 'Plumbing', description: 'كشف تسريب', description_en: 'Leak check', starting_amount: '200', currency: 'EGP'})));
  });

  it('edits the English description, guarding against what the form opened with', async () => {
    serve();
    state.patch.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole('button', {name: 'تعديل الخدمة'}));
    const en = screen.getByLabelText('وصف الخدمة المعدّل بالإنجليزية') as HTMLTextAreaElement;
    expect(en.value).toBe('');
    fireEvent.change(en, {target: {value: 'Check-up and cleaning'}});
    fireEvent.click(screen.getByRole('button', {name: 'حفظ تعديل الخدمة'}));
    await waitFor(() => expect(state.patch).toHaveBeenCalledWith('/helpdesk/offerings/s1', {
      expected: {name: 'صيانة تكييف', name_en: 'AC repair', description: 'كشف وتنظيف', description_en: '', starting_amount: '150.00', currency: 'EGP'},
      values: {name: 'صيانة تكييف', name_en: 'AC repair', description: 'كشف وتنظيف', description_en: 'Check-up and cleaning', starting_amount: '150.00', currency: 'EGP'}}));
  });
});
