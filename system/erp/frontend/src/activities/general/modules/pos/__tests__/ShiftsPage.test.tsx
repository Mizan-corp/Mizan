// @vitest-environment jsdom
// The shifts screen of a new shop: opening the drawer leads to the till, in the reader's language.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { id: "u1", full_name: "Hana Aly", is_manager: false }, tenant: null, perms: ["pos", "shifts"] }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ ...auth, can: (p: string) => p.split("|").some((one) => auth.perms.includes(one)) });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});

import ShiftsPage from "../screens/ShiftsPage";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";

const SHIFT = {
  id: "s1", cashier_id: "u1", cashier_name: "Hana Aly", warehouse_id: "a", status: "open", initial_amount: "200", closing_balance: null,
  expected_balance: null, difference: null, next_day_drawer: null, deposit_amount: null, notes: null, started_at: "2026-12-28T09:00:00Z", closed_at: null,
};
const SUMMARY = {
  shift_id: "s1", initial_amount: "200", sales_total: "0", returns_total: "0", expenses_total: "0", deposits_total: "0", withdrawals_total: "0",
  revenue_delivery_total: "0", expected_balance: "200", wallet_total: null, closing_balance: null, variance: null, transaction_count: 0, payment_breakdown: [],
};
/** A shift that took money before there was a bill, gave some back, and corrected one that was typed wrong. */
const HELD = {
  held_taken_total: "500", held_back_total: "100",
  held_breakdown: [{ method: "cash", wallet_name: null, taken: "300", back: "100" }, { method: "wallet", wallet_name: "Vodafone Cash", taken: "200", back: "0" }],
  held_lines: [
    { kind: "corrected", method: "cash", wallet_name: null, amount: "3000", label: "Repair MNT-0007", reason: "One zero too many", name: "Mona Ali", at: "2026-12-28T10:00:00Z" },
    { kind: "taken", method: "cash", wallet_name: null, amount: "300", label: "Repair MNT-0007", reason: null, name: "Mona Ali", at: "2026-12-28T10:01:00Z" },
    { kind: "back", method: "cash", wallet_name: null, amount: "100", label: "Repair MNT-0007", reason: "Cheaper part", name: "Mona Ali", at: "2026-12-28T11:00:00Z" },
  ],
  payment_breakdown: [{ method: "held", wallet_name: null, count: 1, total: "200" }],
};
/** A shift some of whose money went into a safe and a bank account somebody named. */
const NAMED = {
  payment_breakdown: [{ method: "cash", wallet_name: null, safe_name: null, count: 2, total: "90" }, { method: "cash", wallet_name: null, safe_name: "Office safe", count: 1, total: "30" },
    { method: "card", wallet_name: null, safe_name: "CIB", count: 1, total: "50" }],
  elsewhere: [{ method: "cash", wallet_name: null, safe_name: "Office safe", amount: "30" }, { method: "card", wallet_name: null, safe_name: "CIB", amount: "50" }], elsewhere_total: "80",
};
const row = (id: string, type: string, held: string | null) => ({
  id, type, amount: "300", ref_id: null, note: "Repair MNT-0007", category_id: null, payment_method: "cash", wallet_id: null,
  created_at: "2026-12-28T10:01:00Z", cancelled_at: null, held_payment_id: held,
});
/** A shift with something in every box. */
const EVERY = {
  sales_total: "440", held_cash: "250", deposits_total: "25", returns_total: "90", expenses_total: "40", withdrawals_total: "15",
  revenue_delivery_total: "300", initial_amount: "1000", expected_balance: "1270",
};
/** The boxes as they are read, each figure with its sign; the last is the cash expected. */
const boxes = (root: HTMLElement) => [...within(root).getByText(/^(العهدة الافتتاحية|Opening cash)$/).closest("div")!.parentElement!.children].map((box) => {
  const [name, figure] = [...box.querySelectorAll("p")].map((p) => p.textContent!);
  return [name, Number(figure.replace(/[^\d.−]/g, "").replace("−", "-").match(/-?\d+\.\d\d/)![0])] as const;
});
let summary: object;
let rows: object[];
let branches: { id: string; name: string; mine: boolean }[];
let shift: typeof SHIFT | null;
const NOTHING = { amount: null as string | null, cashier_name: null as string | null, closed_at: null as string | null };
let left = NOTHING;

async function mount(locale: "ar" | "en", state?: object) {
  await useI18nStore.getState().setLocale(locale);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[{ pathname: "/c/shop/shifts", state }]}><ToastProvider><ShiftsPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
}

describe("the shifts screen", () => {
  beforeEach(() => {
    localStorage.clear();
    auth.perms = ["pos", "shifts"];
    branches = [{ id: "a", name: "Main shop", mine: true }];
    shift = null;
    left = NOTHING;
    summary = SUMMARY;
    rows = [];
    api.get.mockReset();
    api.get.mockImplementation(async (path: string) => {
      if (path === "/stock/warehouses") return branches;
      if (path === "/shifts/current") return shift;
      if (path === "/shifts/last-drawer") return left;
      if (path.endsWith("/summary")) return summary;
      if (path.endsWith("/transactions")) return rows;
      return [];
    });
    api.post.mockReset();
    api.post.mockImplementation(async () => { shift = SHIFT; return SHIFT; });
  });
  afterEach(cleanup);

  it("goes on to the till once the shift is open", async () => {
    await mount("ar");
    const amount = await screen.findByLabelText("العهدة الافتتاحية (ج.م)");
    expect(screen.queryByRole("link", { name: "ابدأ البيع" })).toBeNull();
    fireEvent.change(amount, { target: { value: "200" } });
    fireEvent.click(screen.getByRole("button", { name: "فتح الوردية" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/open", { warehouse_id: "a", initial_amount: "200" }));
    expect((await screen.findByRole("link", { name: "ابدأ البيع" })).getAttribute("href")).toMatch(/\/pos$/);
  });

  it("opens the drawer somebody came to count, and names its branch when the page is about another", async () => {
    auth.user.is_manager = true;
    branches = [{ id: "a", name: "Main shop", mine: true }, { id: "b", name: "Maadi", mine: true }];
    const viewShift = { ...SHIFT, id: "s9", cashier_name: "Sara", warehouse_id: "b", status: "closed", expected_balance: "2509.50", closed_at: "2026-12-29T09:00:00Z" };
    summary = { ...SUMMARY, shift_id: "s9", expected_balance: "2509.50" };
    await mount("en", { viewShift });
    const opened = await screen.findByRole("dialog", { name: /Sara/ });
    expect(await within(opened).findByText("Maadi")).toBeTruthy();
    fireEvent.change(await within(opened).findByLabelText("Cash counted"), { target: { value: "2500" } });
    fireEvent.click(within(opened).getByRole("button", { name: "Record the count" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/s9/count", { closing_balance: "2500" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    auth.user.is_manager = false;
  });

  it("opens with what the last shift left, says whose it was, and keeps what is typed instead", async () => {
    left = { amount: "419.50", cashier_name: "سارة", closed_at: "2026-12-28T20:00:00Z" };
    await mount("ar");
    const amount = await screen.findByLabelText<HTMLInputElement>("العهدة الافتتاحية (ج.م)");
    await waitFor(() => expect(amount.value).toBe("419.50"));
    expect(document.activeElement).toBe(amount);
    expect([amount.selectionStart, amount.selectionEnd]).toEqual([0, 6]); // typing replaces it
    expect(screen.getByText(/^وردية سارة اللي اتقفلت .* سابت 419\.50 ج\.م في الدرج/)).toBeTruthy();
    expect(document.getElementById(amount.getAttribute("aria-describedby")!)!.textContent).toMatch(/^وردية سارة/);
    expect(screen.queryByText(/اتركها 0/)).toBeNull();
    fireEvent.change(amount, { target: { value: "400" } });
    fireEvent.click(screen.getByRole("button", { name: "فتح الوردية" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/open", { warehouse_id: "a", initial_amount: "400" }));
  });

  it("sends what was left as it is, in English too", async () => {
    left = { amount: "419.50", cashier_name: "Sara", closed_at: "2026-12-28T20:00:00Z" };
    await mount("en");
    await screen.findByText(/^Sara’s shift, closed .*, left 419\.50 .* in the drawer/);
    fireEvent.click(screen.getByRole("button", { name: "Open the shift" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/open", { warehouse_id: "a", initial_amount: "419.5" }));
  });

  it("starts at 0 and says nothing after a shift nobody counted", async () => {
    await mount("ar");
    const amount = await screen.findByLabelText<HTMLInputElement>("العهدة الافتتاحية (ج.م)");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/shifts/last-drawer", { warehouse_id: "a" }));
    expect(amount.value).toBe("0");
    expect(screen.queryByText(/سابت/)).toBeNull();
    expect(screen.getByText(/اتركها 0/)).toBeTruthy();
  });

  it("offers the till only to who may sell", async () => {
    shift = SHIFT;
    auth.perms = ["shifts"];
    await mount("ar");
    await screen.findByText("وردية مفتوحة");
    expect(screen.queryByRole("link", { name: "ابدأ البيع" })).toBeNull();
  });

  it("takes money in as the shop's own unless it is said to be income", async () => {
    shift = SHIFT;
    await mount("en");
    fireEvent.change(await screen.findByLabelText("Type"), { target: { value: "deposit" } });
    const add = async (amount: string) => {
      api.post.mockClear();
      fireEvent.change(screen.getByLabelText("Amount"), { target: { value: amount } });
      fireEvent.click(screen.getByRole("button", { name: "Add" }));
      await waitFor(() => expect(api.post).toHaveBeenCalledOnce());
      const body = api.post.mock.calls[0][1];
      await waitFor(() => expect((screen.getByLabelText("Amount") as HTMLInputElement).value).toBe(""));
      return body;
    };
    const source = () => screen.getByLabelText("This money is") as HTMLSelectElement;
    expect(source().selectedOptions[0].text).toBe("The shop's own (change, the owner)");
    expect(await add("25000")).toMatchObject({ type: "deposit", amount: "25000", category_id: null });
    fireEvent.change(source(), { target: { value: "income" } });
    expect(await add("50")).toMatchObject({ type: "deposit", category_id: null, income: true });
    expect(source().value).toBe("");  // the next one is the shop's own again
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "withdrawal" } });
    expect(screen.getByText(/A withdrawal doesn't lower the profit/)).toBeTruthy();
    expect(screen.queryByLabelText("This money is")).toBeNull();
    expect(await add("40")).not.toHaveProperty("income");
  });

  it("keeps the dialog open to say why a movement isn't cancelled and what to enter instead", async () => {
    const refused = "الحركة دي من شهر 2026-11، وهو مغلق، فمش هتتلغي. سجّل عكسها النهارده في الدرج: «إيداع» بمبلغ 20.00 ج.م، إيراد من غير البيع.";
    const row = (id: string, amount: string) => ({ id, type: "expense", amount, ref_id: null, note: null, category_id: null, payment_method: "cash",
      cancelled_at: null, created_at: "2026-11-30T09:00:00Z" });
    shift = SHIFT;
    auth.perms = ["shifts", "supervise"];
    const get = api.get.getMockImplementation()!;
    api.get.mockImplementation(async (path: string) => path === "/shifts/s1/transactions" ? [row("t1", "20"), row("t2", "35")] : get(path));
    api.del.mockRejectedValue(new Error(refused));
    await mount("ar");
    const [first, second] = await screen.findAllByRole("button", { name: /^إلغاء الحركة/ }, { timeout: 10000 });
    fireEvent.click(first);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: "إلغاء" })).toBeNull(); // beside «إلغاء الحركة» it would read as the same act
    expect(within(dialog).getByRole("button", { name: "رجوع" })).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء الحركة" }));
    await within(dialog).findByText(refused);
    expect(within(dialog).queryByRole("button", { name: "إلغاء الحركة" })).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "رجوع" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(second);
    const other = await screen.findByRole("dialog");
    expect(within(other).queryByText(refused)).toBeNull();
    expect(within(other).getByRole("button", { name: "إلغاء الحركة" })).toBeTruthy();
  });

  it("leaves choosing the branch to the top bar", async () => {
    branches = [...branches, { id: "b", name: "Maadi", mine: true }];
    await mount("ar");
    await screen.findByRole("button", { name: "فتح الوردية" });
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("gives who may only open and close his own shift just that, and asks for nothing he may not read", async () => {
    auth.perms = ["repairs:manage", "shifts:own"];
    await mount("ar");
    fireEvent.click(await screen.findByRole("button", { name: "فتح الوردية" }));
    await screen.findByText("وردية مفتوحة");
    await screen.findByText("النقدية المتوقعة في الدرج");
    for (const name of ["توريد إلى خزنة", "تسليم العهدة", "إضافة", "ابدأ البيع"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByRole("button", { name: "تقرير الوردية" })).toBeTruthy();
    const asked = api.get.mock.calls.map(([path]) => path);
    expect(asked).not.toContain("/wallets");
    expect(asked).not.toContain("/financial-categories");
    fireEvent.click(screen.getByRole("button", { name: "إغلاق الوردية" }));
    await screen.findByLabelText("النقدية المعدودة في الدرج *");
  });

  it("says what was taken before a bill, by method, with each payment and its reason", async () => {
    shift = SHIFT;
    summary = { ...SUMMARY, ...HELD };
    await mount("ar");
    const box = within(await screen.findByRole("region", { name: "فلوس قبل الفاتورة" }));
    expect(box.getByText("كاش").parentElement!.textContent).toContain("300.00");
    expect(box.getByText("اترجع: كاش").parentElement!.textContent).toContain("100.00");
    expect(box.getByText("Vodafone Cash").parentElement!.textContent).toContain("200.00");
    expect(box.queryByText("اترجع: Vodafone Cash")).toBeNull();
    fireEvent.click(box.getByText("كل دفعة وسببها (3)"));
    for (const words of ["Cheaper part", "One zero too many", "اتصحّحت"]) expect(box.getByText(new RegExp(words))).toBeTruthy();
    expect(screen.getByText("مدفوع قبل كده")).toBeTruthy();
  });

  it.each([["ar", "عند الاستلام، لسه ما اتحصّلش"], ["en", "On delivery, not collected yet"]] as const)("names what is still to be collected beside the cash (%s)", async (lang, words) => {
    shift = SHIFT;
    summary = { ...SUMMARY, payment_breakdown: [{ method: "cash", wallet_name: null, count: 1, total: "30.00" }, { method: "cod", wallet_name: null, count: 1, total: "70.00" }] };
    await mount(lang);
    expect((await screen.findByText(words, { exact: false })).closest("li")!.textContent).toContain("70.00");
  });

  it.each([["ar", "كاش قبل الفاتورة", "إغلاق الوردية"], ["en", "Cash before an invoice", "Close the shift"]] as const)("has boxes that add up to the cash expected, on the page and in the closing window (%s)", async (lang, name, close) => {
    shift = SHIFT;
    for (const [held, expected] of [["250", "1270"], ["-150", "870"], ["0", "1020"]]) {
      summary = { ...SUMMARY, ...EVERY, held_cash: held, expected_balance: expected };
      await mount(lang);
      await screen.findByText(name);
      const page = boxes(document.body);
      fireEvent.click(screen.getByRole("button", { name: close }));
      for (const all of [page, boxes(await screen.findByRole("dialog"))]) {
        const said = all.pop()!;
        expect(all.find(([box]) => box === name)![1]).toBe(Number(held));
        expect(all.reduce((sum, [, amount]) => sum + amount, 0)).toBe(Number(expected));
        expect(said[1]).toBe(Number(expected));
      }
      cleanup();
    }
    summary = SUMMARY;
    await mount(lang);
    await screen.findByText(lang === "ar" ? "النقدية المتوقعة في الدرج" : "Cash expected in the drawer");
    expect(screen.queryByText(name)).toBeNull();
  });

  it("says what went into other safes and accounts, and that the drawer is without it", async () => {
    shift = SHIFT;
    summary = { ...SUMMARY, ...NAMED };
    await mount("ar");
    const box = within(await screen.findByRole("region", { name: "حسابات وخزن تانية (مش في الدرج)" }));
    expect(box.getByText("كاش دخل خزنة تانية — Office safe").parentElement!.textContent).toContain("30.00");
    expect(box.getByText("كارت — CIB").parentElement!.textContent).toContain("50.00");
    expect(document.body.textContent).toMatch(/المتوقع هو الدرج بس، من غير .*80\.00.* دخلت حسابات وخزن تانية\./);
    expect(document.body.textContent).toContain("النقدي وحده في الدرج، إلا اللي دخل خزنة تانية");
    cleanup();
    summary = { ...SUMMARY, ...HELD, held_breakdown: [{ method: "cash", wallet_name: null, safe_name: "Office safe", taken: "500", back: "0" }] };
    await mount("ar");
    expect((await screen.findByRole("region", { name: "فلوس قبل الفاتورة" })).textContent).toContain("النقدي منه في الدرج، إلا اللي دخل خزنة تانية");
  });

  it.each([["ar", "حسابات وخزن تانية (مش في الدرج)", "تحويل بنكي"], ["en", "Other accounts and safes (not in the drawer)", "Bank transfer"]] as const)("has the wallets there too, by name, and what went to no named account, in the sum under the cash expected (%s)", async (lang, title, transfer) => {
    shift = SHIFT;
    const elsewhere = [{ method: "wallet", wallet_name: "Vodafone Cash", safe_name: null, amount: "62" }, { method: "bank", wallet_name: null, safe_name: "CIB", amount: "988" },
      { method: "bank", wallet_name: null, safe_name: null, amount: "250.50" }];
    for (const more of [HELD, {}]) {  // with sales or money before a bill, and with nothing but a wallet's movement written by hand
      summary = { ...SUMMARY, ...more, elsewhere, elsewhere_total: "1300.50" };
      await mount(lang);
      const box = await screen.findByRole("region", { name: title });
      expect([...box.querySelectorAll("li")].map((li) => li.querySelector(".num")!.textContent!.match(/[\d,.]*\d/)![0])).toEqual(["62.00", "988.00", "250.50"]);
      expect(within(box).getByText("Vodafone Cash")).toBeTruthy();
      expect(within(box).getByText(transfer)).toBeTruthy();
      expect(document.body.textContent).toContain("1,300.50");
      cleanup();
    }
  });

  it("says nothing of other accounts when nothing went there, and is in English when it does", async () => {
    shift = SHIFT;
    summary = { ...SUMMARY, ...HELD, elsewhere: [], elsewhere_total: "0" };
    await mount("ar");
    await screen.findByText("النقدية المتوقعة في الدرج");
    expect(document.body.textContent).not.toContain("تانية");
    cleanup();
    summary = { ...SUMMARY, ...NAMED };
    await mount("en");
    await screen.findByRole("region", { name: "Other accounts and safes (not in the drawer)" });
    expect(document.body.textContent).not.toMatch(/[\u0600-\u06ff]/);
  });

  it("offers no cancelling of money taken before a bill: it is corrected where it was taken", async () => {
    shift = SHIFT;
    auth.perms = ["shifts", "supervise"];
    rows = [row("t1", "deposit", "h1"), row("t2", "withdrawal", "h1"), row("t3", "deposit", null)];
    await mount("ar");
    await screen.findByText("إيداع", { selector: "span" });
    expect(screen.getByText("اتاخد قبل الفاتورة")).toBeTruthy();
    expect(screen.getByText("اترجع للعميل")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^إلغاء الحركة/ })).toHaveLength(1);
  });

  it("is all in English for an English reader, its closing dialog too", async () => {
    shift = SHIFT;
    summary = { ...SUMMARY, ...HELD };
    rows = [row("t1", "deposit", "h1"), row("t2", "withdrawal", "h1")];
    await mount("en");
    await screen.findByText("Cash expected in the drawer");
    fireEvent.click(screen.getByRole("button", { name: "Close the shift" }));
    await screen.findByLabelText("Cash counted in the drawer *");
    expect(document.body.textContent).not.toMatch(/[\u0600-\u06ff]/);
  });

  it.each([[0, "Shift closed, the drawer matches"], [-5, /^Shift closed, short by .*5/], [5, /^Shift closed, over by .*5/]])("says the shift is closed, and by how much it is off: %s", async (variance, says) => {
    shift = SHIFT;
    await mount("en");
    await screen.findByText("Cash expected in the drawer");
    fireEvent.click(screen.getByRole("button", { name: "Close the shift" }));
    fireEvent.change(await screen.findByLabelText("Cash counted in the drawer *"), { target: { value: "200" } });
    api.post.mockImplementation(async () => { shift = null; return { variance }; });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close the shift" }));
    await screen.findByText(says);
  });

  it("lets a manager close a colleague's shift, always with their own password", async () => {
    const theirs = { ...SHIFT, id: "s2", cashier_id: "u2", cashier_name: "Mona Ali" };
    const me = { id: "u1", full_name: "Hana Aly" };
    api.get.mockImplementation(async (path: string) => path === "/stock/warehouses" ? branches : path === "/shifts/current" ? null
      : path.endsWith("/summary") ? SUMMARY : path.endsWith("/people") ? { approvers: [me], receivers: [] } : path === "/shifts" ? [theirs] : []);
    api.post.mockResolvedValue({ variance: 0 });
    await mount("ar");
    expect((await screen.findByText("Mona Ali")).closest("button")).toBeNull(); // not for a cashier
    cleanup();
    auth.perms = ["shifts", "supervise"];
    await mount("ar");
    fireEvent.click(await screen.findByRole("button", { name: "Mona Ali" }));
    fireEvent.click(await screen.findByRole("button", { name: "عدّ الدرج وإغلاق الوردية" }));
    await screen.findByRole("dialog", { name: "إغلاق وردية Mona Ali" });
    expect(screen.queryByRole("checkbox")).toBeNull();
    fireEvent.change(screen.getByLabelText("النقدية المعدودة في الدرج *"), { target: { value: "200" } });
    const close = () => screen.getByRole("button", { name: "إغلاق الوردية" }) as HTMLButtonElement;
    await waitFor(() => expect((document.getElementById("close-mgr") as HTMLSelectElement | null)?.value).toBe("u1"));
    fireEvent.click(close());
    expect(await screen.findByText("المدير يكتب كلمة سره")).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "secret" } });
    fireEvent.click(close());
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/shifts/s2/close-with-manager",
      { closing_balance: "200", next_day_drawer: null, notes: null, manager_id: "u1", manager_password: "secret" }));
  });
});
