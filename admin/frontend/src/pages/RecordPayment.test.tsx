// @vitest-environment jsdom
// Recording a payment by hand: what the form asks, what it sends, and what the invoices table says.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "@/lib/api";
import type { Invoice, PaymentQuote, WorkspaceDetail } from "@app/lib/data";

const state = vi.hoisted(() => ({ record: vi.fn(), twoStep: false }));
const PRICE: Record<string, number | null> = { starter: 449, pro: 899, enterprise: null };

vi.mock("@app/lib/data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/lib/data")>()),
  useMe: () => ({ data: { two_step: state.twoStep } }),
  useAction: (fn: (v: unknown) => Promise<unknown>) => ({ mutateAsync: fn, isPending: false }),
  useSetupState: () => ({ data: { setup: { price_egp: 1500, first_shops_free: 5, free_used: 2, already: false } } }),
  usePaymentQuote: (_: string, q: { plan: string; months: number } | null) => ({
    data: q && {
      plan: q.plan, months: q.months, kind: "new", current_plan: "trial", credit_egp: 0, credit_days: 0,
      list_price_egp: PRICE[q.plan] == null ? null : PRICE[q.plan]! * (q.months === 12 ? 10 : q.months),
      period_start: "2026-12-28T10:00:00Z", period_end: "2027-01-27T10:00:00Z",
    },
  }),
  actions: { recordPayment: state.record, voidPayment: vi.fn() },
}));

import { InvoiceTable, paidFor, voidEffect } from "./Billing";
import { RecordPaymentDialog, runsWhen } from "./RecordPayment";

const d = {
  workspace: { id: "w1", name: "محل النور", plan: "trial", status: "active" },
  owner_account: { email: "owner@example.com", email_verified: true },
  invoices: [],
} as unknown as WorkspaceDetail;

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const open = (detail = d) => {
  const onClose = vi.fn();
  render(<RecordPaymentDialog d={detail} onClose={onClose} />);
  return onClose;
};
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const amount = () => (screen.getByLabelText("Paid for the plan (EGP)") as HTMLInputElement).value;
/** The amount settles a moment after the last key. */
const submit = async (total: string) => {
  const button = await screen.findByRole("button", { name: `Record EGP ${total}` });
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  fireEvent.submit(button.closest("form")!);
};

describe("recording a payment", () => {
  it("fills in the list price of the plan and the time", () => {
    open();
    expect(amount()).toBe("449");
    press("Pro");
    expect(amount()).toBe("899");
    press("1 year");
    expect(amount()).toBe("8990");
    type("Paid for the plan (EGP)", "8000");
    press("Starter"); // another plan: its own price again, not what was typed for Pro
    expect(amount()).toBe("4490");
    press("Enterprise");
    expect(amount()).toBe("");
    expect(screen.getByText("Sold by agreement: type what they paid.")).toBeTruthy();
  });

  it("asks for the admin's own proof, then sends the same payment with it", async () => {
    state.record.mockRejectedValueOnce(new ApiError(428, "Confirm")).mockResolvedValueOnce({});
    const onClose = open();
    press("Pro");
    press("Free");
    type("Why it's free", "One of the first 5 shops");
    type("How it was paid", "instapay");
    type("Reference", " FT-1 ");
    await submit("899");
    fireEvent.change(await screen.findByLabelText("Your password"), { target: { value: "Right1234!" } });
    expect(screen.getByText("You're recording EGP 899 for \u2068محل النور\u2069.")).toBeTruthy();
    press("Confirm");
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    const [first, second] = state.record.mock.calls.map(([body]) => body);
    expect(second).toEqual({ ...first, password: "Right1234!" }); // the same key: it can't be recorded twice
    expect(first).toMatchObject({
      id: "w1", plan: "pro", months: 1, amount_egp: 899, setup: { amount_egp: 0, reason: "One of the first 5 shops" },
      method: "instapay", reference: "FT-1", note: undefined,
    });
    expect(first.key).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("brings a refusal back to the form, where it can be fixed", async () => {
    state.record.mockRejectedValueOnce(new ApiError(428, "Confirm")).mockRejectedValueOnce(new ApiError(409, "This reference is already recorded, on INV-9"));
    const onClose = open();
    type("How it was paid", "wallet");
    type("Reference", "FT-1");
    await submit("449");
    fireEvent.change(await screen.findByLabelText("Your password"), { target: { value: "Right1234!" } });
    press("Confirm");
    expect((await screen.findByRole("alert")).textContent).toBe("This reference is already recorded, on INV-9");
    expect(screen.queryByLabelText("Your password")).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("records setup alone, in cash, without a plan or a reference", async () => {
    state.record.mockResolvedValueOnce({});
    open();
    press("Setup only");
    expect(screen.queryByText("For how long")).toBeNull();
    expect(screen.getByText("The plan and its dates stay as they are.")).toBeTruthy();
    type("How it was paid", "cash");
    await submit("1,500");
    await waitFor(() => expect(state.record).toHaveBeenCalled());
    const body = state.record.mock.calls[0][0];
    expect(body).toMatchObject({ setup: { amount_egp: 1500 }, method: "cash", reference: undefined });
    expect(body).not.toHaveProperty("plan");
    expect(body).not.toHaveProperty("amount_egp");
  });

  it("records nothing until the button is pressed, however complete the form is", async () => {
    open();
    type("How it was paid", "cash");
    press("Pro");
    press("1 year");
    press("Paid");
    await screen.findByRole("button", { name: "Record EGP 10,490" });
    expect(state.record).not.toHaveBeenCalled();
  });

  it("says who gets the receipt, and when nobody does", () => {
    open();
    expect(screen.getByText(/gets the receipt at owner@example.com/)).toBeTruthy();
    cleanup();
    open({ ...d, owner_account: { ...d.owner_account!, email_verified: false } });
    expect(screen.getByText(/No receipt is emailed/)).toBeTruthy();
  });
});

describe("when it runs", () => {
  const q: PaymentQuote = {
    plan: "pro", months: 1, list_price_egp: 899, kind: "new", current_plan: "starter", credit_egp: 0, credit_days: 0,
    period_start: "2027-01-10T10:00:00Z", period_end: "2027-02-09T10:00:00Z",
  };
  it("is said for each case", () => {
    expect(runsWhen(q)).toBe("Pro from today to 9 Feb 2027.");
    expect(runsWhen({ ...q, kind: "renewal" })).toBe("Pro from 10 Jan 2027, when the current period ends, to 9 Feb 2027.");
    expect(runsWhen({ ...q, plan: "starter", current_plan: "pro", kind: "downgrade" })).toBe("Pro stays until 10 Jan 2027, then Starter to 9 Feb 2027.");
    expect(runsWhen({ ...q, kind: "upgrade", credit_days: 12, credit_egp: 361.5 })).toContain("12 extra days for what's left of Starter (EGP 361.50)");
  });
});

const invoice: Invoice = {
  ref: "INV-1", plan: "pro", cycle: "monthly", months: 1, items: [], amount_egp: 899, status: "paid", method: "instapay", reference: "FT-1",
  period_start: "2026-12-28T10:00:00Z", period_end: "2027-01-27T10:00:00Z", notes: null, voided_at: null, void_reason: null, cant_void: null,
  back_to: { plan: "trial", until: "2027-01-06T10:00:00Z" }, created_at: "2026-12-28T10:00:00Z", paid_at: "2026-12-28T10:00:00Z",
};

describe("the invoices table", () => {
  const table = (...invoices: Invoice[]) => render(<MemoryRouter><InvoiceTable invoices={invoices} /></MemoryRouter>);

  it("names what was paid for", () => {
    expect([{}, { months: 6 }, { months: 12 }, { months: 24 }, { months: 0 }, { months: null, cycle: "annual" }, { months: null, method: "complimentary" }]
      .map((over) => paidFor({ ...invoice, ...over })))
      .toEqual(["Pro · 1 month", "Pro · 6 months", "Pro · 1 year", "Pro · 2 years", "Setup by our team", "Pro · yearly", "Pro · complimentary"]);
  });

  it("can't void an older payment, and says why beside the button", () => {
    table({ ...invoice, cant_void: "Recorded before payments could be voided", back_to: null });
    const button = screen.getByRole("button", { name: "Void INV-1" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(document.getElementById(button.getAttribute("aria-describedby")!)!.textContent).toBe("Recorded before payments could be voided");
  });

  it("offers no receipt for a free period, and nothing on a void invoice", () => {
    table({ ...invoice, method: "complimentary", amount_egp: 0, months: null }, { ...invoice, ref: "INV-2", status: "void", void_reason: "wrong shop" });
    expect(screen.queryByRole("button", { name: /receipt/i })).toBeNull();
    expect(screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Void INV-1"]);
    expect(screen.getByText("wrong shop")).toBeTruthy();
  });

  it("says what voiding goes back to", () => {
    const now = Date.parse("2026-12-30T10:00:00Z");
    expect(voidEffect(invoice, now)).toBe("The workspace goes back to its trial, until 6 Jan 2027.");
    expect(voidEffect(invoice, Date.parse("2027-01-10T10:00:00Z"))).toBe("The workspace goes back to its trial, which ended on 6 Jan 2027: it becomes read-only.");
    expect(voidEffect({ months: 1, back_to: { plan: "pro", until: null } }, now)).toBe("The workspace goes back to Pro, with no end date.");
    expect(voidEffect({ months: 0, back_to: null }, now)).toBe("The plan and its dates stay as they are.");
  });
});
