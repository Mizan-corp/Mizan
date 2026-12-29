// @vitest-environment jsdom
// One low-stock rule on every screen: the server says which products are low (all branches together,
// against the owner's reorder point) and which are only out in this branch while others have them. The
// home's card, the inventory page's badge and list, and its table show that and decide nothing
// themselves: the table compared the branch's own quantity with the point, or with 5.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, post: state.post },
}));
vi.mock("@app/components/AppShell", () => ({
  useBranch: () => ({ warehouses: [{ id: "w1", name: "الرئيسي" }, { id: "w2", name: "المعادي" }], branchId: "w1", setBranchId: vi.fn() }),
}));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() } }));

import { useAuth } from "@/stores/auth";
import { useI18nStore } from "@/i18n";
import InventoryPage from "../InventoryPage";
import { LowStock, LowStockCount } from "../widgets";
import { stockStatus } from "../lib";
import type { LowStockRow } from "../api";

const row = (id: string, name: string, name_en: string | null, here: string, total: string, point: string, st: LowStockRow["state"]): LowStockRow =>
  ({ product_id: id, product_name: name, name_en, current_qty: here, total_qty: total, reorder_point: point, unit: "عدد", state: st });
const LOW = [row("p1", "ماوس", "Mouse", "0.000", "3.000", "10.000", "low"), row("p2", "كيبورد", null, "0.000", "0.000", "0.000", "low")];
const OUT = row("p3", "شاشة", "Screen", "0.000", "40.000", "10.000", "out_here");
const product = (id: string, name: string, extra = {}) =>
  ({ id, name, code: id, slug: null, barcode: null, unit: "عدد", retail_price: "10", wholesale_price: "9", cost_price: "5", reorder_point: "0", ...extra });

function mount(ui: React.ReactElement, rows: unknown[] = [...LOW, OUT]) {
  state.get.mockImplementation((url: string) => {
    if (url === "/stock/low-stock") return Promise.resolve(rows);
    if (url === "/stock/valuation") return Promise.resolve({ total_cost_value: 0, total_retail_value: 0, product_count: 0 });
    if (url === "/products") return Promise.resolve({ total: 8, pages: 1, items: [
      product("p1", "ماوس", { reorder_point: "10" }), product("p2", "كيبورد"), product("p3", "شاشة", { reorder_point: "10" }),
      product("p4", "كابل", { reorder_point: "10" }), product("p5", "سماعة"), product("p6", "تركيب", { kind: "service" }),
      product("p7", "كابل شحن"), product("p8", "مسامير", { never_count: true })] });
    return Promise.reject(new Error("unexpected " + url));
  });
  // p4 has 6 here against a point of 10, and the server says all branches have enough; p5 has 1, no point.
  state.post.mockImplementation((url: string) => url.startsWith("/stock/balance/bulk")
    ? Promise.resolve({ p1: 0, p2: 0, p3: 0, p4: 6, p5: 1 }) : Promise.resolve({ ok: true, updated_count: 1 }));
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={qc}>{ui}</QueryClientProvider></MemoryRouter>);
}

beforeEach(() => {
  useAuth.setState({ user: { id: "u1", role: "manager", is_manager: true, permissions: ["inventory"] }, tenant: { id: "t1", slug: "x", name: "x" } } as never);
  useI18nStore.setState({ locale: "ar" });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("stockStatus", () => {
  it("is what the server says of the product, not the branch's quantity against a number", () => {
    expect(stockStatus({}, true, LOW[0])).toBe("low_stock");
    expect(stockStatus({}, true, LOW[1])).toBe("out_of_stock");
    expect(stockStatus({}, true, OUT)).toBe("out_here");
    expect(stockStatus({}, true, undefined)).toBe("in_stock");
  });

  it("claims nothing where the branch hasn't counted, not even of a product low elsewhere", () => {
    expect(stockStatus({}, false, LOW[0])).toBe("uncounted");
    expect(stockStatus({ never_count: true }, false, undefined)).toBe("never_count");
    expect(stockStatus({ kind: "service" }, false, undefined)).toBe("service");
  });
});

describe("the home's cards", () => {
  it.each([["ar", "محتاجين توريد"], ["en", "products to restock"]] as const)("count only what is low (%s)", async (locale, words) => {
    useI18nStore.setState({ locale });
    const { container } = mount(<LowStockCount />);
    await screen.findByText(words);
    expect(container.querySelector(".text-3xl")?.textContent).toBe("2");
  });

  it.each([["ar", "ماوس", "من 3 في كل الفروع"], ["en", "Mouse", "of 3 in all branches"]] as const)(
    "list what is low with the branch's quantity beside the total (%s)", async (locale, name, total) => {
      useI18nStore.setState({ locale });
      mount(<LowStock />);
      const item = (await screen.findByText(name)).closest("li")!;
      expect(item.textContent).toContain(total);
      expect(screen.queryByText(/شاشة|Screen/)).toBeNull();
    });

  it.each([[1, "صنف محتاج توريد", "product to restock"], [3, "أصناف محتاجة توريد", "products to restock"], [11, "صنف محتاجين توريد", "products to restock"]] as const)(
    "words the count for its number (%i)", async (n, ar, en) => {
      for (const [locale, words] of [["ar", ar], ["en", en]] as const) {
        useI18nStore.setState({ locale });
        mount(<LowStockCount />, Array.from({ length: n }, (_, i) => ({ ...LOW[0], product_id: `p${i}` })));
        await screen.findByText(words);
        cleanup();
      }
    });

  it("say all is well when a product is only out in this branch", async () => {
    const { container } = mount(<LowStockCount />, [OUT]);
    expect(screen.queryByText("المخزون متزن بالكامل ✓")).toBeNull(); // not before the answer
    await waitFor(() => expect(container.querySelector(".text-3xl")?.textContent).toBe("0"));
    expect(screen.getByText("المخزون متزن بالكامل ✓")).toBeTruthy();
  });
});

describe("the inventory page", () => {
  it.each([
    ["who sends goods between branches", ["inventory", "operations"], "/inventory/transfers/new?to=w1&product=p3"],
    ["who only has the stock", ["inventory"], "/inventory/adjustments"],
  ])("counts only what is low in the badge, and lists what is out here apart, with a transfer for %s", async (_, permissions, to) => {
    useAuth.setState({ user: { id: "u1", role: "manager", is_manager: true, permissions } } as never);
    mount(<InventoryPage />);
    const tab = await screen.findByRole("button", { name: /نواقص المخزون/ });
    await waitFor(() => expect(tab.textContent).toContain("2"));
    fireEvent.click(tab);
    const low = await screen.findByRole("region", { name: "نواقص المخزون" });
    expect(within(low).getByText("ماوس")).toBeTruthy();
    expect(within(low).queryByText("شاشة")).toBeNull();
    const out = screen.getByRole("region", { name: "خلص في الفرع ده" });
    expect(within(out).getByText("شاشة").closest("tr")!.textContent).toContain("40");
    expect(within(out).getByRole("link", { name: /تحويل/ }).getAttribute("href")).toContain(to);
  });

  it.each([
    ["ar", { ماوس: "وصل لحد الطلب", كيبورد: "نفد الرصيد", شاشة: "خلص في الفرع ده", كابل: "متوفر", سماعة: "متوفر", تركيب: "خدمة", "كابل شحن": "لسه ما اتجردش", مسامير: "ما بيتعدّش" }],
    ["en", { ماوس: "At reorder point", كيبورد: "Out of stock", شاشة: "Out in this branch", كابل: "In stock", سماعة: "In stock", تركيب: "Service", "كابل شحن": "Not counted yet", مسامير: "Never counted" }],
  ] as const)("marks each product in the table by the same rule (%s)", async (locale, marks) => {
    useI18nStore.setState({ locale });
    mount(<InventoryPage />);
    for (const [name, mark] of Object.entries(marks)) {
      const tr = (await screen.findByText(name)).closest("tr")!;
      await waitFor(() => expect(tr.textContent).toContain(mark));
    }
  });

  it("asks the server for a state, among all the products and from the first page", async () => {
    mount(<InventoryPage />);
    await screen.findByText("ماوس");
    fireEvent.change(screen.getByLabelText("الحالة"), { target: { value: "out_of_stock" } });
    const branch = state.get.mock.calls.find(([url]) => url === "/stock/valuation")![1].warehouse_id;
    await waitFor(() => expect(state.get).toHaveBeenCalledWith("/products", expect.objectContaining({ stock_state: "out_of_stock", warehouse_id: branch, page: 1 })));
  });

  it("shows no quantity and no value where the branch hasn't counted", async () => {
    mount(<InventoryPage />);
    const cells = (await screen.findByText("كابل شحن")).closest("tr")!.querySelectorAll("td");
    await waitFor(() => expect(cells[7].textContent).toBe("لسه ما اتجردش"));
    // Two texts in the quantity's cell: the dash, and on a phone, where the mark is out of sight, the reason.
    expect([cells[2].textContent, cells[6].textContent]).toEqual(["—لسه ما اتجردش", "—"]);
  });

  it("clears a reorder point with 0, which it saved as 5, and shows none as none", async () => {
    mount(<InventoryPage />);
    const tr = (await screen.findByText("سماعة")).closest("tr")!;
    expect(within(tr).getByText("مفيش حد")).toBeTruthy();
    fireEvent.click(within(tr).getByRole("checkbox"));
    const point = await screen.findByLabelText("حد إعادة الطلب الجديد:");
    const save = screen.getByRole("button", { name: "تطبيق حد إعادة الطلب للمحدد" }) as HTMLButtonElement;
    fireEvent.change(point, { target: { value: "" } });
    expect(save.disabled).toBe(true);
    fireEvent.change(point, { target: { value: "0" } });
    fireEvent.click(save);
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/products/bulk-reorder-level", { product_ids: ["p5"], reorder_level: 0 }));
  });
});
