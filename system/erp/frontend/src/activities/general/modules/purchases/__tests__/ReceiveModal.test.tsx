// @vitest-environment jsdom
// Receiving goods on a phone: the quantity and the cost are both there to fill, the only safe is not asked
// for, and a button that is off says what it waits for.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, post: state.post } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: null }) }));

import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import type { PurchaseDetail } from "../api";
import { ReceiveModal } from "../components/ReceiveModal";

const ORDER = { id: "o1", po_number: "PO-000001", status: "draft", supplier_id: "u1", amount_paid: "0", prices_include_vat: false,
  items: [{ id: "l1", product_id: "p1", product_name: "كابل نحاس", unit: "لفة", qty_ordered: "10", qty_remaining: "10", unit_cost: "1250.5" }] } as unknown as PurchaseDetail;
const SAFE = { id: "s1", name: "الخزنة الرئيسية", safe_type: "main" };

function show(safes: unknown[], line = {}) {
  state.get.mockImplementation((url: string) => Promise.resolve(url === "/safes" ? safes : url === "/wallets" ? [] : { vat_registered: false }));
  state.post.mockResolvedValue({ receipt_number: "GR-1", status: "received" });
  render(<QueryClientProvider client={new QueryClient()}><ReceiveModal order={{ ...ORDER, items: ORDER.items.map((i) => ({ ...i, ...line })) }} onClose={() => {}} /></QueryClientProvider>);
}
const confirm = () => screen.getByRole("button", { name: "تأكيد الاستلام" }) as HTMLButtonElement;

describe("receiving goods on a phone", () => {
  beforeEach(() => { vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(342); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); useI18nStore.getState().setLocale("ar"); });

  it("has the quantity and the cost of each product without a table", async () => {
    show([SAFE]);
    expect(((await screen.findByLabelText("الكمية المستلمة من كابل نحاس")) as HTMLInputElement).value).toBe("10");
    expect((screen.getByLabelText("تكلفة كابل نحاس") as HTMLInputElement).value).toBe("1250.5");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("pays from the only safe", async () => {
    show([SAFE]);
    fireEvent.change(await screen.findByLabelText("المدفوع الآن (ج.م)"), { target: { value: "500" } });
    await waitFor(() => expect(confirm().disabled).toBe(false));
    fireEvent.click(confirm());
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/purchases/o1/receive", expect.objectContaining({ amount_paid: "500", safe_id: "s1", wallet_id: null })));
  });

  it("says that the safe is missing when there are two", async () => {
    show([SAFE, { ...SAFE, id: "s2", name: "خزنة الفرع" }]);
    fireEvent.change(await screen.findByLabelText("المدفوع الآن (ج.م)"), { target: { value: "500" } });
    expect(screen.getByText("اختار الفلوس خارجة من أنهي خزنة أو محفظة").id).toBe(confirm().getAttribute("aria-describedby"));
    expect(confirm().disabled).toBe(true);
    await screen.findByRole("option", { name: "خزنة الفرع" });
    fireEvent.change(screen.getByLabelText("دُفع من *"), { target: { value: "safe:s2" } });
    expect(confirm().disabled).toBe(false);
  });
  it("says before pressing that the safe holds less, as the server would refuse it", async () => {
    show([{ ...SAFE, balance: "300.00" }]);
    fireEvent.change(await screen.findByLabelText("المدفوع الآن (ج.م)"), { target: { value: "500" } });
    const why = await screen.findByRole("alert");
    expect(why.textContent).toContain("300.00");
    expect(confirm().disabled).toBe(true);
    expect(confirm().getAttribute("aria-describedby")).toBe(why.id);
    // The name is kept apart from the balance beside it.
    expect(screen.getByRole("option", { name: /الخزنة الرئيسية/ }).textContent).toMatch(/^\u2068الخزنة الرئيسية\u2069 — /);
    fireEvent.change(screen.getByLabelText("المدفوع الآن (ج.م)"), { target: { value: "300" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(confirm().disabled).toBe(false);
  });

  it.each([342, 900])("takes a price nobody knows yet for later, and a 0 as goods that came for nothing, %i px wide", async (width) => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width);
    show([SAFE], { unit_cost: null });
    const price = (await screen.findByLabelText("تكلفة كابل نحاس")) as HTMLInputElement;
    expect(price.value).toBe("");
    expect(price.getAttribute("aria-invalid")).toBeNull();
    expect(screen.getByText("السعر لسه مش معروف")).toBeTruthy();
    expect(screen.getByText(/^اللي سعره لسه مش معروف هيدخل المخزن/)).toBeTruthy();
    fireEvent.click(confirm());
    await waitFor(() => expect(state.post.mock.calls[0][1].items).toEqual([{ item_id: "l1", qty_received: "10", price_later: true, batch_number: null, expiry_date: null }]));
    cleanup();
    show([SAFE], { unit_cost: null });
    fireEvent.change(await screen.findByLabelText("تكلفة كابل نحاس"), { target: { value: "0" } });
    expect(screen.getByText("ببلاش (هدية من المورد)")).toBeTruthy();
    expect(screen.queryByText(/لسه مش معروف/)).toBeNull();
    fireEvent.click(confirm());
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/purchases/o1/receive", expect.objectContaining({ items: [expect.objectContaining({ unit_cost: "0" })] })));
  });

  it("asks which quantity was meant when it reads two ways, on a phone too", async () => {
    show([SAFE], { unit: "كجم" });
    fireEvent.change(await screen.findByLabelText("الكمية المستلمة من كابل نحاس"), { target: { value: "1,250" } });
    expect(screen.getByText(/اختار كمية «كابل نحاس»/)).toBeTruthy();
    expect(confirm().disabled).toBe(true);
  });

  it.each([342, 900])("is all in English on an English screen, %i px wide", async (width) => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width);
    useI18nStore.getState().setLocale("en");
    show([{ ...SAFE, name: "Main safe" }, { ...SAFE, id: "s2", name: "Branch safe" }]);
    fireEvent.change(await screen.findByLabelText("Paid now (EGP)"), { target: { value: "500" } });
    fireEvent.change(screen.getByLabelText("Quantity received of كابل نحاس"), { target: { value: "11" } });
    expect(screen.getByRole("dialog", { name: "Receive goods — PO-000001" })).toBeTruthy();
    expect(screen.getByText(/more than what is left \(10\), Choose the safe or wallet/)).toBeTruthy();
    expect(arabicShown(document.body, ["كابل نحاس"]).filter((x) => !x.startsWith("The quantity of “كابل نحاس”"))).toEqual([]);
  });
});
