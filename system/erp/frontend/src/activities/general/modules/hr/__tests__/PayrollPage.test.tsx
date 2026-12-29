// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { EmployeesTab } from "../components/EmployeesTab";
import { SettingsTab } from "../components/SettingsTab";
import PayrollPage from "../PayrollPage";

// Several steps each wait for the last: a busy machine needs longer than the 1 s of a wait and the 5 s of a test.
configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 30_000 });

const entry = (id: string, emp_name: string, net_salary: string, more = {}) => ({
  id, employee_id: `e${id}`, emp_name, position: "بائع", net_salary, base_salary: "6000.00", base_pay: "5800.00", bonus: "250.00",
  deductions: "0", advances: "500.00", advances_carried: "0", lateness_deduction: "0", overtime_pay: "0", bonus_payment: "0",
  drawer_variance: "0", working_days: 26, notes: null, ...more,
});
const ENTRIES = [entry("1", "محمد عبد الرحمن إبراهيم", "5550.00"), entry("2", "سارة علي", "4200.50", { position: null })];
const DAYS = [
  { date: "2026-11-01", status: "present", check_in: "2026-11-01T07:20:00Z", check_out: "2026-11-01T15:00:00Z", work_hours: 7.67, late_minutes: 20, overtime_hours: 0, note: "" },
  { date: "2026-11-02", status: "absent", work_hours: 0, late_minutes: 0, overtime_hours: 0, note: "" },
  { date: "2026-11-06", status: "weekend", work_hours: 0, late_minutes: 0, overtime_hours: 0, note: "عطلة أسبوعية" },
  { date: "2026-11-07", status: "present", check_in: "2026-11-07T07:00:00Z", check_out: null, work_hours: 8, late_minutes: 0, overtime_hours: 0, note: "لم يسجل خروج" },
];
let status = "review";
let period: object = {};
let rows: object[] = ENTRIES;

const served = async (path: string): Promise<unknown> => {
  if (path === "/hr/settings") return { records_attendance: null, days_in_month: 26, paid_leave_days: 4, grace_period_minutes: 10, late_penalty_multiplier: "2",
    missing_checkout_penalty_hours: "2", apply_missing_checkout_penalty: true, overtime_enabled: true, weekend_paid: true, weekend_day: 4, day_start_hour: 5,
    default_shift_start_hour: 9, default_shift_end_hour: 21 };
  if (path === "/hr/payroll") return rows;
  if (path === "/hr/payroll/period") return { id: "p", month: "2026-11", status, basis: "attendance", attendance_days: 40, ...period };
  if (path === "/hr/payroll/1/breakdown") return { employee: ENTRIES[0].emp_name, month: "2026-11", period_status: status, breakdown: DAYS, entry: rows[0] };
  return [];
};
const get = vi.fn(served);
const send = vi.fn(async (path: string, body?: unknown) => ({ path, body }));
const print = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string) => get(p), put: (p: string, b: unknown) => send(p, b), post: (p: string, b: unknown) => send(p, b) } }));
vi.mock("@app/lib/documents", async (original) => ({ ...(await original<object>()), printDocument: print }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: { is_manager: true } }) }));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><PayrollPage /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );
const onAPhone = () => vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
const open = async () => {
  fireEvent.click(await screen.findByRole("button", { name: /محمد عبد الرحمن إبراهيم/ }));
  const dialog = await screen.findByRole("dialog");
  await within(dialog).findByRole("list", { name: "أيام الشهر" });
  return dialog;
};

const reset = () => { status = "review"; period = {}; rows = ENTRIES; send.mockClear(); get.mockImplementation(served); };

describe("how the month is calculated", () => {
  const whole = (days: number, words: string, from: string | null = null) => ({ working_days: null, without_attendance: { days, of: 30, from, words } });
  beforeEach(() => { reset(); status = "draft"; });
  afterEach(cleanup);

  it("asks a shop that never said and has no attendance, and calculates nothing before", async () => {
    period = { basis: "ask", attendance_days: 0 };
    rows = [];
    show();
    const ask = await screen.findByRole("group", { name: "المحل بيسجّل حضور الموظفين؟" });
    expect(screen.queryByRole("button", { name: /حساب رواتب الشهر|تقديم/ })).toBeNull();
    period = { basis: "full", attendance_days: 0 };
    fireEvent.click(within(ask).getByRole("button", { name: /مرتبه كامل/ }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/settings", { settings: { records_attendance: false } }));
    expect(await screen.findByText("من غير حضور:")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /حساب رواتب الشهر/ }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/payroll/calculate", expect.anything()));
  });

  it("asks again over a month of zeros, so it can't be submitted", async () => {
    period = { basis: "ask", attendance_days: 0 };
    rows = [entry("1", "محمد", "0.00", { base_pay: "0.00", working_days: 0 })];
    show();
    await screen.findByRole("group", { name: "المحل بيسجّل حضور الموظفين؟" });
    expect(screen.queryByRole("button", { name: /تقديم/ })).toBeNull();
  });

  it("says the salaries are whole and why, and what part of the month a joiner is paid", async () => {
    period = { basis: "full", attendance_days: 0 };
    rows = [entry("1", "محمد عبد الرحمن إبراهيم", "6000.00", { base_pay: "6000.00", ...whole(30, "الشهر كامل") }),
      entry("2", "سارة علي", "4000.00", { base_pay: "4000.00", ...whole(20, "من 11 نوفمبر لآخر الشهر: 20 يوم من 30", "2026-11-11") })];
    onAPhone();
    show();
    expect((await screen.findByText("من غير حضور:")).parentElement!.textContent).toContain("المحل مابيسجّلش حضور");
    const [first, second] = within(await screen.findByRole("list", { name: "رواتب الشهر" })).getAllByRole("listitem");
    expect(first.textContent).not.toContain("الشهر كامل");
    expect(second.textContent).toContain("20 يوم من 30");
    fireEvent.click(within(first).getByRole("button", { name: /محمد/ }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("محسوب من غير حضور: الشهر كامل.")).toBeTruthy();
    expect(within(dialog).queryByRole("list", { name: "أيام الشهر" })).toBeNull();
    expect(dialog.textContent).not.toContain("ساعات العمل");
    vi.restoreAllMocks();
  });

  it("doesn't calculate a whole salary before its month starts", async () => {
    period = { basis: "full", attendance_days: 0 };
    rows = [];
    show();
    fireEvent.change(await screen.findByLabelText("الشهر"), { target: { value: "2099-01" } });
    expect(await screen.findByText("الشهر ده لسه مابدأش.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /حساب رواتب الشهر/ })).toBeNull();
  });

  it("questions a month with no attendance in a shop that records it", async () => {
    period = { basis: "attendance", attendance_days: 0 };
    rows = [entry("1", "محمد", "0.00", { base_pay: "0.00", working_days: 0 })];
    show();
    expect((await screen.findByText(/مفيش حضور متسجل في الشهر ده/)).textContent).toContain("؟");
    expect(screen.getByRole("link", { name: "تسجيل الحضور" }).getAttribute("href")).toBe("/hr?tab=attendance");
  });

  it("names the one employee with no attendance among others who have it", async () => {
    rows = [ENTRIES[0], entry("2", "سارة علي", "0.00", { base_pay: "0.00", working_days: 0 })];
    show();
    expect(await screen.findAllByText("مفيش له حضور في الشهر")).toHaveLength(1);
    expect(screen.queryByText(/مفيش حضور متسجل/)).toBeNull();
  });

  it("asks to calculate again when the way changed after", async () => {
    period = { basis: "full", attendance_days: 40 };
    show();
    expect(await screen.findByText(/طريقة الحساب اتغيّرت/)).toBeTruthy();
    expect(screen.queryByText("من غير حضور:")).toBeNull();
  });
});

describe("employees with attendance and no shift", () => {
  const without = (n: number) => Array.from({ length: n }, (_, i) => entry(`${i + 1}`, `موظف ${i + 1}`, "6000.00", { not_counted: { overtime: true, lateness: false, missed_punches: 0 } }));
  const warning = /موظفين ليهم حضور ومالهمش وردية/;
  beforeEach(reset);
  afterEach(cleanup);

  it.each(["draft", "review"])("says before approval, in %s, whose overtime isn't counted, and links to each", async (at) => {
    status = at;
    rows = [...without(3), entry("9", "سارة علي", "4200.50")];
    show();
    expect((await screen.findByText(warning)).textContent).toBe("موظفين ليهم حضور ومالهمش وردية: 3. الإضافي بتاعهم مش محسوب.");
    const links = screen.getAllByRole("link", { name: /^تحديد وردية/ });
    expect(links.map((a) => a.textContent)).toEqual(["موظف 1", "موظف 2", "موظف 3"]);
    const to = new URL(links[0].getAttribute("href")!, "http://x");
    expect([to.pathname, to.searchParams.get("tab"), to.searchParams.get("employee"), to.searchParams.get("q")]).toEqual(["/hr", "employees", "e1", "موظف 1"]);
  });

  it("says which parts aren't counted, and who missed a punch", async () => {
    rows = [entry("1", "سارة علي", "6000.00", { not_counted: { overtime: true, lateness: false, missed_punches: 2 } }), ...without(1)];
    show();
    expect((await screen.findByText(warning)).textContent).toBe("موظفين ليهم حضور ومالهمش وردية: 2. مش محسوب ليهم: الإضافي، خصم نسيان البصمة.");
    expect(screen.getAllByText(/^نسيان بصمة/).map((x) => x.textContent)).toEqual(["نسيان بصمة: 2"]);
  });

  it("shows five of many, the rest with a tap, and the one setting that answers for all", async () => {
    rows = [...without(11), entry("99", "كريم حسن", "6000.00", { not_counted: { overtime: true, lateness: false, missed_punches: 2 } })];
    show();
    await screen.findByText(warning);
    const names = screen.getAllByRole("link", { name: /^تحديد وردية/ });
    expect([names.length, names[0].textContent]).toEqual([5, "كريم حسن"]); // the one who missed punches isn't folded away
    expect(screen.getByRole("link", { name: "وردية واحدة لكل اللي مالهمش" }).getAttribute("href")).toBe("/hr?tab=settings");
    fireEvent.click(screen.getByRole("button", { name: "و7 كمان" }));
    expect(screen.getAllByRole("link", { name: /^تحديد وردية/ })).toHaveLength(12);
  });

  it("says nothing when everyone has one, or once the month is approved", async () => {
    show();
    await screen.findAllByText("سارة علي");
    expect(screen.queryByText(warning)).toBeNull();
    cleanup();
    status = "approved";
    rows = without(2);
    show();
    await screen.findAllByText("موظف 1");
    expect(screen.queryByText(warning)).toBeNull();
  });

  it("opens the employee's form from the link at the shift, once", async () => {
    const mona = { id: "e1", name: "موظف 1", is_active: true, monthly_salary: "6000", shift_schedule: null, shift_id: null };
    get.mockImplementation(async (path: string) => (path === "/hr/employees" ? { items: [mona], total: 1 }
      : path === "/hr/settings" ? { default_shift_start_hour: null, default_shift_end_hour: null } : []));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ToastProvider><MemoryRouter initialEntries={["/hr?tab=employees&employee=e1&q=موظف 1"]}><EmployeesTab /></MemoryRouter></ToastProvider>
      </QueryClientProvider>,
    );
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByDisplayValue("موظف 1")).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByLabelText("الوردية"));
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByText("مش محددة")).toBeTruthy(); // not "the default one": the shop set none
    fireEvent.click(screen.getByRole("button", { name: /موظف جديد/ }));
    expect(document.activeElement).toBe(await screen.findByLabelText("الاسم *"));
  });
});

describe("the month's payroll on a phone", () => {
  beforeEach(() => { reset(); get.mockClear(); print.mockClear(); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

  it("shows each name with the net pay, and the month's total", async () => {
    onAPhone();
    show();
    const list = await screen.findByRole("list", { name: "رواتب الشهر" });
    expect(screen.queryByRole("table")).toBeNull();
    const [first, second] = within(list).getAllByRole("listitem");
    expect(first.textContent).toContain("محمد عبد الرحمن إبراهيم");
    expect(first.textContent).toContain("5,550.00");
    expect(first.textContent).not.toContain("6,000.00");
    expect(second.textContent).toContain("4,200.50");
    expect(screen.getByText("إجمالي الصافي").parentElement!.textContent).toContain("9,750.50");
  });

  it("opens the rest with a tap: the lines, the days, the slip and the change", async () => {
    onAPhone();
    show();
    const dialog = await open();
    expect(dialog.textContent).toContain("6,000.00");
    expect(dialog.textContent).toContain("500.00");
    const [late, absent, off, noExit] = within(within(dialog).getByRole("list", { name: "أيام الشهر" })).getAllByRole("listitem");
    expect(late.textContent).toContain("تأخير 20 د");
    expect(absent.textContent).toContain("غائب");
    expect(off.textContent!.match(/عطلة أسبوعية/g)).toHaveLength(1);
    expect(noExit.textContent).toContain("لم يسجل خروج");
    expect(noExit.textContent).not.toMatch(/[–—]/);
    fireEvent.click(within(dialog).getByRole("button", { name: /قسيمة/ }));
    expect(print).toHaveBeenCalledWith("/hr/payroll/report/employee/e1", expect.objectContaining({ report_type: "ticket" }));
    fireEvent.click(within(dialog).getByRole("button", { name: /تعديل الراتب/ }));
    expect(await screen.findByLabelText("مكافأة")).toHaveProperty("value", "250.00");
  });

  it("offers no change once the month is paid", async () => {
    status = "paid";
    onAPhone();
    show();
    const dialog = await open();
    expect(within(dialog).queryByRole("button", { name: /تعديل الراتب/ })).toBeNull();
    expect(within(dialog).getByRole("button", { name: /قسيمة/ })).toBeTruthy();
  });

  it("keeps the table where there is room for it", async () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1100);
    show();
    const table = await screen.findByRole("table");
    expect(within(table).getByText("سارة علي")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "رواتب الشهر" })).toBeNull();
  });
});

describe("the page in English", () => {
  // Only the shop's own words (names, positions) may be Arabic.
  const arabic = () => (document.body.textContent ?? "").replace(/محمد|سارة|بائع/g, "").match(/[\u0600-\u06ff]+/g);
  beforeEach(() => { reset(); status = "draft"; useI18nStore.setState({ locale: "en" }); document.documentElement.lang = "en"; });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

  it.each([
    ["the question", { basis: "ask", attendance_days: 0 }, "Do you record attendance?"],
    ["whole salaries", { basis: "full", attendance_days: 0 }, "How pay is worked out changed after this month was calculated. Calculate again to apply it."],
    ["a month with no attendance", { basis: "attendance", attendance_days: 0 }, "Record attendance"],
  ])("has no Arabic of ours in %s", async (_name, p, text) => {
    period = p;
    rows = [entry("1", "محمد", "5550.00", { overtime_pay: "10.00", lateness_deduction: "5.00", advances_carried: "20.00", not_counted: { overtime: true, lateness: true, missed_punches: 2 } })];
    show();
    expect(await screen.findByText(text)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Details of محمد" }));
    await screen.findByText("no check-out");
    expect(arabic()).toBeNull();
  });

  it("says a joiner's days in words", async () => {
    period = { basis: "full", attendance_days: 0 };
    rows = [entry("2", "سارة", "4000.00", { base_pay: "4000.00", working_days: null,
      without_attendance: { days: 20, of: 30, from: "2026-11-11", words: "من 11 نوفمبر لآخر الشهر: 20 يوم من 30" } })];
    onAPhone();
    show();
    expect((await screen.findByText("Without attendance:")).parentElement!.textContent).toContain("everyone gets the full salary");
    expect((await screen.findByRole("list", { name: "The month's payroll" })).textContent).toMatch(/From .*11 November.*: 20 of 30 days/);
    expect(arabic()).toBeNull();
  });

  it("has the settings in English too", async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ToastProvider><SettingsTab /></ToastProvider>
      </QueryClientProvider>,
    );
    fireEvent.change(await screen.findByLabelText("Do you record attendance?"), { target: { value: "yes" } });
    expect(screen.getByLabelText("Working days in a month")).toHaveProperty("value", "26");
    expect(arabic()).toBeNull();
    fireEvent.change(screen.getByLabelText("Do you record attendance?"), { target: { value: "no" } });
    expect(screen.queryByLabelText("Working days in a month")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/settings", { settings: { records_attendance: false } }));
  });
});
