// @vitest-environment jsdom
// The stock page's balances on a phone: each row's quantity in words, the opened product, and choosing.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import InventoryPage from "../InventoryPage";

const product = (id: string, name: string) => ({ id, name, code: null, barcode: null, unit: "قطعة", retail_price: "20", cost_price: "10", avg_cost: "10" });
const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: {
  get: async (path: string) => {
    if (path === "/products") return { items: [product("a", "ماوس"), product("b", "شاشة"), product("c", "كابل")], total: 3, pages: 1 };
    if (path === "/stock/valuation") return { total_cost_value: 120, total_retail_value: 240, product_count: 2, uncounted: 1 };
    return [];
  },
  post,
} }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ warehouses: [{ id: "w", name: "الدقي" }], branchId: "w", setBranchId: () => {} }) }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick?: (s: unknown) => unknown) => { const s = { can: () => true, user: { is_manager: true } }; return pick ? pick(s) : s; } }));
vi.mock("../components/ProductDetail", () => ({ ProductDetailModal: ({ productId }: { productId: string | null }) => (productId ? <div role="dialog">{productId}</div> : null) }));

configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const rows = async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><InventoryPage /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );
  await screen.findByText("ناقص 2");
  return within(await screen.findByRole("list", { name: "المخزون والتقييم" })).getAllByRole("listitem");
};

describe("the stock page on a phone", () => {
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
    post.mockImplementation(async (path: string) => (path.startsWith("/stock/balance/bulk") ? { a: 12, b: -2, __tracked__: {} } : { ok: true, updated_count: 1 }));
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); post.mockReset(); });

  it("says under each name how many there are, how many are missing, or that nobody counted", async () => {
    const [counted, short, uncounted] = await rows();
    expect(counted.textContent).toContain("12 قطعة · متوفر");
    expect(counted.textContent).toContain("120.00");
    // Sold past zero: what is missing, and no value below zero.
    expect(short.textContent).toContain("ناقص 2");
    expect(short.textContent).not.toMatch(/-|20\.00/);
    expect(uncounted.textContent).toContain("لسه ما اتجردش");
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
  });

  it("opens a product, and chooses instead once asked to", async () => {
    const [first] = await rows();
    fireEvent.click(within(first).getByRole("button"));
    expect(screen.getByRole("dialog").textContent).toBe("a");
    fireEvent.click(screen.getByRole("button", { name: "المزيد" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "اختيار أصناف لحد الطلب" }));
    const mouse = within(screen.getByRole("list", { name: "المخزون والتقييم" })).getByRole("button", { name: "ماوس" });
    fireEvent.click(mouse);
    expect(mouse.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "تطبيق حد إعادة الطلب للمحدد" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/products/bulk-reorder-level", { product_ids: ["a"], reorder_level: 5 }));
  });
});
