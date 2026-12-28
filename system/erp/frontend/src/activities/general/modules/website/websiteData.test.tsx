// @vitest-environment jsdom
// The Website screens' data on React Query (PLAN E1-15): now that each has an address and Back returns
// to it, the screen shows its last answer at once and asks again, and what one does shows on the next.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery, testQueryClient } from "@app/testing/renderWithQuery";
import { setUILang } from "@app/platform/site/studio/uiStrings";
import WebsiteCustomers from "./WebsiteCustomers";
import WebsiteDelivery from "./WebsiteDelivery";
import WebsiteOrders from "./WebsiteOrders";
import WebsiteSubmissions from "./WebsiteSubmissions";

const AT = "2026-12-20T10:41:00Z";
const ORDER = { id: "o1", order_number: "ORD-1", customer_name: "عمر", customer_phone: "01000000000", total_amount: "10.00", status: "pending",
  payment_method: "cod", payment_status: "unpaid", created_at: AT, items: [] };
const answers: Record<string, () => unknown> = {};
let calls: string[] = [];

beforeEach(() => {
  setUILang("ar");
  calls = [];
  Object.assign(answers, {
    "/site/orders": () => ({ items: [ORDER], statuses: ["pending", "confirmed"], page: 1, page_size: 50 }),
    "/site/forms/submissions": () => ({ submissions: [{ id: "s1", page_id: "p", page_slug: "contact", block_id: "b", payload: { name: "عمر", message: "بتوصلوا السويس؟" }, created_at: AT, read_at: null }] }),
    "/site/customers/pending-codes": () => ({ items: [{ id: "c1", phone_e164: "+201001234567", code: "482913", customer_name: null, attempts: 0, created_at: AT, expires_at: AT, seconds_left: 240 }], interim: true }),
    "/site/customers": () => ({ items: [{ id: "u1", phone_e164: "+201001234568", name: "سارة", verified_at: AT, last_seen_at: AT, created_at: AT, orders_count: 0, last_order_at: null }], page: 1, page_size: 50 }),
    "/site/customers/sender": () => ({ channel: "merchant_visible", state: null, ready: true }),
    "/site/customers/u1": () => ({ deleted: true }),
    "/site/delivery": () => ({ zones: [], pickup: { enabled: false, address: null, address_en: null } }),
    "/settings/country": () => ({ code: "EG", regions: [], regions_label: { ar: "المحافظة", en: "Governorate" } }),
  });
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const path = new URL(String(input), "http://erp.test").pathname.replace(/^\/api/, "");
    calls.push(`${init?.method ?? "GET"} ${path}`);
    const body = answers[path]?.();
    return new Response(JSON.stringify(body ?? { detail: "x" }), { status: body ? 200 : 500, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); setUILang("en"); });

const asked = (path: string) => calls.filter((c) => c === `GET ${path}`).length;

describe("the Website screens' data", () => {
  it.each([
    ["orders", WebsiteOrders, "/site/orders", "ORD-1"],
    ["messages", WebsiteSubmissions, "/site/forms/submissions", "بتوصلوا السويس؟"],
    ["customers", WebsiteCustomers, "/site/customers", "سارة"],
  ] as const)("coming back to the %s shows the last answer at once and asks again", async (_, Screen, path, text) => {
    const client = testQueryClient();
    const first = renderWithQuery(<Screen apiBase="/api" />, client);
    await screen.findAllByText(text);
    first.unmount();
    renderWithQuery(<Screen apiBase="/api" />, client);
    expect(screen.getAllByText(text).length).toBeGreaterThan(0); // no skeleton first
    await waitFor(() => expect(asked(path)).toBe(2));
  });

  it("shows a new order after the refresh, keeping the list in view meanwhile", async () => {
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    await screen.findAllByText("ORD-1");
    answers["/site/orders"] = () => ({ items: [{ ...ORDER, id: "o2", order_number: "ORD-2" }, ORDER], statuses: [], page: 1, page_size: 50 });
    fireEvent.click(screen.getByRole("button", { name: "تحديث" }));
    expect(screen.getAllByText("ORD-1").length).toBeGreaterThan(0);
    expect((await screen.findAllByText("ORD-2")).length).toBeGreaterThan(0);
  });

  it("says when the delivery areas can't load, with a way to try again", async () => {
    const good = answers["/site/delivery"];
    delete answers["/site/delivery"];
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    // It rendered nothing, which was one missing section of seven and is now an empty page.
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة|جرّب تاني/ });
    answers["/site/delivery"] = good;
    fireEvent.click(retry);
    expect(await screen.findByText("الاستلام من المحل")).toBeTruthy();
  });

  it("never gives a sign-in code back the time it has used", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const client = testQueryClient();
    const first = renderWithQuery(<WebsiteCustomers apiBase="/api" />, client);
    await screen.findByText("4:00");
    act(() => { vi.advanceTimersByTime(60_000); });
    expect(screen.getByText(/^(3:00|2:59)$/)).toBeTruthy();
    // Deleting an account changes the list in place, which isn't a new answer about the code.
    fireEvent.click(screen.getByRole("button", { name: /احذف حساب/ }));
    fireEvent.click(await screen.findByRole("button", { name: "احذف الحساب" }));
    await waitFor(() => expect(screen.queryByText("سارة")).toBeNull());
    expect(screen.getByText(/^(3:00|2:5\d)$/)).toBeTruthy();
    first.unmount();
    // Back on the screen before the server answers again.
    answers["/site/customers/pending-codes"] = () => undefined;
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    renderWithQuery(<WebsiteCustomers apiBase="/api" />, client);
    expect(screen.getByText(/^(3:00|2:5\d)$/)).toBeTruthy();
  });
});
