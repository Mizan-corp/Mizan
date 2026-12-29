// @vitest-environment jsdom
// «مين عمل إيه»: what it asks the server for, what a line and its sheet say, and that a value that
// wasn't kept is said to be missing.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";
import { daysFrom, today } from "@/lib/format";
import type { Activity, ActivityFilters } from "../api";

const api = vi.hoisted(() => ({ get: vi.fn() }));
const downloadFile = vi.hoisted(() => vi.fn(async () => undefined));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("@app/lib/documents", async (real) => ({ ...(await real<object>()), downloadFile }));

import ActivityPage from "./ActivityPage";
import { useI18nStore } from "@/i18n";

const money = (text: string) => ({ text, money: true, bad: false });
const words = (text: string, bad = false) => ({ text, money: false, bad });
const NOW = new Date().toISOString();
const row = (over: Partial<Activity>): Activity => ({ id: "a", at: NOW, who: "Sara", role: "Cashier", what: "Edited product “Ruler”", change: null, branch: "Maadi",
  details: [], old: false, reason: null, open: null, ...over });
const PRICE = row({ id: "p", change: { name: "Selling price", was: money("15"), now: money("12") },
  details: [{ name: "Selling price", was: money("15"), now: money("12"), hidden: false }, { name: "Notes", was: null, now: null, hidden: true }],
  reason: "Season sale", open: { to: "/products?open=7", name: "Open the product" } });
const SHORT = row({ id: "s", who: null, role: null, what: "Closed a shift", change: { name: null, was: null, now: words("Short 5.00", true) } });
const TRIES = row({ id: "t", what: "Wrong password for Sara", change: { name: null, was: null, now: words("3 times") } });
const OLD = row({ id: "o", what: "Edited supplier “Nile”", old: true, details: [{ name: "Credit limit", was: null, now: money("900"), hidden: false }] });
const FILTERS: ActivityFilters = { kinds: [{ id: "sales", name: "Sales" }, { id: "money", name: "Money" }], look: ["discounts", "sales below price", "shortages"],
  people: [{ id: "u1", name: "Sara" }], branches: [{ id: "b1", name: "Maadi" }, { id: "b2", name: "Nasr City" }] };

let items: Activity[] = [], total = 0, filters = FILTERS;
let at = "";
function Address() { const l = useLocation(); at = l.pathname + l.search; return null; }

async function mount(path = "/audit", locale: "ar" | "en" = "en") {
  useI18nStore.getState().setLocale(locale);
  api.get.mockImplementation(async (p: string) => (p === "/audit/activity/filters" ? filters : { items, total: total || items.length, in_file: Math.min(total || items.length, 50_000), page: 1, page_size: 50 }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><ActivityPage /><Address /></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}
const asked = () => api.get.mock.calls.filter(([p]) => p === "/audit/activity").at(-1)![1];
const choose = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
/** The line as a wide screen shows it. */
const line = (what: string) => screen.getAllByText(what).map((e) => e.closest("tr")).find(Boolean) as HTMLElement;

beforeEach(() => { items = [PRICE, SHORT, TRIES, OLD]; total = 0; filters = FILTERS; });
afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); localStorage.clear(); vi.clearAllMocks(); });

describe("«مين عمل إيه»", () => {
  it("lists the last 7 days, with what each line was and is", async () => {
    await mount();
    expect(asked()).toMatchObject({ lang: "en", page: 1, page_size: 50, from_date: daysFrom(today(), -6), to_date: today() });
    expect(line("Edited product “Ruler”").textContent).toMatch(/Selling price.*15.*12/);
    expect(within(line("Closed a shift")).getByText("Not known who")).toBeTruthy();
    expect(within(line("Closed a shift")).getByText("Short 5.00").className).toContain("destructive");
    expect(within(line("Wrong password for Sara")).getByText("3 times").className).toBe("");  // not a number: «3 مرات» isn't turned round
    expect(arabicShown()).toEqual([]);
  });

  it("filters on the server, and keeps the choices in the address", async () => {
    await mount("/audit?page=3");
    expect(asked().page).toBe(3);
    choose("Who", "u1");
    await waitFor(() => expect(asked()).toMatchObject({ who: "u1", page: 1 }));
    choose("Branch", "b2");
    choose("Kind", "look");
    await waitFor(() => expect(asked()).toMatchObject({ who: "u1", branch: "b2", kind: "look" }));
    expect(at).toBe("/audit?who=u1&branch=b2&kind=look");
    expect(screen.getByText("Discounts, sales below price, and shortages.")).toBeTruthy();
    choose("When", "1");
    await waitFor(() => expect(asked()).toMatchObject({ from_date: today(1), to_date: today(1) }));
    choose("When", "x");
    await waitFor(() => expect(asked()).toMatchObject({ from_date: daysFrom(today(), -6), to_date: today() }));
    expect(screen.getByLabelText("From")).toBeTruthy();
  });

  it("opens on what is important, and shows everything when asked", async () => {
    await mount();
    expect(asked().kind).toBe("main");
    expect((screen.getByLabelText("Kind") as HTMLSelectElement).selectedOptions[0].text).toBe("Important");
    expect(screen.getByText("Without ordinary sales and sign-ins")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    await waitFor(() => expect(asked().kind).toBeUndefined());
    expect(at).toBe("/audit?kind=all");
    expect(screen.queryByRole("button", { name: "Show all" })).toBeNull();
    choose("Kind", "main");
    await waitFor(() => expect(at).toBe("/audit"));
  });

  it("downloads what it shows", async () => {
    await mount("/audit?kind=money&when=30");
    fireEvent.click(screen.getByRole("button", { name: "Download Excel" }));
    await waitFor(() => expect(downloadFile).toHaveBeenCalledWith("/audit/activity/export", expect.objectContaining({ kind: "money", from_date: today(29), to_date: today() }), expect.any(String)));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says before the download that the file can’t hold every line", async () => {
    total = 100_037;
    await mount("/audit?when=x", "ar");
    const press = () => fireEvent.click(screen.getByRole("button", { name: "تنزيل Excel" }));
    press();
    const asks = await screen.findByRole("dialog");
    expect(asks.textContent).toContain("أحدث 50,000 سطر من 100,037. قلّل المدة عشان تاخد الباقي.");
    fireEvent.click(within(asks).getByRole("button", { name: "إلغاء" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(downloadFile).not.toHaveBeenCalled();
    press();
    fireEvent.click(await screen.findByRole("button", { name: "نزّل أحدث 50,000" }));
    expect(downloadFile).toHaveBeenCalledTimes(1);
  });

  it("counts the lines of a filter just chosen, not of the list still on show", async () => {
    await mount();
    let answer = (_: unknown) => {};
    api.get.mockImplementation((p: string) => (p === "/audit/activity/filters" ? Promise.resolve(filters) : new Promise((done) => { answer = done; })));
    choose("Kind", "all");
    await waitFor(() => expect(asked().kind).toBeUndefined());
    fireEvent.click(screen.getByRole("button", { name: "Download Excel" }));
    answer({ items, total: 60_000, in_file: 50_000, page: 1, page_size: 50 });
    expect((await screen.findByRole("dialog")).textContent).toContain("The newest 50,000 of 60,000 lines. Choose a shorter period to get the rest.");
    expect(downloadFile).not.toHaveBeenCalled();
  });

  it("opens a line: every value, a private one without what it is, the reason, and the record", async () => {
    await mount();
    fireEvent.click(line("Edited product “Ruler”"));
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByText("Cashier")).toBeTruthy();
    expect(within(sheet).getByRole("columnheader", { name: "Was" })).toBeTruthy();
    expect(within(sheet).getByRole("row", { name: /Notes/ }).textContent).toBe("NotesChanged");
    expect(within(sheet).getByText("Season sale")).toBeTruthy();
    expect(within(sheet).getByRole("button", { name: /Open the product/ }).getAttribute("href")).toContain("/products?open=7");
  });

  it("says an old value isn’t there", async () => {
    await mount();
    fireEvent.click(line("Edited supplier “Nile”"));
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByText(/The old value isn’t here/)).toBeTruthy();
    expect(within(sheet).queryByRole("columnheader", { name: "Was" })).toBeNull();
  });

  it("offers no branch to who reads one", async () => {
    filters = { ...FILTERS, branches: FILTERS.branches.slice(0, 1) };
    await mount();
    await screen.findByRole("option", { name: "Sara" });
    expect(screen.queryByLabelText("Branch")).toBeNull();
  });

  it("tells nothing yet from nothing with these choices", async () => {
    items = [];
    await mount("/audit", "ar");
    fireEvent.click(await screen.findByRole("button", { name: "آخر 30 يوم" }));
    fireEvent.click(await screen.findByRole("button", { name: "امسح الاختيارات" }));
    await waitFor(() => expect(at).toBe("/audit"));
  });
});
