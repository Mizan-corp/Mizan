// @vitest-environment jsdom
// Settings › Extra fields (ERP-GAPS G4): the records and their fields, adding a field (a private one is
// never on the site), and a masked private value in a form keeps the stored one until typed over.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: state.get, post: state.post, put: state.put, del: state.del } }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import FieldsSettings from "./FieldsSettings";
import { CustomFieldInput } from "@app/framework/forms";

const CONDITION = { key: "condition", label: "الحالة", label_en: "Condition", type: "choice", options: ["جديد", "مستعمل"], own: false, changed: false, hidden: false };
const SHELF = { key: "shelf", label: "الرف", type: "text", required: true, public: true, own: true, changed: true, hidden: false };
const RECORDS = [
  { record: "product", label: "الأصناف", label_en: "Products", fields: [CONDITION, SHELF] },
  { record: "customer", label: "العملاء", label_en: "Customers", fields: [] },
];

function show(path = "", records: object[] = RECORDS) {
  state.get.mockResolvedValue({ types: ["text", "long_text", "number", "money", "date", "bool", "choice", "multi_choice"], records });
  for (const write of [state.post, state.put, state.del]) write.mockResolvedValue({});
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ToastProvider><FieldsSettings path={path} /></ToastProvider></MemoryRouter>
    </QueryClientProvider>,
  );
}
const open = async (name: RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); return within(await screen.findByRole("dialog")); };

afterEach(() => { cleanup(); vi.resetAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("FieldsSettings", () => {
  it("lists each record's fields in plain words, and says what an empty one is for", async () => {
    show();
    expect((await screen.findByRole("button", { name: /الحالة/ })).textContent).toBe("الحالةاختيار من قايمة");
    expect(screen.getByRole("button", { name: /الرف/ }).textContent).toBe("الرفكلام قصير · لازم تتكتب · بتظهر في الموقع");
    expect(screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["الأصناف2", "/settings/fields/product"], ["العملاء", "/settings/fields/customer"]]);
    cleanup();
    show("customer");
    expect(await screen.findByText("مفيش خانات زيادة هنا")).toBeTruthy();
    expect(screen.getByText("زي عيد ميلاد العميل أو اسم اللي رشّحه لك.")).toBeTruthy();
  });

  it("adds one: private is never on the site", async () => {
    show("customer");
    const form = await open(/ضيف خانة على العملاء/);
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect(form.getByRole("alert").textContent).toBe("اكتب اسم الخانة.");
    fireEvent.change(form.getByLabelText("اسم الخانة"), { target: { value: "الرقم القومي" } });
    fireEvent.change(form.getByLabelText("الاسم بالإنجليزي (اختياري)"), { target: { value: "National ID" } });
    const onSite = form.getByRole("checkbox", { name: /تظهر للعميل في الموقع/ }) as HTMLInputElement;
    fireEvent.click(onSite);
    fireEvent.click(form.getByRole("checkbox", { name: /سرّية/ }));
    expect([onSite.disabled, onSite.checked]).toEqual([true, false]);
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/settings/fields/customer",
      expect.objectContaining({ label: "الرقم القومي", label_en: "National ID", type: "text", sensitive: true, public: false })));
  });

  it("asks for the choices of a list", async () => {
    show("customer");
    const form = await open(/ضيف خانة على العملاء/);
    fireEvent.change(form.getByLabelText("اسم الخانة"), { target: { value: "جه منين" } });
    fireEvent.change(form.getByLabelText("بيتكتب فيها إيه"), { target: { value: "choice" } });
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect(form.getByRole("alert").textContent).toBe("اكتب اختيار واحد على الأقل.");
    fireEvent.change(form.getByLabelText("الاختيارات، كل واحد في سطر"), { target: { value: "فيسبوك\n\n صاحبه " } });
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/settings/fields/customer", expect.objectContaining({ type: "choice", options: ["فيسبوك", "صاحبه"] })));
  });

  it("hides the activity's, whose untouched choices aren't sent, and never deletes it", async () => {
    show();
    const form = await open(/الحالة/);
    expect(form.getByText(/جاية مع نشاطك/)).toBeTruthy();
    expect(form.queryByRole("button", { name: "امسحها" })).toBeNull();
    expect(form.getByLabelText("بيتكتب فيها إيه")).toHaveProperty("disabled", true);
    fireEvent.click(form.getByRole("button", { name: "اخفيها" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/fields/product/condition", expect.objectContaining({ hidden: true, options: undefined })));
  });

  it("deletes the shop's own at the second press, after saying what stays", async () => {
    show();
    const form = await open(/الرف/);
    fireEvent.click(form.getByRole("button", { name: "امسحها" }));
    expect(form.getByRole("status").textContent).toBe("هتختفي من كل الشاشات. اللي اتكتب فيها قبل كده بيفضل محفوظ.");
    expect(state.del).not.toHaveBeenCalled();
    fireEvent.click(form.getByRole("button", { name: "أيوه، امسحها" }));
    await waitFor(() => expect(state.del).toHaveBeenCalledWith("/settings/fields/product/shelf"));
  });

  it("is in English", async () => {
    useI18nStore.setState({ locale: "en" });
    show();
    expect((await screen.findByRole("button", { name: /Condition/ })).textContent).toBe("ConditionChoice from a list");
    expect(screen.getByRole("button", { name: "Add a field to Products" })).toBeTruthy();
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
