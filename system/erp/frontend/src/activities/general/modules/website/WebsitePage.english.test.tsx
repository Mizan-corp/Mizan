// @vitest-environment jsdom
// The Website tab in English (E1-06b, sf4): with the ERP in English, nothing the tab writes itself
// is Arabic: headings, buttons, empty and error states, statuses, payment, delivery, dates and
// money. Every part renders for real against one shop's data; the owner's names that have an
// English one show in English. Arabic data with no English counterpart may show only where the
// screen marks it lang="ar" (arabicShown).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { arabicShown } from "@app/testing/arabicShown";

const SITE_AREAS = ["site.design", "site.orders", "site.customers", "site.messages", "site.settings"];
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) =>
    sel({ can: (p: string) => p.split("|").some((x) => SITE_AREAS.includes(x)) }),
}));

import WebsitePage from "./WebsitePage";
import { useI18nStore } from "@/i18n";
import { setUILang } from "@app/platform/site/studio/uiStrings";

const AT = "2026-12-20T10:41:00Z";
const MOUSE = { ar: "سلك ماوس لوجيتك B100", en: "Logitech B100 wired mouse" };
const STAGES = [
  { id: "new", name: "جديد", name_en: "New", kind: "open", hidden: false },
  { id: "preparing", name: "بيتحضّر", name_en: "Preparing", kind: "active", hidden: false },
  { id: "done", name: "اتسلّم", name_en: "Delivered", kind: "done", hidden: false },
  { id: "cancelled", name: "ملغي", name_en: "Cancelled", kind: "cancelled", hidden: false },
];
// The Wirya order (sf5): 265.00 and 50.00 delivery to «داخل السويس».
const ORDER = {
  id: "o1", order_number: "ORD-202612-4383", customer_name: "Mizan test", customer_phone: "01000000000",
  customer_email: null, delivery_type: "delivery", delivery_address: "12 Canal St, Suez",
  zone_name: "داخل السويس", zone_name_en: "Inside Suez", table_number: null, notes: "Ring twice",
  subtotal: "265.00", delivery_fee: "50.00", discount_amount: "0.00", coupon_code: null, total_amount: "315.00",
  status: "new", moves: [{ id: "preparing", how: "forward" }, { id: "cancelled", how: "cancel" }],
  payment_method: "cod", payment_status: "unpaid", created_at: AT,
  items: [{ product_name: MOUSE.ar, product_name_en: MOUSE.en, unit_price: "265.00", quantity: 1, total_price: "265.00", notes: null }],
};
const PICKUP_ORDER = {
  ...ORDER, id: "o2", order_number: "ORD-202612-6951", delivery_type: "pickup", zone_name: null, zone_name_en: null,
  delivery_fee: "0.00", total_amount: "265.00", status: "done", moves: [], payment_method: "instapay", payment_status: "paid", notes: null,
};

const ROUTES: Record<string, unknown> = {
  "/site/pages": { items: [{ id: "p1", slug: "home", titles: { ar: "الرئيسية", en: "Home" }, status: "published", has_draft: false,
    published: true, is_home: true, created_at: null, updated_at: null }] },
  "/site/orders": { items: [ORDER, PICKUP_ORDER], page: 1, page_size: 50, statuses: STAGES.map((s) => s.id), stages: STAGES },
  "/site/orders/o1/history": { items: [
    { to: "new", from: null, name: "جديد", name_en: "New", public_note: null, internal_note: null, user_name: "Ammar", at: AT },
  ] },
  "/site/customers/pending-codes": { items: [{ id: "c1", phone_e164: "+201001234567", code: "482913", customer_name: "Omar",
    attempts: 0, created_at: AT, expires_at: AT, seconds_left: 240 }], interim: true },
  "/site/customers": { items: [{ id: "u1", phone_e164: "+201001234567", name: "Omar", verified_at: AT, last_seen_at: AT,
    created_at: AT, orders_count: 1, last_order_at: AT }], page: 1, page_size: 50 },
  "/site/customers/u1/orders": { items: [ORDER] },
  "/site/customers/sender": { channel: "merchant_visible", state: null, ready: true },
  "/site/delivery": { zones: [{ id: "z1", name: "داخل السويس", name_en: "Inside Suez", fee: "50.00", free_above: "1000.00", active: true,
    position: 0, region: "EG-SUZ", days_min: 1, days_max: 2 }],
    pickup: { enabled: true, address: "شارع الجيش، السويس", address_en: "El Geish St, Suez" } },
  "/settings/country": { code: "EG", regions: [{ id: "EG-SUZ", ar: "السويس", en: "Suez" }, { id: "EG-C", ar: "القاهرة", en: "Cairo" }],
    regions_label: { ar: "المحافظة", en: "Governorate" } },
  "/site/maintenance": { items: [{ id: "m1", tracking_code: "MT-4821", customer_name: "Sara Ali", customer_phone: "01000000001",
    device_label: "iPhone 12", fault: "Cracked screen", step: 1, step_key: "diagnosis", stage: "diagnosis", public_note: null,
    internal_note: null, cancelled: false, created_at: AT, updated_at: AT }],
    // The workspace's repair ticket stages (#522), each with its English.
    stages: [["received", "تم الاستلام", "Received", "open"], ["diagnosis", "الفحص والتشخيص", "Diagnosis", "active"],
      ["waiting_parts", "بانتظار قطع غيار", "Waiting for parts", "waiting"], ["repairing", "جارٍ الإصلاح", "Repairing", "active"],
      ["ready", "جاهز للاستلام", "Ready for pickup", "active"], ["delivered", "تم التسليم", "Delivered", "done"],
      ["cancelled", "ملغي", "Cancelled", "cancelled"]].map(([id, name, name_en, kind], i) => ({
      id, name, name_en, kind, public: kind === "cancelled" ? null : i + 1, notify: false, required: true, hidden: false })),
    fields: [], label_from: [] },
  "/site/forms/submissions": { submissions: [{ id: "s1", page_id: "p1", page_slug: "contact", block_id: "b1",
    payload: { name: "Omar", email: "omar@example.com", message: "Do you deliver to Suez?" }, created_at: AT, read_at: null }] },
  "/site/module-settings/core": { value: { display_name: "Wirya", tagline: "Computer accessories" }, edit_token: "t1" },
  "/site/module-settings/inventory": { value: { products: ["p1"], categories: [] }, edit_token: "t2" },
  // Products and categories carry their English names (#510); a subcategory's reads "Parent › Child".
  "/site/module-settings/inventory/choices": {
    products: { items: [{ id: "p1", name: MOUSE.ar, name_en: MOUSE.en, price: "265.00", image_url: null, stock_status: null }], truncated: false },
    categories: { items: [{ id: "k1", name: "إكسسوارات", name_en: "Accessories" },
      { id: "k2", name: "إكسسوارات › ماوس", name_en: "Accessories › Mice", parent_id: "k1" }], truncated: false },
  },
  "/site/module-settings/inventory/cards": { value: { products: ["p1"], show_price: true, show_image: true, show_description: false,
    currency: "EGP" }, edit_token: "t3" },
};

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    const path = new URL(String(input), "http://erp.test").pathname.replace(/^\/api/, "");
    const body = ROUTES[path];
    return new Response(JSON.stringify(body ?? { detail: "Not Found" }), {
      status: body ? 200 : 404, headers: { "content-type": "application/json" },
    });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  useI18nStore.getState().setLocale("ar");
  setUILang("en");
  localStorage.clear();
});

async function renderTab(locale: "ar" | "en") {
  useI18nStore.getState().setLocale(locale);
  render(<WebsitePage />);
  // Every part has loaded its data.
  await screen.findAllByText("ORD-202612-4383");
  await screen.findByText("MT-4821");
  await screen.findByText("482913");
  await screen.findByText(/Do you deliver to Suez\?/);
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}

describe("the Website tab in English", () => {
  it("writes nothing of its own in Arabic", async () => {
    await renderTab("en");
    expect(arabicShown()).toEqual([]);
  });

  it("names repair tickets and their stages in English (#522)", async () => {
    await renderTab("en");
    const tickets = screen.getByRole("region", { name: "Repair tickets" });
    expect(within(tickets).getAllByText("Diagnosis").length).toBeGreaterThan(0);
    expect(within(tickets).getByRole("button", { name: "Change the stage of MT-4821" })).toBeTruthy();
  });

  it("stays English with an order's details, a customer's orders and a zone's form open", async () => {
    await renderTab("en");
    fireEvent.click(screen.getByRole("button", { name: "Order ORD-202612-4383 details" }));
    await screen.findByRole("region", { name: "Order ORD-202612-4383 details" });
    await screen.findByText(/Ammar/);
    fireEvent.click(screen.getByRole("button", { name: "Orders of +201001234567" }));
    const customers = screen.getByRole("region", { name: "Customer accounts" });
    await within(customers).findByText("ORD-202612-4383");
    fireEvent.click(screen.getByRole("button", { name: "Edit “Inside Suez”" }));
    await screen.findByRole("button", { name: "Save the area" });
    expect(arabicShown()).toEqual([]);
  });

  it("writes money, dates and the owner's names in English, with Latin digits", async () => {
    await renderTab("en");
    const orders = screen.getByRole("region", { name: "Website orders" });
    expect(within(orders).getAllByText("315 EGP").length).toBeGreaterThan(0);
    expect(within(orders).getAllByText("Delivery to “Inside Suez”: 50 EGP").length).toBeGreaterThan(0);
    expect(within(orders).getAllByText("Pickup at the shop").length).toBeGreaterThan(0);
    expect(within(orders).getAllByText(/20 Dec 2026, 12:41 PM/).length).toBeGreaterThan(0);
    expect(within(orders).getAllByText("Cash on delivery").length).toBeGreaterThan(0);
    expect(within(orders).getAllByText("Unpaid").length).toBeGreaterThan(0);
    expect(within(orders).getByRole("combobox", { name: "Order ORD-202612-4383 status" }).textContent).toContain("New");
    fireEvent.click(screen.getByRole("button", { name: "Order ORD-202612-4383 details" }));
    const details = await screen.findByRole("region", { name: "Order ORD-202612-4383 details" });
    expect(within(details).getByText(`${MOUSE.en} × 1`)).toBeTruthy();
    expect(screen.getByRole("list", { name: "Pages" }).textContent).toContain("Home");
    expect(screen.getAllByText(MOUSE.en).length).toBeGreaterThan(0);
    expect(screen.getByText("Accessories › Mice")).toBeTruthy();
  });
});

describe("the Website tab in Arabic", () => {
  it("keeps its Arabic, and writes dates with Latin digits like its money", async () => {
    await renderTab("ar");
    const orders = screen.getByRole("region", { name: "طلبات الموقع" });
    expect(within(orders).getAllByText("315 ج.م").length).toBeGreaterThan(0);
    expect(within(orders).getAllByText("توصيل لـ «داخل السويس»: 50 ج.م").length).toBeGreaterThan(0);
    expect(within(orders).getByRole("combobox", { name: "حالة الطلب ORD-202612-4383" }).textContent).toContain("جديد");
    expect(orders.textContent).toContain("20 ديسمبر 2026، 12:41 م");
    expect(orders.textContent).not.toMatch(/[\u0660-\u0669]/);
  });
});
