// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { useModulesStore } from "@app/stores/modules";
import { EmployeesTab } from "../components/EmployeesTab";
import { currentMonth } from "../lib";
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
    default_shift_start_hour: "09:00", default_shift_end_hour: "21:00" };
  if (path === "/hr/payroll") return rows;
  if (path === "/hr/payroll/period") return { id: "p", month: "2026-11", status, basis: "attendance", asks: [], attendance_days: 40, changed: [], changed_rules: [], earlier_records: [], ...period };
  if (path === "/hr/payroll/1/breakdown") return { employee: ENTRIES[0].emp_name, month: "2026-11", period_status: status, breakdown: DAYS, entry: rows[0] };
  return [];
};
const get = vi.fn(served);
const send = vi.fn(async (path: string, body?: unknown) => ({ path, body }));
const print = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string) => get(p), put: (p: string, b: unknown) => send(p, b), post: (p: string, b: unknown) => send(p, b) } }));
vi.mock("@app/lib/documents", async (original) => ({ ...(await original<object>()), printDocument: print }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: { is_manager: true } }) }));

const show = (at = "/hr/payroll") =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter initialEntries={[at]}><PayrollPage /></MemoryRouter></ToastProvider>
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

  const ALL = ["records_attendance", "days_in_month", "paid_leave_days"];

  it("asks a shop that never said and has no attendance, and calculates nothing before", async () => {
    period = { basis: "ask", asks: ALL, attendance_days: 0 };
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

  it("asks a shop that goes by attendance what the salary is divided by and the paid leave, with nothing picked", async () => {
    period = { basis: "ask", asks: ALL, attendance_days: 0 };
    rows = [];
    show();
    const DAYS_ASKED = "المرتب بيتقسم على كام يوم في الشهر؟", LEAVE_ASKED = "كام يوم إجازة بأجر في الشهر؟";
    const yes = await screen.findByRole("button", { name: /أيوه/ });
    expect(screen.queryByLabelText(LEAVE_ASKED)).toBeNull(); // whole salaries need neither
    fireEvent.click(yes);
    expect(send).not.toHaveBeenCalled();
    const days = screen.getByRole("textbox", { name: DAYS_ASKED }) as HTMLInputElement, leave = screen.getByLabelText(LEAVE_ASKED) as HTMLInputElement;
    const save = screen.getByRole("button", { name: "حفظ" }) as HTMLButtonElement;
    expect([days.value, leave.value, save.disabled]).toEqual(["", "", true]);
    const thirty = screen.getByRole("button", { name: "30" });
    fireEvent.click(thirty);
    expect([thirty.getAttribute("aria-pressed"), days.value, save.disabled]).toEqual(["true", "", true]); // the box is for another number
    fireEvent.change(leave, { target: { value: "0" } });
    expect(save.disabled).toBe(false);
    fireEvent.change(days, { target: { value: "32" } });
    expect([thirty.getAttribute("aria-pressed"), save.disabled]).toEqual(["false", true]);
    fireEvent.change(days, { target: { value: "٢٤" } });
    fireEvent.click(save);
    await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/settings", { settings: { records_attendance: true, days_in_month: 24, paid_leave_days: 0 } }));
  });

  it("asks only what isn't answered", async () => {
    period = { asks: ["paid_leave_days"] };
    show();
    fireEvent.change(await screen.findByLabelText("كام يوم إجازة بأجر في الشهر؟"), { target: { value: "2" } });
    expect(screen.queryByText(/بيسجّل حضور الموظفين|بيتقسم على كام/)).toBeNull();
    expect(screen.queryByRole("button", { name: /تقديم|إعادة الحساب/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/settings", { settings: { paid_leave_days: 2 } }));
  });

  it("asks again over a month of zeros, so it can't be submitted", async () => {
    period = { basis: "ask", asks: ALL, attendance_days: 0 };
    rows = [entry("1", "محمد", "0.00", { base_pay: "0.00", working_days: 0 })];
    show();
    await screen.findByRole("group", { name: "المحل بيسجّل حضور الموظفين؟" });
    expect(screen.queryByRole("button", { name: /تقديم/ })).toBeNull();
  });

  it("says from which month attendance counts, once it is turned on, and that this one is paid in full", async () => {
    period = { basis: "full", attendance_days: 3, attendance_from: "2026-12" };
    rows = [entry("1", "محمد عبد الرحمن إبراهيم", "6000.00", { base_pay: "6000.00", ...whole(30, "الشهر كامل") })];
    status = "draft";
    show();
    const said = (await screen.findByText((said) => said.replace(/[\u2066-\u2069]/g, "") === "الحضور هيبدأ يتحسب من 1 ديسمبر.")).parentElement!;
    expect(said.textContent).toContain("الشهر ده بيتدفع كامل");
    expect(within(said).queryByRole("link")).toBeNull();
    expect(screen.queryByText("من غير حضور:")).toBeNull();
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

  it("opens on the month a link names, and on this one when it names none", async () => {
    const month = () => document.querySelector<HTMLInputElement>("input[type=month]")!.value;
    show("/hr/payroll?month=2026-09");
    expect(month()).toBe("2026-09");
    cleanup();
    show("/hr/payroll?month=2026-13");
    expect(month()).toBe(currentMonth());
  });

  it("heads the columns with overtime and lateness only where attendance counted", async () => {
    const heads = async () => (await screen.findAllByRole("columnheader")).slice(3, 5).map((h) => h.textContent);
    show();
    expect(await heads()).toEqual(["مكافآت وإضافي", "خصومات وتأخير"]);
    cleanup();
    period = { basis: "full", attendance_days: 0 };
    rows = [entry("1", "محمد عبد الرحمن إبراهيم", "6000.00", { base_pay: "6000.00", ...whole(30, "الشهر كامل") })];
    show();
    expect(await heads()).toEqual(["مكافآت", "خصومات"]);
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
    expect(screen.getByRole("link", { name: "وردية واحدة لكل اللي مالهمش" }).getAttribute("href")).toBe("/settings/payroll?at=hr.default_shift");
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
    get.mockImplementation(async (path: string) => (path === "/hr/employees/accounts" ? { items: [], counts_from: "2026-11-01" } : path === "/hr/employees" ? { items: [mona], total: 1 }
      : path === "/hr/settings" ? { default_shift_start_hour: null, default_shift_end_hour: null } : []));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(["role-screens", "none"], { features: { "hr.attendance": true } });
    render(
      <QueryClientProvider client={client}>
        <ToastProvider><MemoryRouter initialEntries={["/hr?tab=employees&employee=e1&q=موظف 1"]}><EmployeesTab /></MemoryRouter></ToastProvider>
      </QueryClientProvider>,
    );
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByDisplayValue("موظف 1")).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(within(dialog).getByLabelText("الوردية")));
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByText("مش محددة")).toBeTruthy(); // not "the default one": the shop set none
    fireEvent.click(screen.getByRole("button", { name: /موظف جديد/ }));
    const name = await screen.findByLabelText("الاسم *");
    await waitFor(() => expect(document.activeElement).toBe(name));
  });
});

describe("a month something changed in after it was calculated", () => {
  const advance = { what: "advance", change: "added", amount: "300.00", date: "2026-11-28" };
  const karim = { employee_id: "9", name: "كريم حسن", changes: [advance, { what: "salary", from: "5200.00", to: "6000.00" }] };
  beforeEach(() => { reset(); period = { changed: [karim] }; });
  afterEach(cleanup);
  const box = async () => (await screen.findByText("في حاجة اتغيرت بعد الحساب")).parentElement!;

  it.each([["draft", /تقديم للمراجعة/], ["review", /^اعتماد$/]])("says what and who in %s, and offers only to calculate again", async (state, next) => {
    status = state;
    show();
    expect((await box()).textContent).toMatch(/كريم حسن: سلفة .*300\.00.* بتاريخ \W*28 نوفمبر\W*، المرتب كان .*5,200\.00.* وبقى .*6,000\.00/);
    expect(screen.queryByRole("button", { name: next })).toBeNull();
    period = {};
    fireEvent.click(screen.getByRole("button", { name: "احسب تاني" }));
    await waitFor(() => expect(send.mock.calls.map(([p]) => p)).toEqual(["/hr/payroll/calculate"]));
    expect(await screen.findByRole("button", { name: next })).toBeTruthy();
  });

  it("still pays an approved month, and says what waits for the next one", async () => {
    status = "approved";
    const shortage = { what: "deduction", change: "added", amount: "20.00", date: "2026-11-30" };
    period = { changed: [karim, { employee_id: "8", name: "منى علي", changes: [shortage] }], changed_rules: ["overtime_enabled"] };
    show();
    const next = (await screen.findByText("اتغير بعد الاعتماد، وهيتحسب الشهر الجاي")).nextElementSibling!;
    expect(next.textContent).toMatch(/كريم حسن: سلفة .*300\.00.*المرتب كان .*5,200\.00.* وبقى .*6,000\.00/);
    expect(next.textContent).toContain("منى علي: خصم"); // a till shortage too
    expect(screen.queryByText(/إعدادات الرواتب:/)).toBeNull();
    expect(screen.getByRole("button", { name: /صرف الرواتب/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: "إعادة فتح" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "احسب تاني" })).toBeNull();
  });

  it("says a last day changed since the approval is counted by no month, unless this one is opened again", async () => {
    status = "approved";
    period = { changed: [{ ...karim, changes: [{ what: "left", to: "2026-11-10" }] }] };
    show();
    const said = await screen.findByText(/آخر يوم شغل اتغيّر بعد الاعتماد، والشهر هيتصرف زي ما اتعتمد/);
    expect(said.nextElementSibling!.textContent).toMatch(/كريم حسن: آخر يوم شغل \W*10 نوفمبر/);
    expect(screen.queryByText("اتغير بعد الاعتماد، وهيتحسب الشهر الجاي")).toBeNull();
  });

  const added = (id: string, name: string, hired: string | null) => ({ employee_id: id, name, changes: [{ what: "missing", hired, back: false }] });

  it("names who was added after the calculation, and asks for a start date where there is none", async () => {
    status = "review";
    period = { changed: [added("9", "سارة عادل", "2026-11-01")] };
    show();
    expect((await box()).textContent).toMatch(/سارة عادل: اتضاف بعد الحساب$/);
    expect(screen.queryByRole("button", { name: /^اعتماد$/ })).toBeNull();
    expect(screen.getByRole("button", { name: "احسب تاني" })).toBeTruthy();
    cleanup();
    period = { changed: [{ employee_id: "9", name: "هشام رجب", changes: [{ what: "missing", hired: "2024-02-01", back: true }] }] };
    show();
    expect((await box()).textContent).toMatch(/هشام رجب: رجع الشغل بعد الحساب.*لو رجع بعده، غيّر تاريخ تعيينه ليوم رجوعه قبل ما تحسب\.$/);
    cleanup();
    period = { changed: [added("9", "سارة عادل", null)] };
    show();
    expect((await box()).textContent).toMatch(/سارة عادل: اتضاف بعد الحساب، ومن غير تاريخ تعيين.*لو بدأ بعده، اكتب تاريخ تعيينه قبل ما تحسب\.$/);
  });

  it("says who isn't in an approved month and in a paid one, apart from what the next month counts", async () => {
    status = "approved";
    period = { changed: [karim, added("9", "سارة عادل", "2026-11-01")] };
    show();
    const said = await screen.findByText("في موظف مش في مرتبات الشهر ده، والشهر هيتصرف زي ما اتعتمد. عشان تضيفه، افتح الشهر تاني.");
    expect(said.nextElementSibling!.textContent).toBe("سارة عادل");
    expect(screen.getByText("اتغير بعد الاعتماد، وهيتحسب الشهر الجاي").nextElementSibling!.textContent).not.toContain("سارة عادل");
    expect(screen.getByRole("button", { name: /صرف الرواتب/ })).toBeTruthy();
    cleanup();
    status = "paid";
    period = { changed: [added("9", "سارة عادل", "2026-11-01"), added("8", "منى علي", null)] };
    show();
    expect((await screen.findByText("في موظفين مش في مرتبات الشهر ده، والشهر اتصرف من غيرهم.")).nextElementSibling!.textContent).toBe("سارة عادلمنى علي");
    expect(screen.queryByRole("button", { name: "احسب تاني" })).toBeNull();
  });

  it("names the shop's rules and a shift that changed", async () => {
    status = "review";
    period = { changed: [{ ...karim, changes: [{ what: "shift", from: "09:00-17:00", to: null }, { what: "lateness" }, { what: "hired" }] }],
      changed_rules: ["late_penalty_multiplier", "missing_checkout_penalty_hours", "apply_missing_checkout_penalty"] };
    show();
    const said = (await box()).textContent;
    expect(said).toContain("إعدادات الرواتب: خصم التأخير، خصم نسيان البصمةكريم حسن"); // named once each
    expect(said).toContain("كريم حسن: الوردية كانت 09:00-17:00 وبقت مش محددة، إعدادات التأخير بتاعته، تاريخ التعيين");
    cleanup();
    period = { changed_rules: ["missed_punch_counted_once"] }; // ours, not the shop's: its settings are as they were
    show();
    expect((await box()).textContent).toContain("خصم نسيان البصمة بقى بيتحسب مرة واحدة");
    expect((await box()).textContent).not.toContain("إعدادات الرواتب");
    cleanup();
    period = { changed_rules: ["days_away_counted"] };
    show();
    expect((await box()).textContent).toContain("كانوا بيتحسبوا غياب");
    expect((await box()).textContent).not.toContain("إعدادات الرواتب");
    cleanup();
    period = { changed_rules: ["weekend_day"] };
    show();
    expect((await box()).textContent).toContain("يوم الإجازة الأسبوعية");
    expect(screen.queryByRole("button", { name: /^اعتماد$/ })).toBeNull();
    expect(screen.getByRole("button", { name: "احسب تاني" })).toBeTruthy();
  });

  it("shows five of many, the rest with a tap", async () => {
    period = { changed: Array.from({ length: 7 }, (_, i) => ({ employee_id: String(i), name: `موظف ${i}`, changes: [{ what: "attendance" }] })) };
    show();
    expect((await box()).querySelectorAll("strong")).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "و2 كمان" }));
    expect((await box()).querySelectorAll("strong")).toHaveLength(7);
  });

  it("finds out when a step is refused", async () => {
    status = "draft";
    period = {};
    show();
    const submit = await screen.findByRole("button", { name: /تقديم للمراجعة/ });
    period = { changed: [karim] };
    send.mockRejectedValueOnce(new Error("في حاجة اتغيرت بعد الحساب: كريم حسن. احسب تاني."));
    fireEvent.click(submit);
    await box();
    expect(screen.queryByText(/كريم حسن\. احسب تاني/)).toBeNull(); // said once
  });
});

describe("advances from earlier months", () => {
  const old = (id: string, more = {}) => ({ id, name: "كريم حسن", kind: "advance", amount: "300.00", date: "2026-09-28", note: "", state: "collect", reason: null, ...more });
  const list = () => screen.findByRole("region", { name: "سلف من شهور فاتت" });
  beforeEach(() => { reset(); status = "draft"; });
  afterEach(cleanup);

  it.each(["draft", "review"])("are seen in %s before the approval, with what will be deducted", async (state) => {
    status = state;
    period = { earlier_records: [old("1"), old("2", { name: "منى علي", amount: "50.00", state: "left_out", reason: "اتفقنا على الشهر الجاي" }), old("3", { state: "settled", reason: "اتخصمت كاش" })] };
    show();
    const box = await list();
    expect(box.textContent).toMatch(/هيتخصم منها .*300\.00.* مع الشهر ده/);
    const rows = within(box).getAllByRole("listitem").map((li) => li.textContent);
    expect(rows[0]).toMatch(/كريم حسن.*300\.00.*2026/);
    expect(rows[1]).toContain("متسابة الشهر ده: اتفقنا على الشهر الجاي");
    expect(rows[2]).toContain("اتسوّت قبل كده: اتخصمت كاش");
  });

  it("say what each is when they aren't all advances, and what is added apart", async () => {
    useModulesStore.setState({ activeModules: ["hr", "accounting"] });
    period = { earlier_records: [old("1"), old("2", { kind: "deduction", amount: "45.00", note: "عجز الدرج" }), old("3", { kind: "bonus", amount: "20.00" })] };
    show();
    const box = await screen.findByRole("region", { name: "سلف وخصومات ومكافآت من شهور فاتت" });
    expect(box.textContent).toMatch(/هيتخصم منها .*345\.00.* مع الشهر ده، وهيتضاف .*20\.00/);
    const row = within(box).getAllByRole("listitem")[1];
    expect(row.textContent).toMatch(/خصم .*45\.00.*عجز الدرج/);
    fireEvent.click(within(row).getByText("اتسوّى قبل كده"));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("الخصم: اتسوّى قبل كده");
    expect(dialog.textContent).toContain("مش هيتحسب في أي شهر.");
    expect(dialog.textContent).not.toContain("القيد"); // only an advance is in the books
  });

  it.each([["سيبها الشهر ده", "left_out"], ["اتسوّت قبل كده", "settled"]])("%s asks why first", async (button, state) => {
    period = { earlier_records: [old("1")] };
    show();
    fireEvent.click(within(await list()).getByText(button));
    const dialog = await screen.findByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "حفظ" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText("السبب"), { target: { value: " اتفقنا " } });
    fireEvent.click(save);
    await waitFor(() => expect(send.mock.calls[0]?.slice(0, 2)).toEqual([expect.stringMatching(/^\/hr\/payroll\/period\/earlier-records\/1\?month=/), { state, reason: "اتفقنا" }]));
  });

  it.each([true, false])("says the entry is still to be made only in a shop with accounting: %s", async (books) => {
    useModulesStore.setState({ activeModules: books ? ["hr", "accounting"] : ["hr"] });
    period = { earlier_records: [old("1")] };
    show();
    fireEvent.click(within(await list()).getByText("سيبها الشهر ده"));
    expect(within(await screen.findByRole("dialog")).queryByText(/القيد لسه هيتعمل/)).toBeNull(); // nothing is settled
    fireEvent.click(screen.getByRole("button", { name: "رجوع" }));
    fireEvent.click(within(await list()).getByText("اتسوّت قبل كده"));
    expect(!!within(await screen.findByRole("dialog")).queryByText(/القيد لسه هيتعمل/)).toBe(books);
  });

  it("deducts one again without asking, and isn't there once approved or with none", async () => {
    period = { earlier_records: [old("1", { state: "left_out", reason: "بعدين" })] };
    show();
    fireEvent.click(within(await list()).getByText("اخصمها الشهر ده"));
    await waitFor(() => expect(send.mock.calls[0]?.[1]).toEqual({ state: "collect" }));
    cleanup();
    period = {};
    show();
    await screen.findByRole("button", { name: /تقديم للمراجعة/ });
    expect(screen.queryByRole("region", { name: "سلف من شهور فاتت" })).toBeNull();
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
    expect(within(first).getByText("محمد عبد الرحمن إبراهيم").className).toContain("line-clamp-3"); // a name is never cut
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
    expect(noExit.textContent).toContain("ماسجّلش انصراف، اتحسب لآخر الوردية");
    expect(noExit.textContent).not.toMatch(/[–—]/);
    fireEvent.click(within(dialog).getByRole("button", { name: /إيصال المرتب/ }));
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
    expect(within(dialog).getByRole("button", { name: /إيصال المرتب/ })).toBeTruthy();
  });

  it("keeps the table where there is room for it", async () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1100);
    show();
    const table = await screen.findByRole("table");
    expect(within(table).getByText("سارة علي")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "رواتب الشهر" })).toBeNull();
  });
});

describe("who left", () => {
  beforeEach(() => { reset(); status = "draft"; });
  afterEach(cleanup);

  it("names whose last day nobody wrote, with the way to write it", async () => {
    period = { basis: "full", leavers: [{ id: "e7", name: "ياسر", needs: "day", left_on: null }] };
    rows = [entry("2", "سارة علي", "4000.00", { working_days: null, without_attendance: { days: 30, of: 30, from: null, to: null, words: "الشهر كامل" } })];
    show();
    const link = await screen.findByRole("link", { name: "آخر يوم شغل ياسر" });
    const to = new URL(link.getAttribute("href")!, "http://x");
    expect([to.pathname, to.searchParams.get("employee"), to.searchParams.get("at")]).toEqual(["/hr", "e7", "last-day"]);
    expect(screen.getByText(/دوس على الاسم واكتب آخر يوم/)).toBeTruthy();
  });

  it("asks to calculate again when a last day was written after, and not before", async () => {
    period = { basis: "full", leavers: [], changed: [{ employee_id: "e8", name: "هالة", changes: [{ what: "left", to: "2026-11-14" }] }] };
    rows = [entry("2", "سارة علي", "4000.00", { working_days: null, without_attendance: { days: 30, of: 30, from: null, to: null, words: "الشهر كامل" } })];
    show();
    expect((await screen.findByText("هالة:")).parentElement!.textContent).toMatch(/آخر يوم شغل .*14/);
    expect(screen.getByRole("button", { name: /احسب تاني/ })).toBeTruthy();
    expect(screen.queryByText(/محدش كتب/)).toBeNull();
  });
});

describe("the page in English", () => {
  // Only the shop's own words (names, positions) may be Arabic.
  const arabic = () => (document.body.textContent ?? "").replace(/محمد|سارة|بائع/g, "").match(/[\u0600-\u06ff]+/g);
  beforeEach(() => { reset(); status = "draft"; useI18nStore.setState({ locale: "en" }); document.documentElement.lang = "en"; });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

  it.each([
    ["the question", { basis: "ask", asks: ["records_attendance", "days_in_month", "paid_leave_days"], attendance_days: 0 }, "Do you record attendance?"],
    ["the questions about days", { asks: ["days_in_month", "paid_leave_days"] }, "How many paid leave days a month?"],
    ["whole salaries", { basis: "full", attendance_days: 0 }, "How pay is worked out changed after this month was calculated. Calculate again to apply it."],
    ["a month with no attendance", { basis: "attendance", attendance_days: 0 }, "Record attendance"],
  ])("has no Arabic of ours in %s", async (_name, p, text) => {
    period = p;
    rows = [entry("1", "محمد", "5550.00", { overtime_pay: "10.00", lateness_deduction: "5.00", advances_carried: "20.00", not_counted: { overtime: true, lateness: true, missed_punches: 2 } })];
    show();
    expect(await screen.findByText(text)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Details of محمد" }));
    await screen.findByText("no check-out, counted to the shift's end");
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

  it.each([
    [null, "2026-11-14", 14, /Up to .*14 November.*: 14 of 30 days/],
    ["2026-11-05", "2026-11-14", 10, /From .*5 November.* to .*14 November.*: 10 of 30 days/],
    ["2026-11-14", "2026-11-14", 1, /14 November.* only: 1 of 30 days/],
  ])("says a leaver's days in words: from %s to %s", async (from, to, days, words) => {
    period = { basis: "full", attendance_days: 0, leavers: [{ id: "l1", name: "محمد", needs: "day", left_on: null }],
      changed: [{ employee_id: "l2", name: "محمد", changes: [{ what: "left", to }, { what: "left", to: null }] }] };
    rows = [entry("2", "سارة", "4000.00", { working_days: null, without_attendance: { days, of: 30, from, to, words: "كلام" } })];
    onAPhone();
    show();
    expect((await screen.findByRole("list", { name: "The month's payroll" })).textContent).toMatch(words);
    expect(screen.getByRole("link", { name: "The last day of محمد" })).toBeTruthy();
    expect(screen.getByText("محمد:").parentElement!.textContent).toMatch(/last day worked .*; back at work/);
    expect(arabic()).toBeNull();
  });
});

describe("a month whose books are closed", () => {
  beforeEach(reset);
  afterEach(cleanup);
  const said = "شهر 2026-11 مغلق، فالمرتبات هتتسجل مصروف بتاريخ النهارده، باسم «مرتبات نوفمبر 2026».";

  it("says before the approval that its salaries are an expense of today", async () => {
    period = { month_closed: true, expense_title: "مرتبات نوفمبر 2026" };
    show();
    fireEvent.change(await screen.findByLabelText("الشهر"), { target: { value: "2026-11" } });
    await screen.findByText(said);
    expect(send).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "اعتماد" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/payroll/period/approve?month=2026-11", undefined));
  });

  it("says nothing about an open month", async () => {
    period = { month_closed: false, expense_title: "مرتبات نوفمبر 2026" };
    show();
    await screen.findByRole("button", { name: "اعتماد" });
    expect(screen.queryByText(/مغلق/)).toBeNull();
  });
});

describe("the note beside a changed salary", () => {
  beforeEach(reset);
  afterEach(cleanup);
  const printed = "بتتطبع في إيصال المرتب جنب المبلغ اللي غيّرته.", old = "الملاحظة دي قديمة وما بتتطبعش في إيصال المرتب. لو عدّلتها هتتطبع.";
  const change = async () => {
    fireEvent.click((await screen.findAllByRole("button", { name: /^تعديل راتب محمد/ }))[0]);
    return (await screen.findByLabelText("ملاحظات")) as HTMLInputElement;
  };
  const save = () => fireEvent.submit(document.querySelector("[role=dialog] form")!);
  const sent = (body: object) => waitFor(() => expect(send).toHaveBeenCalledWith("/hr/payroll/1", expect.objectContaining(body)));

  it("says it is printed on the payslip, and tells the server it was written knowing that", async () => {
    show();
    const note = await change();
    expect(document.getElementById(note.getAttribute("aria-describedby")!)?.textContent).toBe(printed);
    fireEvent.change(note, { target: { value: "بدل انتقال" } });
    save();
    await sent({ notes: "بدل انتقال", notes_on_slip: true });
  });

  it("keeps an older note off the payslip until someone changes it", async () => {
    rows = [entry("1", "محمد عبد الرحمن إبراهيم", "5550.00", { notes: "غلطة منه", notes_on_slip: false })];
    show();
    const note = await change();
    const hint = () => document.getElementById("adj-notes-hint")?.textContent;
    expect(hint()).toBe(old);
    fireEvent.change(note, { target: { value: "بدل انتقال" } });
    expect(hint()).toBe(printed);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /^إغلاق/ }));
    await change();
    expect(hint()).toBe(old); // closed without saving
    save();
    await sent({ notes: "غلطة منه", notes_on_slip: false });
  });
});
