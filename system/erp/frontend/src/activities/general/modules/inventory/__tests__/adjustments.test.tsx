// @vitest-environment jsdom
// The adjustments page: all in English for an English reader, the way to a count of many products, and what a
// product counted at zero allows against one that was never counted.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { HAND_MOVEMENTS } from "../lib";
import AdjustmentsPage from "../screens/AdjustmentsPage";

const shop = vi.hoisted(() => ({ branches: 2, may: (_: string): boolean => true, balance: {} as Record<string, unknown> }));
const product = { id: "a", name: "أرز", name_en: "Rice", code: "P1", barcode: "1", unit: "كجم", kind: "stocked", retail_price: "20", cost_price: "10", avg_cost: "10" };
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: {
  get: async (path: string) => {
    if (path === "/products") return { items: [product], total: 1, page: 1, pages: 1 };
    if (path === "/stock/movements") return { items: [{ id: "m", product_name: "أرز", product_name_en: "Rice", movement_type: "damage", qty: "1", created_at: new Date().toISOString() }], total: 40, page: 1, pages: 2 };
    if (path === "/stock/warehouses") return [{ id: "w", name: "Dokki", mine: true }, { id: "v", name: "Maadi", mine: true }].slice(0, shop.branches);
    return [];
  },
  post: async () => shop.balance,
} }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ warehouses: [{ id: "w", name: "Dokki" }], branchId: "w", setBranchId: () => {} }) }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick?: (s: unknown) => unknown) => { const s = { can: (p: string) => shop.may(p), user: { is_manager: true } }; return pick ? pick(s) : s; } }));

configure({ asyncUtilTimeout: 10_000 });
const speak = (locale: "ar" | "en") => { useI18nStore.setState({ locale }); document.documentElement.lang = locale; };
beforeEach(() => { shop.branches = 2; shop.may = () => true; shop.balance = { a: 3, __tracked__: { a: true } }; });
afterEach(() => { cleanup(); speak("ar"); });

const open = async (heading: string) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter><AdjustmentsPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
  await screen.findByText(heading);
};
const pick = async (box: string, name: string) => {
  fireEvent.change(document.getElementById(box)!, { target: { value: "rice" } });
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(name) }));
};

/** What the page says, and what a screen reader hears of it. */
const arabic = () => [document.body.textContent ?? "", ...[...document.querySelectorAll("[aria-label], [placeholder]")]
  .flatMap((e) => [e.getAttribute("aria-label") ?? "", e.getAttribute("placeholder") ?? ""])].flatMap((s) => s.match(/[\u0600-\u06ff][\u0600-\u06ff ]*/g) ?? []);

it("has its English for every movement, before and after a product is picked", async () => {
  speak("en");
  shop.may = (p) => p !== "operations";
  await open("Latest movements");
  await screen.findByText("Date and time");
  const type = document.getElementById("adj-type")!;
  const each = () => { for (const m of HAND_MOVEMENTS) { fireEvent.change(type, { target: { value: m.type } }); expect(arabic(), m.type).toEqual([]); } };
  each();
  await pick("adj-product", "Rice");
  each();
  await pick("tr-product", "Rice");
  expect(arabic()).toEqual([]);
});

it.each([["a product never counted", {}], ["one branch only", null]])("has its English with %s", async (_, balance) => {
  speak("en");
  if (balance) shop.balance = balance; else shop.branches = 1;
  shop.may = (p) => p !== "operations";
  await open("Latest movements");
  await pick("adj-product", "Rice");
  fireEvent.change(document.getElementById("adj-type")!, { target: { value: "adjustment_out" } });
  if (balance) await screen.findAllByText(/hasn't been counted|Not counted yet/i);
  expect(arabic()).toEqual([]);
});

it("counts one product here, and leads to the stocktake for more, only for who may count", async () => {
  await open("آخر حركات المخزن");
  const type = document.getElementById("adj-type") as HTMLSelectElement;
  expect(type.selectedOptions[0].textContent).toBe("عدّ صنف واحد");
  expect(screen.getByRole("link", { name: "ابدأ جرد" }).getAttribute("href")).toMatch(/\/inventory\/stocktakes$/);
  fireEvent.change(type, { target: { value: "damage" } });
  expect(screen.queryByRole("link", { name: "ابدأ جرد" })).toBeNull();
  cleanup();
  shop.may = (p) => !p.includes("inventory:count");
  await open("آخر حركات المخزن");
  expect(screen.queryByRole("link", { name: "ابدأ جرد" })).toBeNull();
});

it("takes an adjustment of a product counted at zero, and refuses one never counted", async () => {
  for (const [balance, allowed] of [[{ a: 0 }, true], [{}, false]] as const) {
    shop.balance = balance;
    await open("آخر حركات المخزن");
    await pick("adj-product", "أرز");
    fireEvent.change(document.getElementById("adj-type")!, { target: { value: "adjustment_in" } });
    fireEvent.change(document.getElementById("adj-qty")!, { target: { value: "2" } });
    const card = document.getElementById("adj-type")!.closest<HTMLElement>("[class*=flex-col]")!;
    const save = within(card).getByRole<HTMLButtonElement>("button", { name: "تسجيل الحركة" });
    if (allowed) await within(card).findByText("المتاح"); else await within(card).findByText("لسه ما اتجردش");
    await waitFor(() => expect(save.disabled).toBe(!allowed));
    cleanup();
  }
});
