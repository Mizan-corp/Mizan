// @vitest-environment jsdom
// Website tab customers section: the pending one-time codes the merchant reads out,
// the site's customers with their order counts, and one customer's orders on demand.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const state = vi.hoisted(() => ({
  listPendingCodes: vi.fn(),
  listCustomers: vi.fn(),
  customerOrders: vi.fn(),
}));

vi.mock("./siteCustomers", () => ({
  createSiteCustomersClient: () => ({
    listPendingCodes: state.listPendingCodes,
    listCustomers: state.listCustomers,
    customerOrders: state.customerOrders,
  }),
}));

import WebsiteCustomers from "./WebsiteCustomers";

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
  subtotal: 100,
  delivery_fee: 30,
  discount_amount: 0,
  coupon_code: null,
  total_amount: 130,
  status: "confirmed",
  payment_method: "cod",
  payment_status: "unpaid",
  created_at: "2026-11-25T12:00:00+00:00",
  items: [],
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("WebsiteCustomers", () => {
  it("shows a pending code with its phone and the interim label", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [code], interim: true });
    state.listCustomers.mockResolvedValue({ items: [customer], page: 1, page_size: 50 });
    render(<WebsiteCustomers apiBase="/api" />);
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
    render(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("العملاء")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "طلبات +201012345678" }));
    await waitFor(() => expect(state.customerOrders).toHaveBeenCalledWith("cu1"));
    expect(await screen.findByText("WEB-1001")).toBeTruthy();
    expect(screen.getByText("مؤكد")).toBeTruthy();
    // Collapsing drops the order list again.
    fireEvent.click(screen.getByRole("button", { name: "طلبات +201012345678" }));
    await waitFor(() => expect(screen.queryByText("WEB-1001")).toBeNull());
  });

  it("shows the empty state when there are no codes and no customers", async () => {
    state.listPendingCodes.mockResolvedValue({ items: [], interim: true });
    state.listCustomers.mockResolvedValue({ items: [], page: 1, page_size: 50 });
    render(<WebsiteCustomers apiBase="/api" />);
    expect(await screen.findByText("لسه مفيش حسابات عملاء")).toBeTruthy();
  });

  it("shows the retry state on failure and reloads", async () => {
    state.listPendingCodes.mockRejectedValueOnce(new Error("boom"));
    state.listCustomers.mockResolvedValueOnce({ items: [], page: 1, page_size: 50 });
    render(<WebsiteCustomers apiBase="/api" />);
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة/ });
    state.listPendingCodes.mockResolvedValueOnce({ items: [code], interim: true });
    state.listCustomers.mockResolvedValueOnce({ items: [customer], page: 1, page_size: 50 });
    fireEvent.click(retry);
    expect(await screen.findByText("123456")).toBeTruthy();
    expect(state.listPendingCodes).toHaveBeenCalledTimes(2);
  });
});
