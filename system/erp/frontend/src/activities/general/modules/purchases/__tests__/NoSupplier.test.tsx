// @vitest-environment jsdom
// An order without a supplier: it is paid in full, or a supplier is chosen, and no page speaks of an account nobody has.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), finance: true }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, post: state.post } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (what: string) => what !== "finance" || state.finance, user: null }) }));

import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import type { PurchaseDetail } from "../api";
import { ChooseSupplierModal } from "../components/ChooseSupplierModal";
import { ReceiveModal } from "../components/ReceiveModal";

const ORDER = { id: "o1", po_number: "PO-001055", status: "draft", supplier_id: null, amount_paid: "0", prices_include_vat: false, owed_to_nobody: "73.25",
  items: [{ id: "l1", product_id: "p1", product_name: "كابل نحاس", unit: "لفة", qty_ordered: "5", qty_remaining: "5", unit_cost: "16.75" }] } as unknown as PurchaseDetail;

function show(what: "receive" | "choose", order = {}, held?: string) {
  state.get.mockImplementation((url: string) => Promise.resolve(
    url === "/safes" ? [{ id: "s1", name: "الخزنة الرئيسية", safe_type: "main", balance: held }, { id: "s2", name: "خزنة الفرع", safe_type: "main" }]
    : url === "/suppliers" ? { items: [{ id: "u1", name: "النور للكابلات" }] } : url === "/wallets" ? [] : { vat_registered: false }));
  state.post.mockImplementation((url: string) => Promise.resolve(url === "/suppliers" ? { id: "u2" } : { receipt_number: "GR-1", status: "received", supplier_name: "س", added: "73.25" }));
  const po = { ...ORDER, ...order };
  render(<QueryClientProvider client={new QueryClient()}>
    {what === "receive" ? <ReceiveModal order={po} onClose={() => {}} /> : <ChooseSupplierModal order={po} onClose={() => {}} />}
  </QueryClientProvider>);
}
const confirm = (name = "تأكيد الاستلام") => screen.getByRole("button", { name }) as HTMLButtonElement;
const pick = async (label: string, option: string, value: string) => {
  await screen.findByRole("option", { name: option });
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};
const supplier = async (name: string, label = "المورد") => {
  fireEvent.click(screen.getByLabelText(label));
  fireEvent.click(await screen.findByRole("option", { name }));
};
const sent = (path: string) => state.post.mock.calls.filter(([url]) => url === path).map(([, body]) => body);

describe("receiving without a supplier", () => {
  beforeEach(() => { state.finance = true; });
  afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.getState().setLocale("ar"); });

  it("asks for a price nobody typed, unless a supplier can be owed for it later", async () => {
    show("receive", { items: ORDER.items.map((i) => ({ ...i, unit_cost: null })) });
    const price = await screen.findByLabelText("تكلفة كابل نحاس");
    expect(price.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(confirm().getAttribute("aria-describedby")!)!.textContent).toContain("اكتب سعر «كابل نحاس»، أو 0 لو ببلاش (هدية من المورد)");
    expect(confirm().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "على حساب مورد" }));
    expect(price.getAttribute("aria-invalid")).toBeNull();
    expect(screen.getByText("السعر لسه مش معروف")).toBeTruthy();
  });

  it("pays all of it from the safe chosen, whatever it comes to", async () => {
    show("receive");
    expect(screen.queryByText(/حساب المورد/)).toBeNull();
    expect(screen.queryByLabelText("المدفوع الآن (ج.م)")).toBeNull();
    expect(confirm().disabled).toBe(true);
    await pick("دُفع من *", "خزنة الفرع", "safe:s2");
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toEqual([expect.objectContaining({ pay_all: true, safe_id: "s2" })]));
    expect(sent("/purchases/o1/receive")[0]).not.toHaveProperty("supplier_id");
  });

  it("says before pressing that the safe holds less than the goods cost", async () => {
    show("receive", {}, "50.00");
    await pick("دُفع من *", "خزنة الفرع", "safe:s1");
    expect((await screen.findByRole("alert")).textContent).toMatch(/50\.00.*83\.75/);
    expect(confirm().disabled).toBe(true);
  });

  it("puts the rest on the account of the supplier chosen", async () => {
    show("receive");
    fireEvent.click(screen.getByRole("button", { name: "على حساب مورد" }));
    expect(confirm().disabled).toBe(true);
    expect(document.getElementById(confirm().getAttribute("aria-describedby")!)?.textContent).toBe("اختار المورد");
    await supplier("النور للكابلات");
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toEqual([expect.objectContaining({ supplier_id: "u1", amount_paid: "0" })]));
    expect(sent("/suppliers")).toEqual([]);
  });

  it("adds a supplier by name once, and never one the shop has", async () => {
    show("receive");
    fireEvent.click(screen.getByRole("button", { name: "على حساب مورد" }));
    await supplier("مورد جديد");
    const name = screen.getByLabelText("اسم المورد الجديد");
    fireEvent.change(name, { target: { value: "  " } });
    expect(confirm().disabled).toBe(true);
    fireEvent.change(name, { target: { value: "الأمانة" } });
    state.post.mockImplementationOnce(() => Promise.resolve({ id: "u2" })).mockImplementationOnce(() => Promise.reject(new Error("لا اتصال")));
    fireEvent.click(confirm());
    await screen.findByText("لا اتصال");
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toHaveLength(2));
    expect(sent("/suppliers")).toEqual([{ name: "الأمانة" }]);
    expect(sent("/purchases/o1/receive")[1]).toMatchObject({ supplier_id: "u2" });
  });

  it.each(["أحمد للورق", "احمد  للورق"])("finds the shop's own supplier far past the first page, typed «%s», and adds nobody", async (typed) => {
    const shop = [...Array.from({ length: 509 }, (_, i) => ({ id: `u${i + 1}`, name: `مورد ${i + 1}` })), { id: "u510", name: "أحمد للورق" }];
    const folded = (s: string) => s.replace(/أ/g, "ا"); // as the server's search reads it (test_find_customers.py)
    const open = () => {
      show("receive");
      const others = state.get.getMockImplementation()!;
      state.get.mockImplementation((url: string, params: { search: string; page_size: number }) => url !== "/suppliers" ? others(url, params)
        : Promise.resolve({ items: shop.filter((s) => folded(params.search).split(/\s+/).every((word) => folded(s.name).includes(word))).slice(0, params.page_size) }));
      fireEvent.click(screen.getByRole("button", { name: "على حساب مورد" }));
    };
    // Through «مورد جديد», as somebody does who doesn't see the name in the list.
    open();
    fireEvent.click(screen.getByLabelText("المورد"));
    await screen.findByRole("option", { name: "مورد 1" });
    expect(screen.queryByRole("option", { name: "أحمد للورق" })).toBeNull();
    fireEvent.click(screen.getByRole("option", { name: "مورد جديد" }));
    fireEvent.change(screen.getByLabelText("اسم المورد الجديد"), { target: { value: typed } });
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toEqual([expect.objectContaining({ supplier_id: "u510" })]));
    // And by typing it where the supplier is chosen.
    cleanup();
    open();
    fireEvent.change(screen.getByLabelText("المورد"), { target: { value: typed } });
    fireEvent.click(await screen.findByRole("option", { name: "أحمد للورق" }));
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toHaveLength(2));
    expect(sent("/purchases/o1/receive")[1]).toMatchObject({ supplier_id: "u510" });
    expect(sent("/suppliers")).toEqual([]);
  });

  it("tells who may not pay why, and takes the goods on a supplier's account", async () => {
    state.finance = false;
    show("receive");
    expect((screen.getByRole("button", { name: "اتدفعت كلها" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("button", { name: "على حساب مورد" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(/«اتدفعت كلها» بيختارها اللي معاه صلاحية المالية/)).toBeTruthy();
    expect(screen.queryByLabelText("المدفوع الآن (ج.م)")).toBeNull();
    await supplier("مورد جديد");
    fireEvent.change(screen.getByLabelText("اسم المورد الجديد"), { target: { value: "النور  للكابلات" } });
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toEqual([expect.objectContaining({ supplier_id: "u1", amount_paid: "0" })]));
    expect(sent("/suppliers")).toEqual([]);
  });

  it("asks nothing new of an order with a supplier", async () => {
    show("receive", { supplier_id: "u1" });
    expect(screen.queryByText("اتدفع تمنها إزاي؟")).toBeNull();
    expect(screen.getByText(/يُضاف قدرها إلى حساب المورد/)).toBeTruthy();
    fireEvent.click(confirm());
    await waitFor(() => expect(sent("/purchases/o1/receive")).toEqual([expect.objectContaining({ amount_paid: "0" })]));
  });

  it.each(["receive", "choose"] as const)("is all in English on an English screen: %s", async (what) => {
    useI18nStore.getState().setLocale("en");
    show(what);
    if (what === "receive") fireEvent.click(screen.getByRole("button", { name: "On a supplier’s account" }));
    await supplier("New supplier", "Supplier");
    expect(screen.getByLabelText("New supplier’s name")).toBeTruthy();
    expect(arabicShown(document.body, ["كابل نحاس", "لفة", "النور للكابلات", "الخزنة الرئيسية", "خزنة الفرع"])).toEqual([]);
  });

  it("says what goes on the account of the supplier chosen later", async () => {
    show("choose");
    expect(screen.getByText(/73\.25/)).toBeTruthy();
    await supplier("النور للكابلات");
    fireEvent.click(confirm("سجّل على حسابه"));
    await waitFor(() => expect(sent("/purchases/o1/supplier")).toEqual([{ supplier_id: "u1" }]));
  });
});
