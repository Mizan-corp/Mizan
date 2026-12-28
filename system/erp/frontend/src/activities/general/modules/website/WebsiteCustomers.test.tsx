// @vitest-environment jsdom
// Website tab customers section: the pending one-time codes the merchant reads out,
// the site's customers with their order counts, and one customer's orders on demand.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const state = vi.hoisted(() => ({
  listPendingCodes: vi.fn(),
  listCustomers: vi.fn(),
  customerOrders: vi.fn(),
  senderStatus: vi.fn(),
  deleteCustomer: vi.fn(),
}));

vi.mock("./siteCustomers", () => ({
  createSiteCustomersClient: () => ({
    listPendingCodes: state.listPendingCodes,
    listCustomers: state.listCustomers,
    customerOrders: state.customerOrders,
    senderStatus: state.senderStatus,
    deleteCustomer: state.deleteCustomer,
  }),
}));

import WebsiteCustomers from "./WebsiteCustomers";
import { setUILang } from "@app/platform/site/studio/uiStrings";

const code = {
  id: "c1",
  phone_e164: "+201012345678",
  code: "123456",
  customer_name: "منى",
  attempts: 0,
  created_at: "2026-11-25T12:00:00+00:00",
  expires_at: "2026-11-25T12:05:00+00:00",
  seconds_left: 240,
};

const customer = {
  id: "cu1",
  phone_e164: "+201012345678",
  name: "منى",
  verified_at: "2026-11-25T12:00:00+00:00",
  last_seen_at: "2026-11-25T12:00:00+00:00",
  created_at: "2026-11-20T09:00:00+00:00",
  orders_count: 2,
  last_order_at: "2026-11-25T12:00:00+00:00",
};

const order = {
  id: "o1",
  order_number: "WEB-1001",
  customer_name: "منى",
  customer_phone: "01012345678",
  customer_email: null,
  delivery_type: "delivery",
  delivery_address: "عنوان",
  table_number: null,
  notes: null,
  subtotal: "100.00",
  delivery_fee: "30.00",
  discount_amount: "0.00",
  coupon_code: null,
  total_amount: "130.00",
  status: "confirmed",
  payment_method: "cod",
  payment_status: "unpaid",
  created_at: "2026-11-25T12:00:00+00:00",
  items: [],
};

beforeEach(() => {
  state.senderStatus.mockResolvedValue({ channel: "merchant_visible", state: null, ready: false });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("WebsiteCustomers", () => {
  it("shows a pending code with its phone and the interim label", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("123456")).toBeTruthy();
    expect(screen.getByText("مؤقت")).toBeTruthy();
    expect(screen.getByText("أكواد الدخول المستنية")).toBeTruthy();
    expect(screen.getAllByText("+201012345678").length).toBeGreaterThan(0);
    expect(screen.getByText("4:00")).toBeTruthy();
  });

  it("lists customers with their order count and opens one customer's orders", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    state.customerOrders.mockResolvedValue({ items: [order] });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("العملاء")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "طلبات +201012345678" }));
    await waitFor(() => expect(state.customerOrders).toHaveBeenCalledWith("cu1"));
    expect(await screen.findByText("WEB-1001")).toBeTruthy();
    expect(screen.getByText("مؤكد")).toBeTruthy();
    expect(screen.getByText("130 ج.م")).toBeTruthy();
    // Collapsing drops the order list again.
    fireEvent.click(screen.getByRole("button", { name: "طلبات +201012345678" }));
    await waitFor(() => expect(screen.queryByText("WEB-1001")).toBeNull());
  });

  // ERP-GAPS G3: the panel used fixed names; it now names each order's stage as the shop does.
  it("names each order's stage as the shop named it, in English on an English screen", async () => {
    const stages = [
      { id: "pending", name: "جديد", name_en: "New", kind: "open", hidden: false },
      { id: "confirmed", name: "اتأكد", name_en: "Accepted", kind: "active", hidden: false },
    ];
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    state.customerOrders.mockResolvedValue({ items: [order], stages });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    fireEvent.click(await screen.findByRole("button", { name: "طلبات +201012345678" }));
    expect(await screen.findByText("اتأكد")).toBeTruthy();
    expect(screen.queryByText("مؤكد")).toBeNull();
    cleanup();

    setUILang("en");
    try {
      renderWithQuery(<WebsiteCustomers apiBase="/api" />);
      fireEvent.click(await screen.findByRole("button", { name: "Orders of +201012345678" }));
      expect(await screen.findByText("Accepted")).toBeTruthy();
    } finally {
      setUILang("ar");
    }
  });

  it("says which channel carries codes and when WhatsApp is down", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    state.senderStatus.mockResolvedValue({ channel: "whatsapp", state: "disconnected", ready: false });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("واتساب مش متصل - الأكواد هنا بس")).toBeTruthy();
    expect(screen.getByText("disconnected")).toBeTruthy();
  });

  it("says to read the code out while WhatsApp isn't sending, unless the empty state already does", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true });
    state.listCustomers.mockResolvedValue({ items: [], page: 1, page_size: 50 });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText(/اقرا له الكود من هنا/)).toBeTruthy();
    cleanup();
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("لسه مفيش حسابات عملاء")).toBeTruthy();
    expect(screen.queryByText(/اقرا له الكود من هنا/)).toBeNull();
  });

  it("keeps the panel usable when the sender check fails", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    state.senderStatus.mockRejectedValue(new Error("gateway down"));
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("123456")).toBeTruthy();
    expect(screen.queryByText("واتساب مش متصل - الأكواد هنا بس")).toBeNull();
  });

  it("shows the empty state when there are no codes and no customers", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    state.listCustomers.mockResolvedValue({ items: [], page: 1, page_size: 50 });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("لسه مفيش حسابات عملاء")).toBeTruthy();
  });

  it("shows the retry state on failure and reloads", async () => {
    state.listPendingCodes.mockRejectedValueOnce(new Error("boom"));
    state.listCustomers.mockResolvedValueOnce({ items: [], page: 1, page_size: 50 });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة/ });
    state.listPendingCodes.mockResolvedValueOnce({ items: [code], interim: true });
    state.listCustomers.mockResolvedValueOnce({ items: [customer], page: 1, page_size: 50 });
    fireEvent.click(retry);
    expect(await screen.findByText("123456")).toBeTruthy();
    expect(state.listPendingCodes).toHaveBeenCalledTimes(2);
  });

  // A visitor account is personal data: the merchant can delete it, after a confirmation.
  it("deletes an account only after the dialog confirms, and keeps the others", async () => {
    const other = { ...customer, id: "cu2", phone_e164: "+201099999999", name: "سارة" };
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer, other], page: 1, page_size: 50 });
    state.deleteCustomer.mockResolvedValue({ deleted: true });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    fireEvent.click(await screen.findByRole("button", { name: "احذف حساب +201012345678" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog.textContent).toContain("تحذف حساب العميل ده؟");
    expect(dialog.textContent).toContain("الطلبات هتفضل بالاسم والرقم");
    expect(state.deleteCustomer).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "احذف الحساب" }));
    await waitFor(() => expect(state.deleteCustomer).toHaveBeenCalledWith("cu1"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "احذف حساب +201012345678" })).toBeNull());
    expect(screen.getByRole("button", { name: "احذف حساب +201099999999" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("اتمسح حساب +201012345678");
    // Its waiting code went with it.
    expect(screen.queryByText("123456")).toBeNull();
  });

  it("cancelling deletes nothing, and a failure says so in the dialog", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    state.deleteCustomer.mockRejectedValue(new Error("boom"));
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    fireEvent.click(await screen.findByRole("button", { name: "احذف حساب +201012345678" }));
    fireEvent.click(await screen.findByRole("button", { name: "إلغاء" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(state.deleteCustomer).not.toHaveBeenCalled();

    fireEvent.click(await screen.findByRole("button", { name: "احذف حساب +201012345678" }));
    fireEvent.click(await screen.findByRole("button", { name: "احذف الحساب" }));
    expect(await screen.findByText("تعذّر حذف الحساب. جرّب تاني.")).toBeTruthy();
    // The dialog stays open to try again, and the account is still listed behind it.
    expect(screen.getByRole("alertdialog")).toBeTruthy();
    expect(screen.getByRole("button", { name: "احذف حساب +201012345678", hidden: true })).toBeTruthy();
  });

  it("reads in English on an English screen", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    setUILang("en");
    try {
      renderWithQuery(<WebsiteCustomers apiBase="/api" />);
      expect(await screen.findByText("Customer accounts")).toBeTruthy();
      fireEvent.click(await screen.findByRole("button", { name: "Delete the account of +201012345678" }));
      expect((await screen.findByRole("alertdialog")).textContent).toContain("Delete this customer account?");
      expect(screen.getByRole("button", { name: "Cancel" })).toBeTruthy();
      expect(screen.getByRole("button", { name: "Delete account" })).toBeTruthy();
    } finally {
      setUILang("ar");
    }
  });

  // One address can ask for many numbers' codes, and each sent one is a paid message.
  it("says when the hour's ceiling on sent codes was reached and when sending goes on", async () => {
    const ceiling = { limit: 60, kept: 3, reached_at: "2026-12-28T12:20:00+00:00", resumes_at: "2026-12-28T13:00:00+00:00", active: true };
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true, ceiling });
    state.listCustomers.mockResolvedValue({ items: [], page: 1, page_size: 50 });
    renderWithQuery(<WebsiteCustomers apiBase="/api" />);
    const line = await screen.findByText(/الإرسال وصل لحده \(60 كود في الساعة\)/);
    expect(line.textContent).toContain("و3 كود استنوا هنا");
    expect(line.textContent).toContain("الإرسال هيرجع");
    cleanup();

    state.listPendingCodes.mockResolvedValue({ items: [], interim: true, ceiling: { ...ceiling, active: false } });
    setUILang("en");
    try {
      renderWithQuery(<WebsiteCustomers apiBase="/api" />);
      const past = await screen.findByText(/Sending reached its limit \(60 codes an hour\) on 28 Dec 2026/);
      expect(past.textContent).toContain("Sending is on again.");
    } finally {
      setUILang("ar");
    }
  });
});
