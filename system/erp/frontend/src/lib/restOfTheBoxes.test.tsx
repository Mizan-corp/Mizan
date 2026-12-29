// @vitest-environment jsdom
// The boxes #743 left: a branch transfer of "1,5" answered «[DecimalError] Invalid argument», and a role's maximum discount or
// a medicine's price typed with a comma was refused by the server.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(async () => ({})), put: vi.fn(async () => ({})) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api }));

import { SettingsTab } from "@activities/general/modules/hr/components/SettingsTab";
import { LabelsDialog } from "@activities/general/modules/inventory/components/LabelsDialog";
import { amountProblem } from "@app/lib/amount";
import OperationsPage from "@activities/general/modules/operations/screens/OperationsPage";
import { StockRequests } from "@activities/general/modules/operations/screens/StockRequests";
import AdjustmentsPage from "@activities/general/modules/inventory/screens/AdjustmentsPage";
import { useAuth } from "@/stores/auth";
import { settingsPayload } from "@activities/general/modules/hr/lib";
import { DiscountLimitsDialog } from "@app/platform/core/screens/DiscountLimitsDialog";

const draw = (page: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><ToastProvider>{page}</ToastProvider></MemoryRouter></QueryClientProvider>);
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "a", name: "المعادي" }, { id: "b", name: "الدقي" }],
  "/products": { items: [{ id: "p1", name: "جبنة", code: null }] },
  "/sales/discount-limits": [{ code: "cashier", name: "كاشير", name_en: "Cashier", standard: true, allowed: true, percent: "5" }],
};
beforeEach(() => { api.get.mockImplementation(async (path: string) => ANSWERS[path] ?? { items: [], total: 0, page: 1, pages: 1 }); });
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("sends a transfer of 1,5 as one and a half, and waits for one it can't read", async () => {
  draw(<OperationsPage />);
  fireEvent.change(screen.getByPlaceholderText("ابحث عن منتج…"), { target: { value: "جبنة" } });
  fireEvent.click(await screen.findByText("جبنة", undefined, { timeout: 20_000 }));
  const box = screen.getByLabelText("كمية جبنة");
  const send = screen.getByRole<HTMLButtonElement>("button", { name: "إنشاء إذن الصرف" });
  fireEvent.change(box, { target: { value: "نص" } });
  expect(screen.getByText("اكتبه بالأرقام، 33.50 مثلًا.")).toBeTruthy();
  expect(send.disabled).toBe(true);
  fireEvent.change(box, { target: { value: "1,5" } });
  fireEvent.click(send);
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/operations/dispatch",
    expect.objectContaining({ items: [{ product_id: "p1", qty: 1.5, note: null }] })));
});

it("sends a role's maximum discount of 7,5 as 7.5", async () => {
  draw(<DiscountLimitsDialog onClose={() => {}} />);
  fireEvent.change(await screen.findByLabelText(/أقصى خصم لـ كاشير/), { target: { value: "7,5" } });
  fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(api.put).toHaveBeenCalledWith("/sales/discount-limits", { limits: { cashier: "7.5" } }));
});

it("reads the payroll's rules as they were typed", () => {
  const form = { days_in_month: "٢٦", paid_leave_days: "2", grace_period_minutes: "", late_penalty_multiplier: "1,5",
                 missing_checkout_penalty_hours: "", day_start_hour: "0", default_shift_start_hour: "", default_shift_end_hour: "", weekend_day: "5", overtime_enabled: false, weekend_paid: false } as never;
  expect(settingsPayload(form)).toMatchObject({ days_in_month: 26, late_penalty_multiplier: "1.5" });
  expect(settingsPayload({ ...(form as object), days_in_month: "26,5" } as never)).toBeNull();
});

it("a whole number refuses 1,5 in words, and never makes 15 of it", () => {
  for (const typed of ["1,5", "1.5", "٣٣٫٥", "1,2,3"]) expect(amountProblem(typed, { places: 0 }), typed).toBe("اكتب رقم صحيح من غير كسور، 5 مثلًا.");
  for (const typed of ["15", "٣٣", " 7 "]) expect(amountProblem(typed, { places: 0 }), typed).toBeNull();
  expect(amountProblem("0", { places: 0, min: 1, max: 31 })).toBe("اكتب رقم من {min} لـ {max}.");
});

it("says under each payroll rule what is wrong with it, and names it by the button", async () => {
  api.get.mockImplementation(async () => ({ records_attendance: true, days_in_month: 26, grace_period_minutes: 10, late_penalty_multiplier: "1", missing_checkout_penalty_hours: null,
    apply_missing_checkout_penalty: false, overtime_enabled: true, weekend_paid: false, weekend_day: 4, day_start_hour: 0, paid_leave_days: 2, default_shift_start_hour: "09:30", default_shift_end_hour: "17:00" }));
  draw(<SettingsTab />);
  const box = await screen.findByLabelText<HTMLInputElement>("سماح التأخير (دقائق)");
  fireEvent.change(box, { target: { value: "1,5" } });
  expect(box.value).toBe("1,5");
  expect(box.parentElement!.textContent).toBe("اكتب رقم صحيح من غير كسور، 5 مثلًا.");
  expect(screen.getByText("راجع: سماح التأخير (دقائق)")).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: /حفظ الإعدادات/ }).disabled).toBe(true);
  fireEvent.change(box, { target: { value: "١٥" } });
  fireEvent.change(screen.getByLabelText("مضاعف خصم التأخير"), { target: { value: "1,5" } });
  fireEvent.click(screen.getByRole("button", { name: /حفظ الإعدادات/ }));
  await waitFor(() => expect(api.put).toHaveBeenCalledWith("/hr/settings", { settings: expect.objectContaining({ grace_period_minutes: 15, late_penalty_multiplier: "1.5", default_shift_start_hour: "09:30" }) }));
});

it("says which role's discount it can't read, under it", async () => {
  draw(<DiscountLimitsDialog onClose={() => {}} />);
  const box = await screen.findByLabelText(/أقصى خصم لـ كاشير/);
  fireEvent.change(box, { target: { value: "120" } });
  expect(box.closest("li")!.textContent).toContain("اكتب رقم من 0 لـ 100.");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "حفظ" }).disabled).toBe(true);
});

it("prints no labels while a count can't be read", async () => {
  api.post.mockImplementation(async () => ({ items: [{ id: "p1", name: "جبنة", name_en: null, barcode: "622", sizes: ["38x25"] }] }) as never);
  draw(<LabelsDialog items={[{ id: "p1", copies: 1 }]} onClose={() => {}} />);
  const box = await screen.findByLabelText("عدد ملصقات جبنة");
  fireEvent.change(box, { target: { value: "1,2" } });
  expect(box.closest("li")!.textContent).toContain("اكتب رقم صحيح من غير كسور، 5 مثلًا.");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: /اطبع الملصقات/ }).disabled).toBe(true);
  fireEvent.change(box, { target: { value: "١٢" } });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "اطبع الملصقات (12)" }).disabled).toBe(false);
});

it("giving out a stock request says which product's quantity is wrong", async () => {
  useAuth.setState({ user: { id: "u", permissions: ["operations", "inventory"] } as never });
  api.get.mockImplementation(async () => ({ total: 1, page: 1, pages: 1, items: [{ id: "r", doc_number: "REQ-1", status: "approved", created_by: null, created_at: "2026-12-29T10:00:00Z",
    metadata: { from: "المعادي", to: "الدقي", employee: "سارة", items: [{ product_id: "p1", name: "جبنة", qty: 5 }, { product_id: "p2", name: "لبن", qty: 3 }] } }] }));
  draw(<StockRequests />);
  fireEvent.click(await screen.findByRole("button", { name: "صرف" }));
  const box = screen.getByLabelText("الكمية المصروفة من لبن");
  fireEvent.change(box, { target: { value: "4" } });
  expect(box.closest("li")!.textContent).toContain("اكتب رقم من 0 لـ 3.");
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  fireEvent.change(box, { target: { value: "١,٥" } });
  fireEvent.click(screen.getByRole("button", { name: "إنشاء إذن الصرف" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/operations/stock-requests/r/fulfil", expect.objectContaining({ items: [{ product_id: "p1", qty: "5" }, { product_id: "p2", qty: "1.5" }] })));
});

it("a stock adjustment says under the quantity that it can't be read", async () => {
  useAuth.setState({ user: { id: "u", permissions: ["operations", "inventory"] } as never });
  draw(<AdjustmentsPage />);
  const box = (await screen.findAllByLabelText(/^(الكمية|الموجود) \*$/))[0]!;
  fireEvent.change(box, { target: { value: "نص" } });
  expect(box.parentElement!.textContent).toContain("اكتبه بالأرقام، 33.50 مثلًا.");
});

it("asks which «1,500» a count of what is weighed means, in the box that also says what it can't read", async () => {
  api.get.mockImplementation(async (path: string) => path === "/products" ? { items: [{ id: "p1", name: "جبنة", unit: "كجم", code: null }] } : ANSWERS[path] ?? { items: [], total: 0, page: 1, pages: 1 });
  draw(<AdjustmentsPage />);
  fireEvent.change(screen.getAllByLabelText("بحث عن صنف")[0], { target: { value: "جبنة" } });
  fireEvent.click(await screen.findByText("جبنة", undefined, { timeout: 20_000 }));
  const box = screen.getByLabelText<HTMLInputElement>("الموجود *");
  const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "احفظ الجرد" });
  fireEvent.change(box, { target: { value: "نص" } });
  expect(screen.getByText("اكتبه بالأرقام، 33.50 مثلًا.")).toBeTruthy();
  fireEvent.change(box, { target: { value: "1,500" } });
  expect(screen.getByText("تقصد كام؟")).toBeTruthy();
  expect([box.getAttribute("aria-invalid"), save().disabled]).toEqual(["true", true]);
  fireEvent.click(screen.getByRole("button", { name: /1\.5/ }));
  expect([box.value, screen.queryByText("تقصد كام؟"), save().disabled]).toEqual(["1.5", null, false]);
  fireEvent.click(save());
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/inventory/stock/counts", expect.objectContaining({ items: [{ product_id: "p1", qty: "1.5" }] })));
});
