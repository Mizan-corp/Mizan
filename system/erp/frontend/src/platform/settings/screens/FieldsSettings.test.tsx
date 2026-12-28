// @vitest-environment jsdom
// Settings › Fields (ERP-GAPS G4): the records and their fields, adding a field (a sensitive one is
// never on the site), and a masked sensitive value in a form keeps the stored one until typed over.
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';

const state = vi.hoisted(() => ({get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn()}));
vi.mock('@/lib/api', () => ({api: {get: state.get, post: state.post, put: state.put, del: state.del}, ApiError: class extends Error {}}));

import FieldsSettings from './FieldsSettings';
import {CustomFieldInput} from '@app/framework/forms';

const listing = {
  types: ['text', 'long_text', 'number', 'money', 'date', 'bool', 'choice', 'multi_choice'],
  records: [
    {record: 'product', label: 'المنتجات', label_en: 'Products', builtin: [{key: 'name', label: 'الاسم'}],
     fields: [{key: 'condition', label: 'الحالة', type: 'choice', options: ['جديد', 'مستعمل'], source: 'inventory.electronics_repair',
               own: false, changed: false, hidden: false}]},
    {record: 'customer', label: 'العملاء', label_en: 'Customers', builtin: [{key: 'name', label: 'الاسم'}], fields: []},
  ],
};

function mount(node: React.ReactNode) {
  const qc = new QueryClient({defaultOptions: {queries: {retry: false}}});
  return render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>);
}

afterEach(() => { cleanup(); for (const f of Object.values(state)) f.mockReset(); });

describe('FieldsSettings', () => {
  it('lists each record with its fields and adds one', async () => {
    state.get.mockResolvedValue(listing);
    state.post.mockResolvedValue({});
    mount(<FieldsSettings />);
    expect(await screen.findByText('الحالة')).toBeTruthy();
    expect(screen.getByText('من نشاطك')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', {name: /العملاء/}));
    expect(screen.getByText('لا توجد حقول إضافية بعد')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', {name: 'أضف حقلًا'}));
    fireEvent.change(screen.getByLabelText('اسم الحقل'), {target: {value: 'الرقم القومي'}});
    fireEvent.change(screen.getByLabelText('الاسم بالإنجليزي'), {target: {value: 'National ID'}});
    const onSite = screen.getByRole('checkbox', {name: /يظهر في الموقع/});
    fireEvent.click(onSite);
    fireEvent.click(screen.getByRole('checkbox', {name: /حساس/}));
    expect((onSite as HTMLInputElement).disabled).toBe(true);
    expect((onSite as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByRole('button', {name: 'حفظ'}));
    await waitFor(() => expect(state.post).toHaveBeenCalled());
    expect(state.post.mock.calls[0][0]).toBe('/settings/fields/customer');
    expect(state.post.mock.calls[0][1]).toMatchObject({label: 'الرقم القومي', label_en: 'National ID', type: 'text', sensitive: true, public: false});
  });
});

describe('CustomFieldInput', () => {
  it('shows a masked sensitive value empty and sends a new one only when typed', () => {
    const onChange = vi.fn();
    render(<CustomFieldInput id="x" field={{key: 'pw', label: 'كلمة سر الجهاز', builtin: false, locked: false, type: 'text', sensitive: true}}
                             value="••••" onChange={onChange} />);
    const input = screen.getByRole('textbox') as HTMLInputElement;
    expect(input.value).toBe('');
    expect(input.placeholder).toContain('••••');
    fireEvent.change(input, {target: {value: '1234'}});
    expect(onChange).toHaveBeenCalledWith('1234');
  });

  it('toggles several choices', () => {
    const onChange = vi.fn();
    render(<CustomFieldInput id="y" field={{key: 'acc', label: 'ملحقات', builtin: false, locked: false, type: 'multi_choice',
                                            options: [{value: 'charger', label: 'شاحن'}, 'bag']}} value={['bag']} onChange={onChange} />);
    fireEvent.click(screen.getByRole('checkbox', {name: 'شاحن'}));
    expect(onChange).toHaveBeenCalledWith(['bag', 'charger']);
  });
});
