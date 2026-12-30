// @vitest-environment jsdom
// 33,5 was paid as 33 and 1,234 as 1; in the fee boxes 33,5 became 335, and Arabic digits weren't taken at all.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import LabOrderDialog from "./components/LabOrderDialog";
import PayInvoiceDialog from "./components/PayInvoiceDialog";
import RegisterPatientDialog from "./components/RegisterPatientDialog";
import type { Invoice } from "./types";
import { useClinicActions } from "./useClinicActions";

const DOCTORS = [{ id: "d1", full_name: "د. سارة نبيل", role: "طبيب", is_doctor: true }];
const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const show = (ui: React.ReactElement) => {
  get.mockImplementation(async (url: string, sent?: { warehouse_id?: string }) => (url === "/stock/warehouses" ? []
    : url === "/clinic/drawer" ? { branch: "المعادي", open: sent?.warehouse_id !== "closed" }
    : url === "/safes" ? [{ id: "s1", name: "الخزنة", safe_type: "permanent" }, { id: "s2", name: "البنك", safe_type: "bank" }] : url === "/wallets" ? []
    : url === "/clinic/clinicians" ? DOCTORS : url === "/settings" ? { currency: "EGP" } : { items: [], total: 0 }));
  post.mockResolvedValue({});
  renderWithQuery(ui);
};

afterEach(() => { cleanup(); get.mockReset(); post.mockReset(); close.mockReset(); vi.restoreAllMocks(); useAuth.setState({ user: null }); });

const Pay = ({ invoice }: { invoice: Partial<Invoice> }) => {
  const { payInvoice } = useClinicActions();
  return <PayInvoiceDialog invoice={invoice as Invoice} pay={payInvoice} onClose={close} />;
};
const close = vi.fn();
const pay = async (typed: string | null, invoice: Partial<Invoice> = { id: "i1", patient_amount: 2000, paid_amount: 0 }) => {
  show(<Pay invoice={invoice} />);
  await screen.findByText(/الكاش هيدخل درج ورديتك المفتوحة في/);
  if (typed !== null) type(/^المبلغ للدفع/, typed);
  const send = screen.getByRole<HTMLButtonElement>("button", { name: "تسجيل دفع" });
  fireEvent.click(send);
  return send;
};

describe("an amount typed in the clinic", () => {
  it.each([["33,5", 33.5], ["٣٣٫٥", 33.5], ["1,234", 1234], ["1,234.50", 1234.5]])("a payment of %s is %d", async (typed, amount) => {
    await pay(typed);
    await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/invoices/i1/pay", expect.objectContaining({ amount, payment_method: "cash" })));
    await waitFor(() => expect(close).toHaveBeenCalled());
  });

  it.each(["33.5 جنيه", "0", "", "2000.01"])("«%s» pays nothing, and what was typed stays", async (typed) => {
    expect((await pay(typed)).disabled).toBe(true);
    expect(screen.getByLabelText<HTMLInputElement>(/^المبلغ للدفع/).value).toBe(typed);
    expect(post).not.toHaveBeenCalled();
  });

  it("offers what is left to the piastre, so accepting it pays it", async () => {
    await pay(null, { id: "i1", patient_amount: 100.1, paid_amount: 66.7 }); // 33.39999999999999 in floating point
    await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/invoices/i1/pay", expect.objectContaining({ amount: 33.4 })));
  });

  it("with no shift open in the bill's branch, waits for the safe or the wallet it went into", async () => {
    show(<Pay invoice={{ id: "i1", patient_amount: 50, paid_amount: 0, warehouse_id: "closed" }} />);
    const where = await screen.findByLabelText("استلمت الفلوس في");
    const send = screen.getByRole<HTMLButtonElement>("button", { name: "تسجيل دفع" });
    expect(send.disabled).toBe(true);
    await screen.findByRole("option", { name: "الخزنة" });
    fireEvent.change(where, { target: { value: "safe:s1" } });
    fireEvent.click(send);
    await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/invoices/i1/pay", expect.objectContaining({ amount: 50, safe_id: "s1", wallet_id: null })));
  });

  it("a price is read the same way, and one it can't read stops the form and says so", async () => {
    useAuth.setState({ user: { id: "d1", username: "d1", full_name: "d1", role: "x", permissions: ["clinic:doctor"] } as unknown as User });
    show(<LabOrderDialog patient={{ id: "p1", full_name: "منى السيد" }} onClose={() => undefined} />);
    await screen.findByText("د. سارة نبيل", undefined, { timeout: 4000 });
    type(/^اسم الفحص/, "سكر صائم");
    type(/^القسم/, "كيمياء حيوية سريرية");
    type(/^سعر الفحص/, "33.555");
    expect(screen.getByRole("alert").textContent).toBe("اكتبه بالأرقام، 33.50 مثلًا.");
    fireEvent.click(screen.getByText("إرسال أمر الفحص"));
    expect(post).not.toHaveBeenCalled();
    type(/^سعر الفحص/, "33,5");
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(screen.getByText("إرسال أمر الفحص"));
    await waitFor(() => expect(post.mock.calls[0]?.[1]).toMatchObject({ test_fee: 33.5 }));
  });

  it("the insurer's share is a number up to 100", () => {
    show(<RegisterPatientDialog onClose={() => undefined} />);
    type(/^التأمين بيدفع/, "335");
    expect(screen.getByRole("alert").textContent).toBe("اكتب رقم من 0 لـ 100 بس.");
    type(/^التأمين بيدفع/, "٣٣٫٥");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
