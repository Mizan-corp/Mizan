// @vitest-environment jsdom
// A return whose safe, bank account or wallet can't pay it back asks where else the money comes out of, and goes on from there.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { arabicShown } from "@app/testing/arabicShown";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import SalesPage from "../screens/SalesPage";

const SALE = {
  id: "s1", invoice_number: "INV-000012", customer_name: "منى", net_total: "350.00", paid_amount: "350.00", returns_total: "0", is_credit: false,
  status: "confirmed", sale_mode: "retail", payment_method: "cash", created_at: "2026-12-28T10:00:00Z", source: "till",
  items: [{ id: "l1", product_id: "p1", product_name: "شاشة", qty: "1", unit_price: "350.00" }],
};
const SAFE = { id: "safe1", name: "Office safe", kind: "safe", balance: "120.00" }, BANK = { id: "bank1", name: "CIB", kind: "bank", balance: "900.00" };
const WALLET = { id: "wallet1", name: "Vodafone Cash", kind: "wallet", balance: "80.00" };
const stuck = (account: string, amount: string, message: string) => new ApiError(400, message, { detail: message, code: "account_short", about: { account, amount } });
const SHORT = stuck("safe1", "350.00", "The office safe has EGP 120.00. Choose another place.");
let places: unknown, answers: unknown[], may: (permission: string) => boolean;
const get = vi.fn(async (path: string) =>
  path === "/sales/held" ? { items: [], total: "0", count: 0, page: 1, page_size: 25 }
    : path === "/sales/page" ? { items: [SALE], total: 1, page: 1, page_size: 25 }
      : path === "/sales/s1/return-from" ? places
        : path === "/sales/summary" ? { net_sales: "0", delivery_sales: "0", gross_sales: "0", returns_total: "0", tax_total: "0", outstanding: "0", invoice_count: 0, returns_count: 0, cancelled_count: 0, quotations_count: 0 }
          : { ...SALE, returns: [], remaining: 0 });
const post = vi.fn(async (_path: string, _body?: unknown) => {
  const answer = answers.shift();
  if (answer instanceof Error) throw answer;
  return answer;
});
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string) => get(p), post: (p: string, b?: unknown) => post(p, b) } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (p: string) => may(p) }) }));

const DONE = { doc_number: "RET-000001", sale_id: "r1" };

async function refused(locale: "ar" | "en" = "ar", confirms = "") {
  await useI18nStore.getState().setLocale(locale);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><SalesPage /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByText("INV-000012"));
  fireEvent.click(await screen.findByRole("button", { name: locale === "ar" ? "مرتجع كامل" : "Return all" }));
  const record = await screen.findByRole("button", { name: locale === "ar" ? "تسجيل المرتجع" : "Record the return" });
  expect(document.body.textContent).toContain(confirms);
  fireEvent.click(record);
  return within(await screen.findByRole("dialog", { name: locale === "ar" ? /يطلع منين/ : /come out of/ }));
}

describe("a return its account can't pay", () => {
  beforeEach(() => { get.mockClear(); post.mockClear(); places = { accounts: [SAFE, BANK, WALLET], drawer: { cash: "500.00" } }; answers = [SHORT, DONE]; may = () => true; });
  afterEach(cleanup);

  it("chooses no place for him, and waits until he does", async () => {
    const box = await refused();
    await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
    const record = box.getByRole<HTMLButtonElement>("button", { name: "تسجيل المرتجع" });
    expect([box.getByRole<HTMLSelectElement>("combobox").value, record.disabled]).toEqual(["", true]);
    fireEvent.submit(record.closest("form")!);
    expect(post).toHaveBeenCalledTimes(1);
    fireEvent.change(box.getByRole("combobox"), { target: { value: "bank1" } });
    expect(record.disabled).toBe(false);
  });

  it("marks a place that turned out not to have enough, for who isn't told what each holds, and says what to do when none is left", async () => {
    may = (p) => p !== "finance";
    places = { accounts: [SAFE, BANK].map((a) => ({ ...a, balance: null })), drawer: { cash: null } };
    answers = [SHORT, stuck("bank1", "350.00", "Not enough in CIB."), new ApiError(400, "Not enough in the drawer.", { code: "account_short" })];
    const box = await refused();
    const options = () => box.getAllByRole<HTMLOptionElement>("option").map((o) => [o.textContent, o.disabled]);
    await waitFor(() => expect(options()).toEqual([["اختار المكان", false], ["درج ورديتك", false], ["CIB", false]]));
    fireEvent.change(box.getByRole("combobox"), { target: { value: "bank1" } });
    fireEvent.click(box.getByRole("button", { name: "تسجيل المرتجع" }));
    await box.findByText("Not enough in CIB.");
    await waitFor(() => expect(options()).toEqual([["اختار المكان", false], ["درج ورديتك", false], ["\u2068CIB\u2069، مش كفاية", true]]));
    expect([box.getByRole<HTMLSelectElement>("combobox").value, box.getByRole<HTMLButtonElement>("button", { name: "تسجيل المرتجع" }).disabled]).toEqual(["", true]);
    fireEvent.change(box.getByRole("combobox"), { target: { value: "drawer" } });
    fireEvent.click(box.getByRole("button", { name: "تسجيل المرتجع" }));
    expect((await box.findByText(/مفيش مكان تاني فيه كفاية/)).textContent).toContain("اطلب من المدير");
    expect(box.queryByRole("combobox")).toBeNull();
  });

  it.each([["ar", /مفيش مكان تاني فيه 350\.00.*حوّل فلوس لخزنة أو حساب/], ["en", /No other place has 350\.00.*Move money into a safe/]] as const)(
    "says what to do when the one other place hasn't enough, and shows no list (%s)", async (lang, words) => {
      places = { accounts: [SAFE, WALLET], drawer: null };
      const box = await refused(lang);
      expect(await box.findByText(words)).toBeTruthy();
      expect(box.queryByRole("combobox")).toBeNull();
      if (lang === "en") expect(arabicShown()).toEqual([]);
    });

  it("says why, and offers the places in use but the one that can't, with what each holds", async () => {
    const box = await refused();
    expect(box.getByText(SHORT.message)).toBeTruthy();
    const options = await waitFor(() => { const all = box.getAllByRole<HTMLOptionElement>("option"); expect(all).toHaveLength(4); return all; });
    expect(options.map((o) => [o.textContent, o.disabled])).toEqual([
      ["اختار المكان", false], ["\u2068درج ورديتك\u2069: 500.00 ج.م", false],
      // The name's own direction, so an Arabic name in English (or the other way) doesn't take the amount to its other side.
      ["\u2068CIB\u2069: 900.00 ج.م", false], ["\u2068Vodafone Cash\u2069: 80.00 ج.م، مش كفاية", true]]);
  });

  it.each([["drawer", { method: "cash" }], ["bank1", { method: "bank", safe_id: "bank1" }]])("goes on from %s", async (value, where) => {
    const box = await refused();
    await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(box.getByRole("combobox"), { target: { value } });
    fireEvent.click(box.getByRole("button", { name: "تسجيل المرتجع" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith("/sales/s1/return", { instead: [{ account: "safe1", ...where }] }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: /يطلع منين/ })).toBeNull());
  });

  it("asks again for the second account of the same sale, and keeps the first answer", async () => {
    answers = [SHORT, stuck("wallet1", "100.00", "Vodafone Cash has EGP 80.00."), DONE];
    let box = await refused();
    await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(box.getByRole("combobox"), { target: { value: "bank1" } });
    fireEvent.click(box.getByRole("button", { name: "تسجيل المرتجع" }));
    await screen.findByText("Vodafone Cash has EGP 80.00.");
    box = within(screen.getByRole("dialog", { name: /يطلع منين/ }));
    await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(box.getByRole("combobox"), { target: { value: "drawer" } });
    fireEvent.click(box.getByRole("button", { name: "تسجيل المرتجع" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith("/sales/s1/return", {
      instead: [{ account: "safe1", method: "bank", safe_id: "bank1" }, { account: "wallet1", method: "cash" }] }));
  });

  it("stays on the question when the place picked won't do either", async () => {
    answers = [SHORT, stuck("bank1", "350.00", "CIB has EGP 10.00."), new ApiError(403, "Not yours"), DONE];
    const box = await refused();
    for (const [value, says] of [["bank1", "CIB has EGP 10.00."], ["drawer", "Not yours"]]) {
      await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
      fireEvent.change(box.getByRole("combobox"), { target: { value } });
      fireEvent.click(box.getByRole("button", { name: "تسجيل المرتجع" }));
      expect(await box.findByText(says)).toBeTruthy();
    }
    expect(post.mock.calls.at(-1)![1]).toEqual({ instead: [{ account: "safe1", method: "cash" }] });
  });

  it("names the places without what they hold for who may not see it, and says so when there are none", async () => {
    places = { accounts: [SAFE, { ...BANK, balance: null }], drawer: null };
    const box = await refused();
    await waitFor(() => expect(box.getAllByRole("option").map((o) => o.textContent)).toEqual(["اختار المكان", "CIB"]));
    cleanup();
    places = { accounts: [SAFE], drawer: null };
    for (const [finance, words] of [[true, /شغّل خزنة أو محفظة/], [false, /افتح وردية في فرع الفاتورة، أو كلّم المدير/]] as const) {
      may = (p) => p !== "finance" || finance;
      answers = [SHORT];
      expect(await (await refused()).findByText(words)).toBeTruthy();
      cleanup();
    }
  });

  it("the return says where its money left, and instead of where it came in", async () => {
    await useI18nStore.getState().setLocale("ar");
    Object.assign(SALE, { paid_by: [{ method: "cash", safe_name: null, wallet_name: null, of_method: "cash", of_account: "Office safe", amount: "350.00" }] });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ToastProvider><MemoryRouter><SalesPage /></MemoryRouter></ToastProvider>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByText("INV-000012"));
    const said = await screen.findByText(/درج الوردية بدل كاش —|بدل/, { selector: "span" });
    expect(said.textContent).toMatch(/كاش — درج الوردية\s*بدل كاش — Office safe/);
    Object.assign(SALE, { paid_by: undefined });
  });

  it.each([["ar", "24.98", ["ينزل من حساب العميل24.98", "يترجع للعميل75.02"]], ["en", "24.98", ["Comes off the customer’s account24.98", "Goes back to the customer75.02"]],
    ["ar", "0", ["يترجع للعميل75.02"]]] as const)("asks once for a table paid in shares, after what comes off the account and what goes back (%s, %s on account)", async (locale, off, says) => {
    const shares = new ApiError(400, "Paid in shares.", { code: "choose_place", about: { amount: "75.02", off_account: off } });
    answers = [shares, stuck("bank1", "75.02", "Not enough in CIB."), new ApiError(403, "Your drawer has enough."), DONE];
    Object.assign(SALE, { paid_before: "784.00", paid_in_shares: true });
    const before = locale === "ar" ? "وبعدها تختار الفلوس تطلع منين" : "then you choose where the money comes out of";
    const box = await refused(locale, before), record = () => box.getByRole<HTMLButtonElement>("button", { name: locale === "ar" ? "تسجيل المرتجع" : "Record the return" });
    const amounts = () => box.getAllByRole("term").map((dt) => dt.textContent! + dt.nextElementSibling!.textContent!.match(/[\d.,]*\d/)![0]);
    expect(amounts()).toEqual(says);
    await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
    expect([box.getByRole<HTMLSelectElement>("combobox").value, record().disabled]).toEqual(["", true]);
    if (locale === "en") expect(arabicShown()).toEqual([]);
    for (const [value, words, body] of [["bank1", "Not enough in CIB.", { method: "bank", safe_id: "bank1" }], ["wallet1", "Your drawer has enough.", { method: "wallet", wallet_id: "wallet1" }]] as const) {
      fireEvent.change(box.getByRole("combobox"), { target: { value } });
      fireEvent.click(record());
      expect(await box.findByText(words)).toBeTruthy();
      expect(post).toHaveBeenLastCalledWith("/sales/s1/return", { out_of: body });
      expect(amounts()).toEqual(says);
    }
    fireEvent.change(box.getByRole("combobox"), { target: { value: "drawer" } });
    fireEvent.click(record());
    await waitFor(() => expect(post).toHaveBeenLastCalledWith("/sales/s1/return", { out_of: { method: "cash" } }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: locale === "ar" ? /يطلع منين/ : /come out of/ })).toBeNull());
    Object.assign(SALE, { paid_before: undefined, paid_in_shares: undefined });
  });

  it("is in English for an English reader", async () => {
    const box = await refused("en");
    await waitFor(() => expect(box.getAllByRole("option").length).toBeGreaterThan(1));
    expect(arabicShown()).toEqual([]);
  });
});
