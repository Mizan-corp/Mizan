// @vitest-environment jsdom
// The people pages in English: nothing Mizan wrote is left in Arabic, and what the shop typed stays as it typed it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import HrPage from "../HrPage";
import { describe as inWords, reasonOf } from "../log";

configure({ asyncUtilTimeout: 10_000 });
const { send } = vi.hoisted(() => ({ send: vi.fn(async (..._sent: unknown[]) => ({})) }));
const entry = (id: string, more: object) => ({ id, action_type: "update", entity_type: "employee", entity_id: null, reason: "", details: null, created_at: "2026-11-30T10:00:00+00:00",
  performed_by_name: "Ahmed", employee_name: "Mona", ...more });
const advance = (id: string, more: object) => ({ id, employee_id: "e1", emp_name: "Mona", amount: "150.00", date: "2026-11-10", note: null, record_type: "خصم", status: "active",
  carried_from_period_id: null, shift_id: null, collected_month: null, settled_reason: null, cancel_reason: null, ...more });
const of = { shift_id: "s1", due_month: "2026-11", shift_on: "2026-11-21", shift_at: "16:00", shift_branch: "Maadi" };
const PAGES: Record<string, unknown> = {
  "/hr/employees/accounts": { items: [], counts_from: "2026-11-01" },
  "/hr/shifts": [{ id: "s1", name: "Morning", start_time: "09:00", end_time: "17:00", description: "", is_active: true, employees: 2 },
    { id: "s2", name: "Night", start_time: "22:00", end_time: "06:00", description: "", is_active: false, employees: 0 }],
  "/hr/advances": { items: [advance("a1", {}), advance("a2", { ...of, note: "عجز وردية السبت 21 نوفمبر، 4:00 م، Maadi" }),
    advance("a3", { ...of, shift_at: null, shift_branch: null, note: "راجع من عجز وردية السبت 21 نوفمبر", record_type: "مكافأة", status: "cancelled", cancel_reason: "اتفتح شهر الخصم تاني" }),
    advance("a4", { record_type: "سلفة", carried_from_period_id: "p1", note: "سلفة مرحّلة من رواتب شهر 2026-10 (لم يغطها صافي الراتب)", status: "cancelled", cancel_reason: "إعادة فتح رواتب شهر 2026-10" }),
    advance("a5", { ...of, record_type: "مكافأة" }), advance("a6", { ...of, record_type: "مكافأة", collected_month: "2026-11" })], total: 6 },
  "/hr/audit-log": { total: 3, items: [
    entry("l1", { reason: "تعديل الراتب", details: { monthly_salary: { from: "2600", to: "3000" }, is_active: { from: true, to: false } } }),
    entry("l2", { action_type: "submit", entity_type: "payroll_period", reason: "إرسال الرواتب للمراجعة", details: { month: "2026-11", from: "draft", to: "review", total: "30816.67" } }),
    entry("l3", { action_type: "create", entity_type: "advance", reason: "", details: { type: "سلفة", amount: "500.00", date: "2026-11-10" } })] },
};
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: {
  get: async (path: string) => PAGES[Object.keys(PAGES).find((x) => path.startsWith(x)) ?? ""] ?? [], post: (p: string, b: unknown) => send(p, b), put: (p: string, b: unknown) => send(p, b) } }));

const show = (tab: string) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["role-screens", "none"], { features: { "hr.attendance": true, "hr.advances": true } });
  return render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={[`/hr?tab=${tab}`]}><HrPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
};
const plain = (el: Element) => el.textContent!.replace(/[\u2066-\u2069]/g, "");
const ARABIC = /[\u0600-\u06FF]/;
const unread = () => [...document.querySelectorAll("*")].flatMap((el) => [...[...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent!), el.getAttribute("aria-label"), el.getAttribute("placeholder"), el.getAttribute("title")])
  .filter((x): x is string => !!x && ARABIC.test(x));

beforeEach(() => { useAuth.setState({ can: () => true }); useI18nStore.setState({ locale: "en" }); document.documentElement.lang = "en"; });
afterEach(() => { cleanup(); vi.clearAllMocks(); document.documentElement.lang = ""; });

it.each([["shifts", "Morning"], ["advances", "Mona"], ["audit", "Mona"]])("%s", async (tab, seen) => {
  show(tab);
  await screen.findAllByText(new RegExp(seen));
  expect(unread()).toEqual([]);
});

it("a shift's shortage says which shift, and where it is decided", async () => {
  show("advances");
  const [, , due, back, , waits, went] = (await screen.findAllByRole("row")).map(plain);
  expect(due).toContain("Shortage, shift of Sat 21 Nov, 4:00 PM, MaadiDecided on the payroll page");
  expect(back).toContain("Given back: shortage, shift of Sat 21 Nov · The month it was deducted in was opened againCancelled");
  expect([waits, went].map((x) => x!.split("Maadi")[1])).toEqual(["Goes back with November's salary", "Went back with November's salary"]);
});

it("a shift is added, stopped and brought back in English", async () => {
  show("shifts");
  expect((await screen.findAllByRole("row")).map(plain)).toEqual(["ShiftFromToHoursEmployeesStatusActions", "Morning09:0017:0082In use", "Night22:0006:0080Stopped"]);
  fireEvent.click(screen.getByRole("button", { name: "Shift" }));
  const form = within(await screen.findByRole("dialog"));
  fireEvent.change(form.getByLabelText("Name *"), { target: { value: "Evening" } });
  expect(unread()).toEqual([]);
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/shifts", { name: "Evening", start_time: "09:00", end_time: "17:00", description: "" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete Morning" }));
  await screen.findByRole("button", { name: "Delete or stop" });
  expect(unread()).toEqual([]);
});

it("on a phone the shifts and the log are lists, whole in their rows", async () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
  show("shifts");
  const shifts = await screen.findByRole("list", { name: "Shifts" });
  expect(plain(within(shifts).getAllByRole("listitem")[1]!)).toBe("Night22:00 – 06:00Stopped · 8 hours · 0 employees");
  expect(within(shifts).getByRole("button", { name: "Bring back Night" })).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
  cleanup();
  show("audit");
  const log = await screen.findByRole("list", { name: "Audit log" });
  expect(plain(within(log).getAllByRole("listitem")[0]!)).toContain("ChangedEmployeeMonaSalary changed — Salary: 2,600.00 EGP → 3,000.00 EGP · Active: yes → no");
  expect(unread()).toEqual([]);
  width.mockRestore();
});

it("the log says each change in words, in both languages", async () => {
  show("audit");
  const rows = (await screen.findAllByRole("row")).slice(1).map(plain);
  expect(rows[0]).toContain("Changed EmployeeMonaSalary changed — Salary: 2,600.00 EGP → 3,000.00 EGP · Active: yes → noAhmed");
  expect(rows[1]).toContain("Sent for review Payroll monthMonaSalaries sent for review — Month: 2026-11 · From: Draft · To: In review · Total: 30,816.67 EGPAhmed");
  expect(rows[2]).toContain("Added Advance / deduction / bonusMonaKind: Advance · Amount: 500.00 EGP · Day: 10 Nov 2026Ahmed");
  document.documentElement.lang = "ar";
  const ar = (arabic: string) => arabic;
  expect(inWords({ monthly_salary: { from: "2600", to: "3000" }, shift_id: { from: "x", to: "y" }, id: "x", is_active: true }, ar, "ج.م")).toBe("الراتب: 2,600.00 ج.م ← 3,000.00 ج.م · الوردية اتغيّرت · نشط: أيوه");
  // a new employee's shift didn't change, and what was left empty isn't said
  expect(inWords({ name: "منى", emp_code: null, position: "", shift_id: null, monthly_salary: "4500" }, ar, "ج.م")).toBe("الاسم: منى · الراتب: 4,500.00 ج.م");
  // the payroll settings: which, from what to what, by the names of their own screen
  const settings = { grace_period_minutes: { from: 10, to: 15 }, late_penalty_multiplier: { from: null, to: 1.5 }, weekend_day: { from: 4, to: 5 }, default_shift_start_hour: { from: "09:00", to: "10:00" },
    records_attendance: { from: null, to: false }, missing_checkout_penalty_hours: { from: 2, to: null }, apply_missing_checkout_penalty: { from: true, to: false } };
  expect(inWords(settings, ar, "ج.م")).toBe("سماح التأخير: 10 ← 15 · خصم التأخير: مش متحدد ← 1.5 · يوم الإجازة الأسبوعية: الجمعة ← السبت · وردية اللي مالوش وردية: 09:00 ← 10:00"
    + " · تسجيل الحضور: مش متحدد ← لأ · خصم نسيان البصمة: 2 ← مش متحدد");
  expect(inWords(settings, (_, en) => en, "EGP")).toBe("Late arrival allowance: 10 → 15 · Lateness deduction: not set → 1.5 · Weekly day off: Friday → Saturday · Hours for people with no shift: 09:00 → 10:00"
    + " · Recording attendance: not set → no · Deduction for a missed punch: 2 → not set");
  expect(reasonOf("كسر شاشة", (_, en) => en)).toBe("كسر شاشة");
  expect(reasonOf("سلفة مرحّلة من رواتب شهر 2026-11 (لم يغطها صافي الراتب)", (_, en) => en)).toBe("Advance carried over from the salaries of 2026-11 (the net pay didn't cover it)");
});
