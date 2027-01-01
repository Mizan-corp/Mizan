// @vitest-environment jsdom
// «الحضور والإجازات» as a branch's manager opens it, a month that is only read, and an employee's branch on their form.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { today } from "@/lib/format";
import { arabicShown } from "@app/testing/arabicShown";
import HrPage from "../HrPage";

configure({ asyncUtilTimeout: 10_000 });

const asked = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), postForm: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: asked }));
const me = vi.hoisted(() => ({ perms: ["attendance"], everywhere: false }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (p: string) => p.split("|").some((x) => me.perms.includes(x)), user: { all_branches: me.everywhere } }) }));

const HERE = { id: "w1", name: "المعادي", seen: true, mine: true }, THERE = { id: "w2", name: "المهندسين", seen: true, mine: true }, AWAY = { id: "w3", name: "الشيخ زايد", seen: false, mine: false };
const person = (id: string, name: string, more = {}) => ({ id, name, emp_code: null, position: null, own: false, shift_name: null, shift_start: null, shift_end: null, shift_schedule: null, ...more });
const day = (id: string, name: string, more = {}) => ({ id, employee_id: `e${id}`, emp_name: name, work_date: "2026-11-30", check_in: "2026-11-30T09:10:00Z", check_out: "2026-11-30T17:40:00Z", status: "present",
  edited: false, edit_reason: null, notes: null, shift_override: null, excuse_no_late: false, excuse_no_early: false, excuse_allow_overtime: false, branch: "المعادي", own: false, ...more });
const KARIM = person("e1", "كريم سيد", { emp_code: "104", position: "فني صيانة", shift_name: "الصباحية", shift_start: "09:00", shift_end: "17:00" });
let shop: { places: object[]; people: object[]; days: object[]; closed: boolean; employees: object; branches: object[] };

const text = (el: Element) => el.textContent!.replace(/[\u2066-\u2069]/g, "");
const show = (tab = "") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["role-screens", "none"], { features: { "hr.attendance": true, "hr.advances": true } });
  client.setQueryData(["warehouses"], shop.places);
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={[`/hr${tab}`]}><HrPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
};

beforeEach(() => {
  me.perms = ["attendance"]; me.everywhere = false;
  shop = { places: [HERE, THERE, AWAY], people: [KARIM, person("e2", "منى السيد", { own: true }), person("e3", "نورهان")], days: [], closed: false, employees: { items: [], total: 0 }, branches: [HERE, THERE] };
  asked.get.mockImplementation(async (path: string) => ({
    "/hr/attendance": { items: shop.days, total: shop.days.length, page: 1, page_size: 50, closed: shop.closed },
    "/hr/attendance/choices": { people: shop.people, shifts: [{ id: "s2", name: "المسائية", start_time: "14:00", end_time: "22:00" }] },
    "/hr/employees": shop.employees, "/hr/employees/accounts": { items: [], counts_from: "2026-11-01", branches: shop.branches }, "/hr/settings": {}, "/hr/shifts": [],
  } as Record<string, unknown>)[path] ?? shop.places);
  asked.post.mockResolvedValue({}); asked.put.mockResolvedValue({});
});
afterEach(() => { cleanup(); Object.values(asked).forEach((f) => f.mockReset()); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

it("is one page of days for a branch's manager: no tab, no salary, and their own day is said to be somebody else's", async () => {
  shop.days = [day("1", "كريم سيد"), day("2", "منى السيد", { own: true }), day("3", "نورهان", { branch: "المهندسين", status: "leave", check_in: null, check_out: null, edited: true, edit_reason: "ظرف عائلي" })];
  show();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("الحضور والإجازات");
  expect(text(document.querySelector("h1 + p")!)).toBe("المعادي والمهندسين");
  const rows = within(await screen.findByRole("table")).getAllByRole("row").slice(1);
  expect(rows.map(text)).toEqual(["كريم سيدالمعادي30 نوفمبر 202609:1017:40", "منى السيدالمعادي30 نوفمبر 202609:1017:40ده يومك إنت، فحد تاني اللي يعدّله.", "نورهانالمهندسين30 نوفمبر 2026——إجازة · يدوي · ظرف عائلي"]);
  expect(rows.map((r) => within(r).queryAllByRole("button", { name: /^تعديل يوم/ }).length)).toEqual([1, 0, 1]);
  expect(screen.queryByRole("tab")).toBeNull();
  expect(document.body.textContent).not.toMatch(/مرتب|راتب|سلف|خصم/);
  expect([...new Set(asked.get.mock.calls.map(([path]) => path))].sort()).toEqual(["/hr/attendance", "/hr/attendance/choices"]);
  // The branch narrows the days, the people and the report.
  fireEvent.change(screen.getByLabelText("الفرع"), { target: { value: "w2" } });
  await waitFor(() => expect(asked.get).toHaveBeenCalledWith("/hr/attendance", expect.objectContaining({ branch: "w2" })));
  expect(asked.get).toHaveBeenCalledWith("/hr/attendance/choices", expect.objectContaining({ branch: "w2" }));
  expect([...screen.getByLabelText<HTMLSelectElement>("الفرع").options].map((o) => o.text)).toEqual(["فروعك كلها", "المعادي", "المهندسين"]);
  // Their own day opens to read.
  fireEvent.click(within(rows[1]).getByRole("button", { name: "منى السيد" }));
  const read = within(await screen.findByRole("dialog", { name: "منى السيد" }));
  expect(read.getByText("ده يومك إنت، فحد تاني اللي يعدّله.")).toBeTruthy();
  expect(read.queryByRole("button", { name: "حفظ" })).toBeNull();
});

it("records a day of somebody found by code, told apart by their job and shift, and never offers the reader", async () => {
  show();
  await screen.findByText("لا توجد سجلات حضور في هذا الشهر");
  fireEvent.click(screen.getByRole("button", { name: "تسجيل يوم" }));
  const form = within(await screen.findByRole("dialog", { name: "تسجيل حضور" }));
  const box = form.getByRole("combobox", { name: "الموظف" });
  fireEvent.click(box);
  expect(within(form.getByRole("listbox", { name: "الموظف" })).getAllByRole("option").map(text)).toEqual(["كريم سيد104 · فني صيانة · الصباحية (09:00–17:00)", "نورهانمن غير وردية"]);
  fireEvent.change(box, { target: { value: "104" } });
  fireEvent.keyDown(box, { key: "Enter" });
  expect((box as HTMLInputElement).value).toBe("كريم سيد");
  fireEvent.change(form.getByLabelText("الحضور"), { target: { value: "09:00" } });
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(asked.post).toHaveBeenCalledWith("/hr/attendance", expect.objectContaining({ employee_id: "e1", work_date: today(), check_in: "09:00", check_out: null })));
});

it("counts the days as they are said", async () => {
  for (const [n, ar, en] of [[1, "يوم حضور واحد", "1 day"], [2, "يومين حضور", "2 days"], [10, "10 أيام حضور", "10 days"], [11, "11 يوم حضور", "11 days"]] as const) {
    shop.days = Array.from({ length: n }, (_, i) => day(String(i), "كريم سيد"));
    for (const [locale, said] of [["ar", ar], ["en", en]] as const) {
      useI18nStore.setState({ locale });
      show();
      expect(await screen.findByText(said)).toBeTruthy();
      cleanup();
    }
  }
});

it("only reads the days of a month whose salaries are approved, for a branch's manager and for who does them", async () => {
  shop.closed = true; shop.days = [day("1", "كريم سيد")];
  for (const perms of [["attendance"], ["attendance", "payroll"]]) {
    me.perms = perms; me.everywhere = perms.length > 1;
    show("?tab=attendance");
    const table = within(await screen.findByRole("table"));
    expect(screen.getByText(/^مرتبات \S+ اعتمدت، فأيامه للقراية بس\.$/)).toBeTruthy();
    for (const name of [/^تعديل يوم/, "تسجيل يوم", "استيراد ملف البصمة"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByRole("button", { name: "تقرير الحضور" })).toBeTruthy();
    fireEvent.click(table.getByRole("button", { name: "كريم سيد" }));
    const read = within(await screen.findByRole("dialog", { name: "كريم سيد" }));
    expect(text(read.getByText(/الاثنين، 30 نوفمبر 2026/))).toBe("الاثنين، 30 نوفمبر 2026، المعادي");
    expect(read.getByText(perms.length > 1 ? "مرتبات نوفمبر اعتمدت، فاليوم ده للقراية بس." : "مرتبات نوفمبر اعتمدت، فاليوم ده للقراية بس. لو فيه غلط، كلّم اللي بيعمل المرتبات.")).toBeTruthy();
    expect(read.queryByRole("button", { name: "حفظ" })).toBeNull();
    cleanup();
  }
});

it("says who can put people on a branch that has nobody", async () => {
  shop = { ...shop, places: [{ ...HERE, name: "الشيخ زايد" }, { ...THERE, mine: false, seen: false }], people: [] };
  show();
  expect(await screen.findByText("مفيش موظفين على فرع الشيخ زايد لسه")).toBeTruthy();
  expect(screen.getByText("الفرع بيتحدد من صفحة كل موظف. اطلبها من صاحب المحل أو اللي معاه «كل الفروع».")).toBeTruthy();
  for (const name of ["تسجيل يوم", "استيراد ملف البصمة"]) expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.queryByLabelText("الفرع")).toBeNull(); // there is one
});

it("counts the days a file has of others, apart from what is wrong with it", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "استيراد ملف البصمة" }));
  asked.postForm.mockImplementation(async (to: string) => ({ saved: !to.includes("check=true"), added: 42, updated: 0, skipped: 9, total: 51, errors: [], kept: [], not_yours: ["6 أيام لـ3 موظفين مش في فروعك.", "3 أيام ليك إنت: خلّي حد تاني يستورد الملف عشان تدخل."] }));
  fireEvent.change(screen.getByLabelText("ملف الحضور"), { target: { files: [new File(["x"], "log.xlsx")] } });
  expect(await screen.findByText("أيام اتضافت: 42، واتسابت: 9.")).toBeTruthy();
  expect(within(screen.getByRole("status")).getAllByRole("listitem").map(text)).toEqual(["6 أيام لـ3 موظفين مش في فروعك.", "3 أيام ليك إنت: خلّي حد تاني يستورد الملف عشان تدخل."]);
  expect(asked.postForm).toHaveBeenCalledTimes(2); // nothing to see first
});

it("is all in English for an English reader", async () => {
  useI18nStore.setState({ locale: "en" }); document.documentElement.lang = "en";
  shop = { ...shop, places: [{ ...HERE, name: "Maadi" }, { ...THERE, name: "Dokki" }], people: [person("e1", "Karim", { position: "Fitter" })],
    days: [day("1", "Karim", { branch: "Maadi", own: true })] };
  show();
  await screen.findByRole("table");
  expect(screen.getByText(/Maadi.* and .*Dokki/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Record a day" }));
  fireEvent.click(screen.getByRole("combobox", { name: "Employee", expanded: false }));
  expect(text(within(screen.getByRole("listbox", { name: "Employee" })).getByRole("option"))).toBe("KarimFitter · No shift");
  expect(arabicShown()).toEqual(["المسائية (14:00–22:00)"]); // the shop's own word
});

const EMPLOYEE = { emp_code: "101", position: null, monthly_salary: "5000", shift_schedule: null, shift_id: null, hire_date: null, left_on: null, is_active: true, user_id: null, drawer_from: null, ignore_lateness: false, max_lateness_before_overtime_cancellation: null };

it("asks for an employee's branch, and from which day when they move", async () => {
  me.perms = ["attendance", "payroll"]; me.everywhere = true;
  shop.employees = { total: 2, without_branch: 1, items: [{ ...EMPLOYEE, id: "e1", name: "كريم سيد", branch_id: "w1", branch_name: "المعادي", branch_from: null, branch_before: null },
    { ...EMPLOYEE, id: "e4", name: "مصطفى", branch_id: null, branch_name: null, branch_from: null, branch_before: null }] };
  show();
  expect(await screen.findByText(/^موظف واحد من غير فرع، فمديرين الفروع مش شايفين حضوره\./)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "تعديل مصطفى" }));
  let form = within(await screen.findByRole("dialog"));
  expect(await form.findByText("لحد ما تختاره، حضوره مايشوفوش غير اللي معاه «كل الفروع».")).toBeTruthy();
  fireEvent.change(form.getByLabelText("الفرع"), { target: { value: "w2" } });
  expect(form.queryByLabelText("من يوم")).toBeNull(); // nobody had their days before
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(asked.put).toHaveBeenCalledWith("/hr/employees/e4", expect.objectContaining({ branch_id: "w2" })));
  expect(asked.put.mock.calls[0][1]).not.toHaveProperty("branch_from");

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "تعديل كريم سيد" }));
  form = within(await screen.findByRole("dialog"));
  await form.findByLabelText("الفرع");
  fireEvent.change(form.getByLabelText("الراتب الشهري (ج.م)", { exact: false }), { target: { value: "6000" } });
  fireEvent.change(form.getByLabelText("الفرع"), { target: { value: "w2" } });
  expect(form.getByLabelText("من يوم")).toBeTruthy();
  expect(text(form.getByText(/^أيامه قبل/))).toMatch(/^أيامه قبل \d+ \S+ بتفضل عند المعادي\.$/);
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(asked.put).toHaveBeenCalledWith("/hr/employees/e1", expect.objectContaining({ branch_id: "w2", branch_from: today(), monthly_salary: "6000.00" })));
  // The line opens the ones it counts.
  fireEvent.click(await screen.findByRole("button", { name: "شوفه" }));
  await waitFor(() => expect(asked.get).toHaveBeenCalledWith("/hr/employees", expect.objectContaining({ no_branch: "true" })));
});

it("asks nothing about a branch in a shop of one, and sends nothing of it", async () => {
  me.perms = ["attendance", "payroll"]; me.everywhere = true; shop.branches = [];
  shop.employees = { total: 1, without_branch: 0, items: [{ ...EMPLOYEE, id: "e1", name: "كريم سيد", branch_id: null, branch_name: null, branch_from: null, branch_before: null }] };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "تعديل كريم سيد" }));
  const form = within(await screen.findByRole("dialog"));
  await waitFor(() => expect(form.getByLabelText<HTMLSelectElement>("حساب دخوله على البرنامج").disabled).toBe(false));
  expect(form.queryByLabelText("الفرع")).toBeNull();
  expect(screen.queryByText(/من غير فرع/)).toBeNull();
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(asked.put).toHaveBeenCalled());
  expect(asked.put.mock.calls[0][1]).not.toHaveProperty("branch_id");
});
