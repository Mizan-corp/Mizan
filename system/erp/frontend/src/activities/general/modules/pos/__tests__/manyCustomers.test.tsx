// @vitest-environment jsdom
// A shop with more customers than the server sends at once: one past them is found, and sold to on account, at both tills.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
const kept = vi.hoisted(() => new Map<string, unknown>());
vi.mock("@/lib/sound", async (real) => ({ ...(await real<object>()), sound: new Proxy({}, { get: () => () => {} }) }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("@app/lib/deviceStore", async (real) => ({ ...(await real<object>()), kvGet: async (k: string) => kept.get(k), kvSet: async (k: string, v: unknown) => void kept.set(k, v) }));
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), checkout: async (_: unknown, __: boolean, send: () => Promise<unknown>) => ({ id: "1", recorded: await send() }) }));

import { ToastProvider } from "@/components/ui";
import { useConnection } from "@app/lib/connection";
import { CustomerPick } from "../components/CustomerPick";
import { PAGE, useCustomers } from "../customers";
import PosPage from "../PosPage";
import TillPage from "../screens/TillPage";

const FIRST = Array.from({ length: PAGE }, (_, i) => ({ id: `c${i}`, name: `عميل ${i}`, phone: null, balance: "0", credit_limit: null }));
const FAR = { id: "far", name: "ياسر الحداد", phone: "0100 555 0177", balance: "120.00", credit_limit: null };
const TEA = { id: "tea", name: "شاي", barcode: "tea", unit: "قطعة", retail_price: "45.00", wholesale_price: "0", current_qty: "50", extra: {} };
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: [TEA] }, "/pos/settings": { values: {} }, "/wallets": [], "/sales/receipt/blank": { page: "", units: {}, words: {} }, "/sales/discount-limit": { percent: "50" },
  "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} }, "/customers?ids=far": [{ ...FAR, balance: "150.00" }],
};

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: /1024|fine/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  useConnection.setState({ reachable: true });
  api.get.mockImplementation(async (path: string, q?: { search?: string }) => {
    if (path.startsWith("/pos/scan/")) return { product: TEA, qty: "1", available: "50" };
    if (path === "/customers") return !q?.search ? FIRST : ["ياسر", "01005550177"].includes(q.search) ? [FAR] : [];
    return ANSWERS[path] ?? null;
  });
  api.post.mockResolvedValue({ id: "1", invoice_number: "INV-1", items: [], payments: [] });
});
afterEach(() => { cleanup(); kept.clear(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

const show = (page: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider>{page}</ToastProvider></MemoryRouter></QueryClientProvider>);
const press = async (name: string | RegExp, role = "button") => { const el = await screen.findByRole(role, { name }); await act(async () => { fireEvent.click(el); }); };
const look = async (typed: string) => fireEvent.change(await screen.findByLabelText("اسم العميل أو رقمه"), { target: { value: typed } });
const sold = async () => { await waitFor(() => expect(api.post).toHaveBeenCalledWith("/sales", expect.anything(), expect.anything())); return api.post.mock.calls.find(([path]) => path === "/sales")![1]; };

describe("a customer past the first page is sold to on account", () => {
  it("at today's till", async () => {
    show(<PosPage />);
    const box = await screen.findByPlaceholderText(/باركود/);
    fireEvent.change(box, { target: { value: "tea" } }); fireEvent.keyDown(box, { key: "Enter" });
    await screen.findByLabelText("كمية شاي");
    fireEvent.keyDown(window, { key: "F2" });
    await screen.findByRole("dialog", { name: "إتمام الدفع والمحاسبة" });
    await press("بيع آجل (على الحساب)", "radio");
    await look("ياسر");
    await press(/ياسر الحداد.*عليه 120/);
    expect(await screen.findByRole("button", { name: /ياسر الحداد.*غيّر/ })).toBeTruthy();
    await press(/^تأكيد الفاتورة/);
    expect(await sold()).toMatchObject({ customer_id: "far", is_credit: true });
  }, 30_000);

  it("at the new till", async () => {
    show(<TillPage />);
    const box = await screen.findByLabelText("امسح أو ابحث");
    await act(async () => { fireEvent.change(box, { target: { value: "tea" } }); fireEvent.keyDown(box, { key: "Enter" }); });
    await waitFor(() => expect(within(screen.getByRole("list", { name: "الفاتورة" })).getAllByRole("listitem")).toHaveLength(1));
    await press("آجل", "radio");
    await look("01005550177");
    await press(/ياسر الحداد.*عليه 120/);
    await press(/^سجّل على الحساب/);
    expect(await sold()).toMatchObject({ customer_id: "far", is_credit: true });
  }, 30_000);

  it("part of it into his branch's wallet: another branch's isn't among the ways, and the rest is on his account", async () => {
    ANSWERS["/wallets"] = [{ id: "d", name: "فودافون الدقي", warehouse_id: "b2", branch: "الدقي" }, { id: "v", name: "فودافون الفرع", warehouse_id: "b", branch: "الفرع" }];
    show(<TillPage />);
    const box = await screen.findByLabelText("امسح أو ابحث");
    await act(async () => { fireEvent.change(box, { target: { value: "tea" } }); fireEvent.keyDown(box, { key: "Enter" }); });
    await waitFor(() => expect(within(screen.getByRole("list", { name: "الفاتورة" })).getAllByRole("listitem")).toHaveLength(1));
    await press("قسّم الدفع");
    fireEvent.change(await screen.findByLabelText("فودافون الفرع"), { target: { value: "20" } });
    expect(screen.queryByLabelText("فودافون الدقي")).toBeNull();
    await act(async () => { fireEvent.click(screen.getAllByRole("button", { name: "سجّل الباقي آجل" })[0]); }); // and it asks whose
    await look("ياسر");
    await press(/ياسر الحداد.*عليه 120/);
    await press(/^(تم الدفع|سجّل على الحساب)/);
    ANSWERS["/wallets"] = [];
    const sale = await sold();
    expect(sale).toMatchObject({ customer_id: "far" });
    expect(sale.payments).toContainEqual(expect.objectContaining({ method: "wallet", amount: "20.00", wallet_id: "v" }));
  }, 30_000);
});

describe("the list on the device", () => {
  let list: { id: string; balance: string }[] = [];
  const onPick = vi.fn();
  function Pick({ sold = [] }: { sold?: string[] }) {
    const customers = useCustomers(true, sold);
    list = customers.data ?? [];
    return <CustomerPick customers={customers.data} onRetry={() => {}} picked={null} onPick={onPick} />;
  }

  it("says there are more, keeps the one that was chosen with what he owes now, and finds him with no connection", async () => {
    show(<Pick />);
    expect(await screen.findByText("فيه عملاء تاني. اكتب الاسم أو الرقم.")).toBeTruthy();
    await look("ياسر");
    await press(/ياسر/);
    await waitFor(() => expect(onPick).toHaveBeenCalledWith(FAR));
    expect(list.at(-1)).toMatchObject({ id: "far", balance: "120.00" });
    // He is kept as the first page is: for this account, and gone when its answers go (forgetAnswers).
    expect([...kept.keys()]).toHaveLength(2);
    expect([...kept.keys()].every((k) => k.startsWith("u1|"))).toBe(true);

    cleanup(); show(<Pick />); // the till opened again
    await waitFor(() => expect(list.at(-1)).toMatchObject({ id: "far", balance: "150.00" }));
    act(() => useConnection.setState({ reachable: false }));
    await look("ياسر");
    expect(await screen.findByRole("button", { name: /ياسر/ })).toBeTruthy();
    expect(screen.getByText("دول المحفوظين على الجهاز بس. الباقي محتاج نت.")).toBeTruthy();
    await look("نهى");
    expect(screen.getByText("مش من المحفوظين على الجهاز، والباقي محتاج نت.")).toBeTruthy();
  }, 30_000);

  it("a held sale's customer is asked for, wherever he is in the list", async () => {
    show(<Pick sold={["c1", "far"]} />);
    await waitFor(() => expect(list.at(-1)).toMatchObject({ id: "far", balance: "150.00" }));
    expect(api.get.mock.calls.filter(([path]) => String(path).startsWith("/customers?"))).toHaveLength(1);
  });
});
