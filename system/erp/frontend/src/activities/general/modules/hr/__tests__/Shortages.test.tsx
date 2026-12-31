// @vitest-environment jsdom
// The shortages of the month's shifts on the payroll page: nothing is deducted unless someone presses it, and what isn't decided
// is said before the approval. It used to come off the pay at the closing, and nobody was asked.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import type { Shortage } from "../components/Shortages";
import { EmployeesTab } from "../components/EmployeesTab";
import { describe } from "../log";
import PayrollPage from "../PayrollPage";

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const line = (id: string, more: Partial<Shortage> = {}): Shortage => ({ shift_id: id, employee_id: "e1", name: "منى علي", on: "2026-11-07", at: null, branch: null, amount: "50.00", state: "undecided",
  deducted: "0", back: "0", taken_in: null, was: null, added: false, uncovered: "0", others: "0", carried: "0", left_of: null, decided_by: null, decided_on: null, own: false, named: false, held: null, ...more });
const BY = { decided_by: "أحمد النور", decided_on: "2026-11-29T10:00:00Z" };
let shortages: Shortage[] = [], status = "draft", nothing: string[] = [];
const EMPLOYEE = { id: "e1", emp_code: null, name: "كريم سيد", position: "فني صيانة", monthly_salary: "4000", shift_schedule: null, shift_id: null, hire_date: null, left_on: null, is_active: true,
  user_id: null as string | null, drawer_from: null as string | null, ignore_lateness: false, max_lateness_before_overtime_cancellation: null };
const ACCOUNTS = { counts_from: "2026-11-01", items: [{ id: "u1", name: "كريم سيد", username: "karim", active: true, employee_id: null }, { id: "u2", name: "منى", username: "mona", active: true, employee_id: "e2" }] };
let employee = EMPLOYEE;

const served = async (path: string): Promise<unknown> => path === "/hr/payroll/period" ? { id: "p", month: "2026-11", status, basis: "full", asks: [], attendance_days: 0, changed: [], changed_rules: [], earlier_records: [], leavers: [], shortages, paid_nothing: nothing }
  : path === "/hr/payroll" ? [{ id: "1", employee_id: "e1", emp_name: "منى علي", position: null, net_salary: "4000", base_salary: "4000", without_attendance: { days: 30, of: 30 } }]
  : path === "/hr/employees" ? { items: [employee], total: 1, page: 1, page_size: 50 } : path === "/hr/employees/accounts" ? ACCOUNTS
  : path === "/hr/settings" ? { default_shift_start_hour: null } : [];
const send = vi.fn(async (_path: string, _body?: unknown): Promise<unknown> => ({}));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string) => served(p), put: (p: string, b: unknown) => send(p, b), post: (p: string, b: unknown) => send(p, b) } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: { is_manager: true } }) }));

const show = (page = <PayrollPage />, at = "/hr/payroll") => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter initialEntries={[at]}>{page}</MemoryRouter></ToastProvider>
  </QueryClientProvider>);
const plain = (el: Element) => el.textContent!.replace(/[\u2066-\u2069]/g, "");
const box = async (name = "عجز الورديات") => screen.findByRole("region", { name });
const month = (name = "الشهر") => fireEvent.change(screen.getByLabelText(name), { target: { value: "2026-11" } });

beforeEach(() => { shortages = []; nothing = []; status = "draft"; employee = EMPLOYEE; send.mockResolvedValue({}); });
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = ""; });

it("lists what waits and what was decided, and says nothing where nothing is short", async () => {
  show(); month();
  await screen.findByRole("button", { name: /تقديم للمراجعة/ });
  expect(screen.queryByRole("region", { name: "عجز الورديات" })).toBeNull();
  cleanup();
  shortages = [line("s1"), line("s2", { on: "2026-11-10", at: "16:00", branch: "فرع المعادي", amount: "35.00" }), line("s3", { amount: "120.00", state: "deducted", deducted: "70.00", ...BY }),
    line("s4", { state: "deducted", deducted: "50.00", ...BY }), line("s5", { state: "kept", ...BY })];
  show(); month();
  const rows = within(await box()).getAllByRole("listitem").map(plain);
  expect(plain(await box())).toContain("عجز الورديات، ورديتين بـ 85.00 ج.م مستنيين قرارك");
  expect(rows[0]).toBe("منى عليعجز وردية السبت 7 نوفمبر: 50.00 ج.ماخصمهماتخصمهوش");
  expect(rows[1]).toContain("عجز وردية الثلاثاء 10 نوفمبر، 4:00 م، فرع المعادي: 35.00 ج.م");
  expect(rows[2]).toContain("هيتخصم منه 70.00 ج.م، والباقي 50.00 ج.م مش هيتخصم. قرار أحمد النور، ");
  expect(rows[3]).toContain("هيتخصم كله. قرار أحمد النور");
  expect(rows[4]).toMatch(/مش هيتخصم\. قرار أحمد النور.*غيّر$/);
});

it("deducts part of it, never more than it, and none at a press", async () => {
  shortages = [line("s1")];
  show(); month();
  fireEvent.click(await screen.findByRole("button", { name: "اخصم عجز وردية السبت 7 نوفمبر، منى علي" }));
  const dialog = within(await screen.findByRole("dialog", { name: "عجز وردية السبت 7 نوفمبر" }));
  const amount = dialog.getByLabelText<HTMLInputElement>(/هيتخصم من مرتب نوفمبر/), save = () => dialog.getAllByRole("button").find((b) => (b as HTMLButtonElement).type === "submit") as HTMLButtonElement;
  expect(amount.value).toBe("50.00");
  for (const wrong of ["51", "0", "", "كتير"]) {
    fireEvent.change(amount, { target: { value: wrong } });
    expect(save().disabled).toBe(true);
  }
  fireEvent.change(amount, { target: { value: "30" } });
  expect(dialog.getByRole("status").textContent).toBe("الباقي 20.00 ج.م مش هيتخصم.");
  send.mockRejectedValueOnce(new ApiError(409, "العجز ده اتغيّر. حدّث الصفحة وشوفه تاني."));
  fireEvent.click(dialog.getByRole("button", { name: "اخصم 30.00 ج.م" }));
  await dialog.findByText(/العجز ده اتغيّر/);
  fireEvent.click(dialog.getByRole("button", { name: "اخصم 30.00 ج.م" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(send).toHaveBeenLastCalledWith("/hr/payroll/period/shortages/s1?month=2026-11", { amount: "30.00", shortage: "50.00" });

  fireEvent.click(await screen.findByRole("button", { name: "ماتخصمش عجز وردية السبت 7 نوفمبر، منى علي" }));
  await waitFor(() => expect(send).toHaveBeenLastCalledWith("/hr/payroll/period/shortages/s1?month=2026-11", { amount: "0", shortage: "50.00" }));
});

it("changes a decision from what it was", async () => {
  shortages = [line("s1", { amount: "120.00", state: "deducted", deducted: "70.00", ...BY })];
  show(); month();
  fireEvent.click(await screen.findByRole("button", { name: /^غيّر قرار/ }));
  fireEvent.click(await screen.findByRole("button", { name: /^اخصم عجز/ }));
  expect(within(await screen.findByRole("dialog")).getByLabelText<HTMLInputElement>(/هيتخصم من مرتب/).value).toBe("70.00");
});

it("says why it asks again, what goes back, and that one's own is someone else's to decide", async () => {
  shortages = [line("s1", { was: { amount: "20.00", deducted: "20.00" } }), line("s2", { amount: "10.00", was: { amount: "120.00", deducted: "70.00" } }), line("s3", { added: true }),
    line("s4", { state: "back", amount: "20.00", deducted: "50.00", back: "30.00", taken_in: "2026-10" }), line("s5", { own: true })];
  show(); month();
  const rows = within(await box()).getAllByRole("listitem"), said = rows.map(plain);
  expect(said[0]).toContain("كان 20.00 ج.م واتقرر يتخصم، وبعدين وصلت فاتورة كاش اتباعت قبل القفل. قرّر فيه تاني.");
  expect(said[1]).toContain("كان 120.00 ج.م واتقرر يتخصم منه 70.00 ج.م، وبعدين دفعة من الوردية طلعت ما اتاخدتش. قرّر فيه تاني.");
  expect(said[2]).toContain("ده اللي زاد على عجزها بعد ما مرتباتها اتعتمدت");
  expect(said[3]).toContain("اتخصم 50.00 ج.م في أكتوبر، وبعدين دفعة من الوردية طلعت ما اتاخدتش. راجع له 30.00 ج.م مع مرتب نوفمبر.");
  expect(said[4]).toContain("ده عجزك إنت، فحد تاني اللي يقرر فيه.");
  expect(plain(await box())).toContain("3 ورديات بـ 110.00 ج.م مستنيين قرارك"); // his own isn't his to decide
  expect(rows.map((r) => within(r).queryAllByRole("button").length)).toEqual([2, 2, 2, 0, 0]);
});

const HELD = { names: [{ name: "أحمد سمير", amount: "1000" }], within: true, new: false };
it("says whose name some of it was in, whole, and leaves it to the owner when that is who asks", async () => {
  shortages = [line("s1", { amount: "1200.00", held: HELD }), line("s2", { amount: "1000.00", held: HELD, named: true }),
    line("s3", { amount: "1020.00", held: { ...HELD, new: true }, was: { amount: "20.00", deducted: "20.00" } }),
    line("s4", { amount: "1000.00", held: { ...HELD, new: true }, added: true }), line("s5", { amount: "300.00", held: { ...HELD, within: false }, left_of: { month: "2026-10", amount: "300.00" } }),
    line("s6", { amount: "1000.00", held: HELD, named: true, state: "kept", ...BY })];
  show(); month();
  const rows = within(await box()).getAllByRole("listitem"), said = rows.map(plain);
  expect(plain(await box())).toContain("4 ورديات بـ 3,520.00 ج.م مستنيين قرارك");
  expect(said[0]).toBe("منى عليعجز وردية السبت 7 نوفمبر: 1,200.00 ج.ممنه 1,000.00 اتكتبت مع أحمد سمير، والرد كان «ما استلمتهاش».اخصمهماتخصمهوش");
  expect([...rows[0]!.querySelectorAll(".inline-block")].map(plain)).toEqual(["1,000.00", "أحمد سمير،", "«ما استلمتهاش»."]);
  expect(said[1]).toMatch(/«ما استلمتهاش»\.جزء من فلوس الوردية دي كان مكتوب معاك، فصاحب المحل هو اللي يقرر في عجزها\.$/);
  expect(said[2]).toContain("كان 20.00 ج.م واتقرر يتخصم، وبعدين اتغيّر. قرّر فيه تاني.منه 1,000.00 اتكتبت");
  expect(said[3]).toContain("ده اللي زاد على عجزها بعد ما مرتباتها اتعتمدت.منه 1,000.00 اتكتبت");
  expect(said[4]).toContain("مرتب أكتوبر ما كفّاش المبلغ ده.1,000.00 من فلوس الوردية اتكتبت مع أحمد سمير، والرد كان «ما استلمتهاش».");
  for (const n of [1, 5]) expect(within(rows[n]!).queryAllByRole("button")).toEqual([]);
});

it("says it in English, and in the log beside the decision", async () => {
  useI18nStore.setState({ locale: "en" });
  shortages = [line("s1", { name: "Mona", amount: "1000.00", held: { ...HELD, names: [{ name: "Ahmed Samir", amount: "1000" }] }, named: true })];
  show(); month("Month");
  expect(plain((await within(await box("Shift shortages")).findAllByRole("listitem"))[0]!)).toContain(
    "1,000.00 of it was written as with Ahmed Samir, who answered “I didn't receive it”.Part of this shift's cash was written as with you, so the owner decides about its shortage.");
  const log = (L: (ar: string, en: string) => string, cur: string) => describe({ held: HELD, deducted: "0", shortage: "1200" }, L, cur).replace(/[\u2066-\u2069]/g, "");
  expect(log((ar) => ar, "ج.م")).toBe("اتخصم: 0.00 ج.م · العجز: 1,200.00 ج.م · منه 1,000.00 اتكتبت مع أحمد سمير، والرد كان «ما استلمتهاش»");
  expect(log((_, en) => en, "EGP")).toContain("1,000.00 of it was written as with أحمد سمير, who answered “I didn't receive it”");
});

it("says what the salary doesn't cover, and in the next month what it didn't", async () => {
  shortages = [line("s1", { amount: "3550.00", state: "deducted", deducted: "3500.00", uncovered: "500.00", ...BY }), line("s2", { amount: "200.00", state: "deducted", deducted: "200.00", uncovered: "200.00", others: "150.00", carried: "500.00", ...BY }),
    line("s3", { added: true, amount: "500.00", left_of: { month: "2026-10", amount: "500.00" } }), line("s4", { added: true, amount: "700.00", left_of: { month: "2026-10", amount: "500.00" } })];
  show(); month();
  const said = within(await box()).getAllByRole("listitem").map(plain);
  expect(said[0]).toContain("مرتب نوفمبر مش هيكفّي: هيتخصم 3,000.00 ج.م، وهتلاقي الباقي 500.00 ج.م مع ديسمبر. و50.00 ج.م مش هيتخصم خالص. قرار أحمد النور، ");
  expect(said[1]).toContain("مرتب نوفمبر مش هيكفّي، فمش هيتخصم منه حاجة، وهتلاقي 200.00 ج.م مع ديسمبر. الخصومات التانية، 150.00 ج.م، بتتاخد الأول. السلف بتتاخد بعده، فـ 500.00 ج.م منها هتترحّل لديسمبر. قرار أحمد النور، ");
  expect(said[2]).toContain("مرتب أكتوبر ما كفّاش المبلغ ده.");
  expect(said[3]).toContain("مرتب أكتوبر ما كفّاش 500.00 ج.م منه، والباقي زاد بعدها: وصلت فاتورة كاش اتباعت قبل القفل.");
});

it("before the approval, says what isn't decided and leads to it", async () => {
  status = "review";
  shortages = [line("s1"), line("s2", { amount: "35.00" }), line("s3", { state: "kept", ...BY })];
  show(); month();
  const link = await screen.findByRole("button", { name: "عجز ورديتين لسه من غير قرار" });
  expect(plain(link.parentElement!)).toBe("عجز ورديتين لسه من غير قرار، بـ 85.00 ج.م. مش هيتخصم مع نوفمبر، وهتلاقيه مع ديسمبر.");
  fireEvent.click(link);
  expect(document.activeElement).toBe(await box());
  cleanup();
  shortages = [line("s3", { state: "kept", ...BY })];
  show(); month();
  await screen.findByRole("button", { name: "اعتماد" });
  expect(screen.queryByText(/لسه من غير قرار/)).toBeNull();
});

it("before the approval, names who gets nothing because of them, and goes on", async () => {
  status = "review";
  nothing = ["منى علي", "كريم سعد"];
  show(); month();
  await screen.findByRole("button", { name: "اعتماد" });
  expect(screen.getAllByRole("status").map(plain)).toContain("منى علي، كريم سعد: مفيش حاجة هتتقبض في نوفمبر بسبب عجز الورديات.");
  fireEvent.click(screen.getByRole("button", { name: "اعتماد" }));
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/payroll/period/approve?month=2026-11", undefined));
  cleanup();
  nothing = [];
  show(); month();
  await screen.findByRole("button", { name: "اعتماد" });
  expect(screen.queryByText(/مفيش حاجة هتتقبض/)).toBeNull();
});

it("is all said in English", async () => {
  useI18nStore.setState({ locale: "en" });
  document.documentElement.lang = "en";
  status = "review";
  shortages = [line("s1", { name: "Mona" }), line("s2", { name: "Mona", at: "16:00", was: { amount: "20.00", deducted: "0" } }), line("s3", { name: "Mona", state: "deducted", amount: "120.00", deducted: "70.00", decided_by: "Ahmed", decided_on: BY.decided_on }),
    line("s4", { name: "Mona", state: "back", deducted: "70.00", back: "20.00", taken_in: "2026-10" }),
    line("s5", { name: "Mona", amount: "3500.00", state: "deducted", deducted: "3500.00", uncovered: "500.00", others: "150.00", carried: "500.00", decided_by: "Ahmed", decided_on: BY.decided_on })];
  show(); month("Month");
  const rows = within(await box("Shift shortages")).getAllByRole("listitem").map(plain);
  expect(rows[0]).toBe("MonaShortage, shift of Sat 7 Nov: 50.00 EGPDeductDon't deduct");
  expect(rows[1]).toContain("It was 20.00 EGP and set not to be deducted, then a cash sale made before the closing arrived. Decide again.");
  expect(rows[2]).toContain("70.00 EGP will be deducted, the other 50.00 EGP won't. Decided by Ahmed, 29 Nov 2026.");
  expect(rows[3]).toContain("20.00 EGP goes back to them with November's salary.");
  expect(rows[4]).toContain("November's salary won't cover it: 3,000.00 EGP will be deducted, and you'll find the other 500.00 EGP in December. The other deductions, 150.00 EGP, are taken first. Advances are taken after it, so 500.00 EGP of them carries over to December. Decided by Ahmed, 29 Nov 2026.");
  expect(plain(screen.getByRole("button", { name: "2 shift shortages are still undecided" }).parentElement!)).toBe("2 shift shortages are still undecided, 100.00 EGP. They won't be deducted in November, and you'll find them in December.");
  expect([...document.querySelectorAll("section *")].filter((el) => /[\u0600-\u06FF]/.test(el.textContent!))).toEqual([]);
});

it("an account of the same name is suggested, and a person says it is theirs", async () => {
  show(<EmployeesTab />, "/hr?tab=employees&employee=e1&at=account");
  const account = await screen.findByLabelText<HTMLSelectElement>("حساب دخوله على البرنامج");
  await screen.findByText("فيه حساب بنفس الاسم: كريم سيد (karim). ده حسابه؟");
  expect(account.value).toBe("");
  expect(screen.getByRole<HTMLOptionElement>("option", { name: /منى \(mona\) · متسجّل لموظف تاني/ }).disabled).toBe(true);
  expect(screen.getByText("لو درج ورديته طلع ناقص، من شهر نوفمبر، هتشوفه وإنت بتعمل المرتبات وتقرر. مفيش حاجة بتتخصم لوحدها.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "أيوه، ده حسابه" }));
  expect(account.value).toBe("u1");
  expect(screen.queryByText(/فيه حساب بنفس الاسم/)).toBeNull();
  fireEvent.click(document.querySelector<HTMLButtonElement>("[role=dialog] form button[type=submit]")!);
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/employees/e1", expect.objectContaining({ user_id: "u1" })));
});

it("says from which month one linked before counts", async () => {
  employee = { ...EMPLOYEE, user_id: "u1", drawer_from: "2026-08-01" };
  show(<EmployeesTab />, "/hr?tab=employees&employee=e1");
  expect(await screen.findByText(/من شهر أغسطس/)).toBeTruthy();
});
