// @vitest-environment jsdom
// HR with its features on and off: what goes, what stays, and what is said.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import HrPage from "../HrPage";
import Turning from "../settings/Turning";

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 40_000 });

const MONA = { id: "e1", name: "منى", emp_code: "7", position: null, monthly_salary: "6000.00", shift_id: "s1", shift_name: "صباحي", shift_schedule: null, hire_date: null,
  left_on: null, is_active: true, user_id: "u1", ignore_lateness: true, max_lateness_before_overtime_cancellation: 30 };
const ACCOUNTS = { items: [], counts_from: "2026-11-01" };
const GIVEN = { id: "a1", employee_id: "e1", emp_name: "Mona", amount: "500.00", date: "2026-11-05", note: null, record_type: "سلفة", status: "active", carried_from_period_id: null,
  collected_month: null, settled_reason: null, cancel_reason: null };
let days: object[] = [];
let turning: object = {};
const get = vi.fn(async (path: string, _q?: unknown): Promise<unknown> =>
  path === "/hr/employees" ? { items: [MONA], total: 1 } : path === "/hr/employees/accounts" ? ACCOUNTS : path === "/hr/attendance" ? { items: days, total: days.length }
    : path === "/hr/advances" ? { items: [GIVEN], total: 1 } : path === "/hr/attendance/turning" ? turning : path === "/hr/settings" ? {} : []);
const send = vi.fn(async (..._sent: unknown[]) => ({}));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string, q?: unknown) => get(p, q), put: (p: string, b: unknown) => send(p, b), post: (p: string, b: unknown) => send(p, b) } }));
const may = vi.hoisted(() => ({ payroll: true }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (p: string) => p !== "payroll" || may.payroll, user: {} }) }));

const show = (features: Record<string, true> | undefined, tab = "employees") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(["role-screens", "none"], { features });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={[`/hr?tab=${tab}`]}><HrPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
};
const ALL = { "hr.attendance": true, "hr.advances": true } as const;
const tabs = () => screen.getAllByRole("tab").map((t) => t.textContent!.trim());

beforeEach(() => { days = []; may.payroll = true; send.mockClear(); get.mockClear(); });
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

it("has every tab with both on, and says nothing", () => {
  show(ALL, "attendance");
  expect(tabs()).toEqual(["الموظفون", "الحضور", "السلف والخصومات", "الورديات", "سجل التدقيق"]);
  expect(screen.getByRole("tab", { name: "الحضور" }).getAttribute("aria-selected")).toBe("true");
  expect(screen.queryByText(/الحضور مقفول/)).toBeNull();
});

it("without attendance has no tab for it, opens on the employees, and offers to turn it on to whoever may", async () => {
  show({ "hr.advances": true }, "attendance");
  expect(tabs()).toEqual(["الموظفون", "السلف والخصومات", "سجل التدقيق"]);
  expect(screen.getByRole("tab", { name: "الموظفون" }).getAttribute("aria-selected")).toBe("true");
  expect(screen.getByRole("link", { name: "شغّله" }).getAttribute("href")).toContain("/settings/payroll?at=hr.records_attendance");
  expect(screen.getByText(/الحضور مقفول/)).toBeTruthy();
  cleanup();
  may.payroll = false; // a branch's manager, who opens it by its address
  show({ "hr.advances": true });
  expect(screen.getByRole("heading", { name: "الحضور والإجازات" })).toBeTruthy();
  expect(screen.getByText("المحل موقّف تسجيل الحضور.")).toBeTruthy();
  expect(screen.queryByRole("tab")).toBeNull();
});

it("doesn't say attendance is off before it knows", () => {
  show(undefined);
  expect(screen.queryByText(/الحضور مقفول/)).toBeNull();
});

it("without attendance an employee has no shift to fill in, and keeps the one they had", async () => {
  show({ "hr.advances": true });
  expect(await screen.findByText("منى")).toBeTruthy();
  expect(screen.queryByText("صباحي")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "تعديل منى" }));
  const form = within(await screen.findByRole("dialog"));
  expect(form.queryByLabelText("الوردية")).toBeNull();
  expect(form.queryByLabelText("لا يُخصم منه تأخير")).toBeNull();
  fireEvent.change(form.getByLabelText(/^الراتب الشهري/), { target: { value: "6500" } });
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(send).toHaveBeenCalled());
  const [path, body] = send.mock.calls[0] as [string, Record<string, unknown>];
  expect(path).toBe("/hr/employees/e1");
  expect(body).toMatchObject({ monthly_salary: "6500.00", user_id: "u1" });
  for (const kept of ["shift_id", "shift_schedule", "ignore_lateness", "max_lateness_before_overtime_cancellation"]) expect(body).not.toHaveProperty(kept);
});

it("on a phone, too, their shift shows only with attendance", async () => {
  const wide = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
  show({ "hr.advances": true });
  const row = async () => (await screen.findByRole("list", { name: "الموظفون" })).textContent;
  expect(await row()).toContain("7");
  expect(await row()).not.toContain("صباحي");
  cleanup();
  show(ALL);
  expect(await row()).toContain("صباحي");
  wide.mockRestore();
});

it("reads the days once recorded from the employee's report, with attendance off", async () => {
  days = [{ id: "d1", work_date: "2026-11-02", check_in: "2026-11-02T09:05:00Z", check_out: "2026-11-02T17:00:00Z", status: "present" }, { id: "d2", work_date: "2026-11-03", check_in: null, check_out: null, status: "leave" }];
  show({});
  fireEvent.click(await screen.findByRole("button", { name: "تقرير منى" }));
  const list = await screen.findByRole("list", { name: "الحضور اللي اتسجّل في الشهر ده" });
  const [worked, leave] = within(list).getAllByRole("listitem");
  expect(worked.textContent).toContain("09:05 – 17:00");
  expect(leave.textContent).toContain("إجازة");
  cleanup();
  get.mockClear();
  show(ALL);
  fireEvent.click(await screen.findByRole("button", { name: "تقرير منى" }));
  expect(await screen.findByRole("button", { name: /تقرير المرتب بالتفصيل/ })).toBeTruthy();
  expect(get.mock.calls.some(([path]) => path === "/hr/attendance")).toBe(false); // it has its own tab
});

it("without advances gives no new one, and still lists what was given", async () => {
  show({ "hr.attendance": true }, "advances");
  expect(screen.getByRole("tab", { name: "الخصومات والمكافآت" })).toBeTruthy();
  expect(await screen.findByText("Mona")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "خصم أو مكافأة" }));
  const form = within(await screen.findByRole("dialog"));
  expect([...form.getByLabelText<HTMLSelectElement>("النوع").options].map((o) => o.value)).toEqual(["خصم", "مكافأة"]);
  expect(form.queryByLabelText(/بتتصرف من/)).toBeNull();
});

it("says the advances in English", async () => {
  useI18nStore.setState({ locale: "en" });
  document.documentElement.lang = "en";
  show(ALL, "advances");
  await screen.findByText("Mona");
  fireEvent.click(screen.getByRole("button", { name: "Cancel advance: Mona" }));
  expect(await screen.findByRole("dialog", { name: "Cancel Mona's advance" })).toBeTruthy();
  expect(arabicShown()).toEqual(["منى"]); // the employee's own name, in the list to choose from
});

it("says what changing the answer does, and only while it is changed", async () => {
  turning = { records: true, then: { ar: "الشهر ده هيتدفع كامل. الشهور المعتمدة زي ما هي.", en: "This month will be paid in full. Approved months stay as they are." } };
  const nothing = () => undefined;
  const under = (answer: string | null) => {
    cleanup();
    render(<QueryClientProvider client={new QueryClient()}><Turning values={{ "hr.records_attendance": answer }} set={nothing} problems={{}} path="" onDirty={nothing} onWork={nothing} about={nothing} aboutHelp={nothing} /></QueryClientProvider>);
  };
  under("no");
  expect((await screen.findByRole("status")).textContent).toBe("الشهر ده هيتدفع كامل. الشهور المعتمدة زي ما هي.");
  under("yes");
  await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("status")).toBeNull();
  turning = { records: null, then: null }; // the first answer changes nothing that was paid
  under("no");
  await waitFor(() => expect(get).toHaveBeenCalledTimes(3));
  expect(screen.queryByRole("status")).toBeNull();
});
