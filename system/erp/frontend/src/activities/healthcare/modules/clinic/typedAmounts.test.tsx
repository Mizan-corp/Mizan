// @vitest-environment jsdom
// 33,5 was paid as 33 and 1,234 as 1; in the fee boxes 33,5 became 335, and Arabic digits weren't taken at all.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import LabOrderDialog from "./components/LabOrderDialog";
import RegisterPatientDialog from "./components/RegisterPatientDialog";
import type { Invoice } from "./types";
import { useClinicActions } from "./useClinicActions";

const DOCTORS = [{ id: "d1", full_name: "د. سارة نبيل", role: "طبيب", is_doctor: true }];
const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const show = (ui: React.ReactElement) => {
  get.mockImplementation(async (url: string) => (url === "/stock/warehouses" ? [] : url === "/clinic/clinicians" ? DOCTORS : url === "/settings" ? { currency: "EGP" } : { items: [], total: 0 }));
  post.mockResolvedValue({});
  renderWithQuery(ui);
};

afterEach(() => { cleanup(); get.mockReset(); post.mockReset(); vi.restoreAllMocks(); useAuth.setState({ user: null }); });

const Pay = ({ invoice }: { invoice: Partial<Invoice> }) => {
  const { payInvoice } = useClinicActions();
  return <button onClick={() => payInvoice(invoice as Invoice)}>ادفع</button>;
};
const pay = (answers: (string | null)[], invoice: Partial<Invoice> = { id: "i1", patient_amount: 2000, paid_amount: 0 }) => {
  const prompt = vi.spyOn(window, "prompt");
  for (const a of answers) prompt.mockImplementationOnce(() => a);
  show(<Pay invoice={invoice} />);
  fireEvent.click(screen.getByText("ادفع"));
  return prompt;
};

describe("an amount typed in the clinic", () => {
  it.each([["33,5", 33.5], ["٣٣٫٥", 33.5], ["1,234", 1234], ["1,234.50", 1234.5]])("a payment of %s is %d", async (typed, amount) => {
    pay([typed]);
    await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/invoices/i1/pay", expect.objectContaining({ amount, payment_method: "cash" })));
  });

  it("a payment it can't read is asked for again with what was typed, and nothing is paid", () => {
    const prompt = pay(["33.5 جنيه", null]);
    expect(prompt).toHaveBeenCalledTimes(2);
    expect(prompt.mock.calls[1]).toEqual(["اكتب المبلغ بالأرقام، زي 33.50 (المتبقي: 2000):", "33.5 جنيه"]);
    expect(post).not.toHaveBeenCalled();
  });

  it("0 goes to the server, which says why it can't be paid; an empty answer pays nothing", async () => {
    pay(["0"]);
    await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/invoices/i1/pay", expect.objectContaining({ amount: 0, payment_method: "cash" })));
    cleanup(); post.mockReset();
    pay([""]);
    expect(post).not.toHaveBeenCalled();
  });

  it("offers what is left to the piastre, so accepting it pays it", async () => {
    const prompt = pay(["33.4"], { id: "i1", patient_amount: 100.1, paid_amount: 66.7 });
    expect(prompt.mock.calls[0][1]).toBe("33.4"); // 100.1 - 66.7 is 33.39999999999999 in floating point
    await waitFor(() => expect(post).toHaveBeenCalled());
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

  it("a patient's share is a number up to 100", () => {
    show(<RegisterPatientDialog onClose={() => undefined} />);
    type(/^نسبة التحمل/, "335");
    expect(screen.getByRole("alert").textContent).toBe("اكتب رقم من 0 لـ 100 بس.");
    type(/^نسبة التحمل/, "٣٣٫٥");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
