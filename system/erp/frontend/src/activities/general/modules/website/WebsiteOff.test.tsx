// @vitest-environment jsdom
// A shop without a website used to have no menu entry for one, and /website sent it to the module
// centre. Now the page has the one switch (28 Dec 2026).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const post = vi.hoisted(() => vi.fn());
const siteOrders = vi.hoisted(() => vi.fn());
vi.mock("./siteOrders", () => ({ createSiteOrdersClient: () => ({ listOrders: siteOrders, history: vi.fn() }) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: vi.fn(async () => ({ screens: [] })), post } }));
vi.mock("@/lib/sound", async (original) => ({ ...(await original<typeof import("@/lib/sound")>()), sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() } }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { Guard } from "@app/App";
import website from "./index";
import OrdersWhileOff from "./OrdersWhileOff";
import WebsiteOff from "./WebsiteOff";

const ORDER = {
  id: "o1", order_number: "ORD-2612-0002", customer_name: "منى", customer_phone: "01012345678", customer_email: null, delivery_type: "pickup",
  delivery_address: null, table_number: null, notes: null, subtotal: "700.65", delivery_fee: "0.00", discount_amount: "0.00", coupon_code: null,
  total_amount: "700.65", status: "pending", moves: [{ id: "confirmed", how: "forward" }], payment_method: "cod", payment_status: "unpaid",
  created_at: "2026-12-29T16:41:00Z", items: [],
};

function open(permissions: string[], off = WebsiteOff) {
  useAuth.setState({ token: "t", user: { id: "u1", permissions }, tenant: { id: "t1", name: "x", slug: "x", sector: "retail" } } as never);
  useModulesStore.setState({ activeModules: ["core", "pos"], isLoaded: true });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><Guard perm="site.design" module="website" off={off}><p>pages</p></Guard></MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => { post.mockReset(); useI18nStore.setState({ locale: "ar" }); });
afterEach(cleanup);

it("is what /website shows while the module is off, and the orders already in have their own screen", () => {
  expect(website.routes!.filter((r) => r.off).map((r) => r.path)).toEqual(["website", "website/orders"]);
});

// QA, 29 December 2026: the site was switched off with an order in it, and its page said only that the module is off.
it("finishes the orders already in while the website is off", async () => {
  siteOrders.mockResolvedValue({ items: [ORDER], page: 1, page_size: 50, statuses: ["pending", "confirmed"], stages: [] });
  open(["site.orders"], OrdersWhileOff);
  expect(await screen.findByText("ORD-2612-0002")).toBeTruthy();
  expect(document.body.textContent).toContain("الموقع مقفول ومش بياخد طلبات جديدة");
  expect(screen.queryByRole("navigation")).toBeNull(); // the site's other screens are off
});

it("says only that it is off to someone who may not see the orders", () => {
  siteOrders.mockClear();
  open(["pos"], OrdersWhileOff);
  expect(screen.getByRole("heading", { name: "الوحدة دي مقفولة" })).toBeTruthy();
  expect(siteOrders).not.toHaveBeenCalled();
});

it("offers the website where no order ever came", async () => {
  siteOrders.mockResolvedValue({ items: [], page: 1, page_size: 50, statuses: [], stages: [] });
  open(["site.orders", "settings"], OrdersWhileOff);
  expect(await screen.findByRole("button", { name: "شغّل الموقع" })).toBeTruthy();
});

it("switches the website on with one button, then opens it", async () => {
  post.mockResolvedValue({ detail: "", active_modules: ["core", "pos", "website"] });
  open(["settings", "site.design"]);
  expect(document.body.textContent).not.toMatch(/وحدة|الوحدات|تطبيقات/); // no module-centre talk
  fireEvent.click(screen.getByRole("button", { name: "شغّل الموقع" }));
  expect(await screen.findByText("pages")).toBeTruthy();
  expect(post).toHaveBeenCalledExactlyOnceWith("/modules/website/toggle", { enabled: true });
});

it("says so when it fails, and can be tried again", async () => {
  post.mockRejectedValue(new Error("offline"));
  open(["settings", "site.design"]);
  fireEvent.click(screen.getByRole("button", { name: "شغّل الموقع" }));
  expect((await screen.findByRole("alert")).textContent).toContain("مقدرناش نشغّل الموقع");
  await waitFor(() => expect((screen.getByRole("button", { name: "شغّل الموقع" }) as HTMLButtonElement).disabled).toBe(false));
});

it("has no button for someone who can't switch it on, and reads in English", () => {
  useI18nStore.setState({ locale: "en" });
  open(["site.design"]);
  expect(screen.queryByRole("button")).toBeNull();
  expect(document.body.textContent).toContain("Ask the shop's owner");
  expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/);
});
