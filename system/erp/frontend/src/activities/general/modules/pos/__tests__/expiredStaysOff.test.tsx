// @vitest-environment jsdom
// A medicine whose every pack has expired was warned about and joined the bill, and only the payment was refused.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));

import { ToastProvider } from "@/components/ui";
import PosPage from "../PosPage";

const product = (id: string, name: string, current_qty: string, cannot: object = {}, retail_price = "45.00") =>
  ({ id, name, barcode: id, unit: "علبة", retail_price, wholesale_price: "0", current_qty, extra: {}, ...cannot });
const PRODUCTS = [
  product("11111111", "منتهي", "0", { expired_qty: "3" }), product("22222222", "محجوز", "0", { held_qty: "2" }, "0"),
  product("33333333", "باقي منه", "1", { expired_qty: "3" }), product("44444444", "خلصان", "0"),
];
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: { allow_price_override: true } }, "/customers": [], "/wallets": [], "/sales/discount-limit": { percent: "0" },
  "/settings/workspace-profile": { activity: "pharmacy", variants: { pos: "pharmacy" }, fields: { sale: [] } },
};

afterEach(() => { cleanup(); localStorage.clear(); });

it("a medicine with nothing left to sell stays off the bill, tapped or scanned, and the till says why", async () => {
  const shown = vi.fn();
  Element.prototype.scrollIntoView = shown; // jsdom has none
  api.get.mockImplementation(async (path: string) => {
    const scanned = path.startsWith("/pos/scan/") && PRODUCTS.find((p) => path.endsWith(p.id));
    return scanned ? { product: scanned, qty: "1", available: scanned.current_qty } : ANSWERS[path] ?? null;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><PosPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  const lines = () => screen.queryAllByRole("button", { name: "حذف الصنف" });
  const scan = (code: string) => {
    const box = screen.getByLabelText("بحث أو باركود");
    fireEvent.change(box, { target: { value: code } });
    fireEvent.keyDown(box, { key: "Enter" });
  };

  const list = () => screen.queryAllByRole("alert").find((x) => x.tagName === "UL") ?? null; // the list under the search box
  const missed = async () => within(await waitFor(() => { expect(list()).not.toBeNull(); return list()!; }));

  fireEvent.click(await screen.findByRole("button", { name: /منتهي/ }));
  await (await missed()).findByText("«منتهي» مفيش منه حاجة تتباع في الفرع ده: الـ3 علب صلاحيتها منتهية. ما اتضافش للفاتورة.");
  expect(screen.getAllByText(/^«منتهي» مفيش منه حاجة/)).toHaveLength(1); // said once, where it stays
  expect(shown).toHaveBeenCalled(); // and brought into sight: the product may be far below it
  scan("22222222"); // on hold, and with no price: it isn't asked for one
  await (await missed()).findByText("«محجوز» مفيش منه حاجة تتباع في الفرع ده: العلبتين محجوزين. ما اتضافش للفاتورة.");
  expect(screen.queryByRole("textbox", { name: "سعر «محجوز»" })).toBeNull();
  expect(lines()).toHaveLength(0);

  scan("33333333"); // a good pack is left
  await waitFor(() => expect(lines()).toHaveLength(1));
  scan("44444444"); // out of stock: warned about, as ever
  await waitFor(() => expect(lines()).toHaveLength(2));

  // The cashier looks at the goods, not at the screen: what was refused is still said after the next scans, until he closes it.
  expect((await missed()).getAllByRole("listitem")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "شيل منتهي من هنا" }));
  expect((await missed()).getAllByRole("listitem")).toHaveLength(1);
  // The bill is over: nothing is left from it.
  while (lines().length) fireEvent.click(lines()[0]!);
  await waitFor(() => expect(list()).toBeNull());
}, 30_000);
