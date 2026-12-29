// @vitest-environment jsdom
// Receiving goods on a phone: the quantity and the cost are both there to fill, the only safe is not asked
// for, and a button that is off says what it waits for.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, post: state.post } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: null }) }));

import type { PurchaseDetail } from "../api";
import { ReceiveModal } from "../components/ReceiveModal";

const ORDER = { id: "o1", po_number: "PO-000001", status: "draft", amount_paid: "0", prices_include_vat: false,
  items: [{ id: "l1", product_id: "p1", product_name: "كابل نحاس", unit: "لفة", qty_ordered: "10", qty_remaining: "10", unit_cost: "1250.5" }] } as unknown as PurchaseDetail;
const SAFE = { id: "s1", name: "الخزنة الرئيسية", safe_type: "main" };

function show(safes: unknown[]) {
  state.get.mockImplementation((url: string) => Promise.resolve(url === "/safes" ? safes : url === "/wallets" ? [] : { vat_registered: false }));
  state.post.mockResolvedValue({ receipt_number: "GR-1", status: "received" });
  render(<QueryClientProvider client={new QueryClient()}><ReceiveModal order={ORDER} onClose={() => {}} /></QueryClientProvider>);
}
const confirm = () => screen.getByRole("button", { name: "تأكيد الاستلام" }) as HTMLButtonElement;

describe("receiving goods on a phone", () => {
  beforeEach(() => { vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(342); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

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
});
