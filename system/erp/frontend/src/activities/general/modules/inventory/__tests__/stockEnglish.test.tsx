// @vitest-environment jsdom
// The stock page in English: every tab, with products and without, has no Arabic of its own.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { erpFormat, erpText } from "@app/lib/erpStrings";
import { MOVEMENT_LABEL, movementNote } from "../lib";
import InventoryPage from "../InventoryPage";

const product = { id: "a", name: "ماوس", name_en: "Mouse", code: "P1", barcode: "1", unit: "عدد", retail_price: "20", cost_price: "10", avg_cost: "10" };
const shop = vi.hoisted(() => ({ empty: false }));
const page = (items: unknown[]) => ({ items: shop.empty ? [] : items, total: shop.empty ? 0 : 90, page: 1, pages: shop.empty ? 1 : 3 });
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: {
  get: async (path: string) => {
    if (path === "/products") return page([product]);
    if (path === "/stock/valuation") return { total_cost_value: 120, total_retail_value: 240, product_count: 2, uncounted: 1 };
    if (path === "/stock/movements") return page(Object.keys(MOVEMENT_LABEL).map((movement_type) => ({ id: movement_type, product_name: "ماوس", product_name_en: "Mouse", movement_type, qty: "1", created_at: new Date().toISOString() })));
    return path.includes("uncounted") ? page([{ product_id: "a", name: "ماوس", name_en: "Mouse", is_demo: false, code: "P1", barcode: null, unit: "كجم", sold: "2" }]) : [];
  },
  post: async () => ({ a: 12, __tracked__: {} }),
} }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ warehouses: [{ id: "w", name: "Dokki" }], branchId: "w", setBranchId: () => {} }) }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick?: (s: unknown) => unknown) => { const s = { can: () => true, user: { is_manager: true } }; return pick ? pick(s) : s; } }));

configure({ asyncUtilTimeout: 10_000 });
beforeEach(() => { useI18nStore.setState({ locale: "en" }); document.documentElement.lang = "en"; });
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

/** What the page says, and what a screen reader hears of it. */
const arabic = () => [document.body.textContent ?? "", ...[...document.querySelectorAll("[aria-label], [placeholder]")]
  .flatMap((e) => [e.getAttribute("aria-label") ?? "", e.getAttribute("placeholder") ?? ""])].flatMap((s) => s.match(/[\u0600-\u06ff][\u0600-\u06ff ]*/g) ?? []);

it.each([["with products", false], ["with none", true]])("has its English in every tab, %s", async (_, empty) => {
  shop.empty = empty;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter><InventoryPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
  await screen.findByText(empty ? "No products yet" : "Product / code");
  expect(arabic()).toEqual([]);
  for (const tab of [/^Low stock/, /^Not counted yet/, /^Stock movements/]) {
    fireEvent.click(screen.getAllByRole("button", { name: tab })[0]);
    if (String(tab).includes("movements")) await screen.findByText(empty ? "No stock movements" : "Date and time");
    expect(arabic()).toEqual([]);
  }
});

it("says that products nobody counted can't be known to be short, and opens them", async () => {
  shop.empty = false;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter><InventoryPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
  fireEvent.click((await screen.findAllByRole("button", { name: /^Low stock/ }))[0]);
  expect(await screen.findByText("Nothing to restock among what is counted")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Not counted yet: 1" }));
  expect(screen.getAllByRole("button", { name: /^Not counted yet/ }).some((b) => b.getAttribute("aria-pressed") === "true")).toBe(true);
});

it("says Mizan's own notes in the reader's language, and leaves what someone typed", () => {
  const en = { t: (s: string) => `en:${s}`, tf: (s: string, v: Record<string, string | number>) => `en:${s.replace("{n}", String(v.n))}` };
  expect(movementNote({ note: "جرد رقم 6", ref_type: "stocktake", stocktake_number: 6 }, en)).toBe("en:جرد رقم 6");
  expect(movementNote({ note: "عدّ وصل بعد اعتماد جرد رقم 6", ref_type: "stocktake_late", stocktake_number: 6 }, en)).toBe("en:جرد رقم 6 (وصل متأخر)");
  expect(movementNote({ note: "جرد رقم 6", ref_type: "count", stocktake_number: null }, en)).toBe("جرد رقم 6"); // typed by someone
  expect(movementNote({ note: "جرد" }, en)).toBe("en:جرد"); // one product counted, with no reason typed
  expect(movementNote({ note: null }, en)).toBe("");
});

it("says which transfer a movement belongs to, and leaves what someone typed", () => {
  const say = (ref_type: string, note: string | null, transfer_number: string | null = "DSP-000004") => movementNote({ note, ref_type, transfer_number },
    { t: (s) => erpText("en", s), tf: (s, v) => erpFormat("en", s, v) });
  expect(say("dispatch", null)).toBe("Transfer\u00a0DSP-000004");
  expect(say("dispatch", "مع سيد")).toBe("Transfer\u00a0DSP-000004 · مع سيد");
  expect(say("dispatch", "صرف طلب المخزون REQ-000002")).toBe("Transfer\u00a0DSP-000004 · for request\u00a0REQ-000002");
  expect(say("transfer_back", null)).toBe("Transfer\u00a0DSP-000004: came back");
  expect(say("transfer_lost", "ضاع أو اتكسر في التحويل DSP-000004، المسؤول: سيد")).toBe("Transfer\u00a0DSP-000004: lost or broken · Responsible: \u2068سيد\u2069");
  expect(say("transfer_counted", "تحويل DSP-000004: كانت محسوبة في الجرد")).toBe("Transfer\u00a0DSP-000004: already in the count");
  expect(say("dispatch_cancel", "إلغاء إذن الصرف DSP-000004 — غلطة — مني")).toBe("Transfer\u00a0DSP-000004: cancelled · غلطة — مني");
  expect(say("dispatch_cancel", "إلغاء إذن الصرف DSP-000004")).toBe("Transfer\u00a0DSP-000004: cancelled");
  expect(say("adjustment", "تحويل DSP-000004", null)).toBe("تحويل DSP-000004"); // typed by someone
});
