// @vitest-environment jsdom
// A product that is one of the shop's services: its card leads to the service, where its name and price are changed.
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ product: {} as object }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api: { get: async () => state.product } }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: object) => unknown) => sel({ can: () => true, tenant: null, user: { id: "u1" } }) }));

import { ToastProvider } from "@/components/ui";
import { ProductDetailModal } from "./ProductDetail";

const SERVICE = { id: "p1", name: "تنضيف لابتوب", code: "S1", barcode: null, unit: "خدمة", kind: "service", retail_price: "80.00", wholesale_price: "0", is_active: true, barcodes: [] };
const open = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><ProductDetailModal productId="p1" onClose={vi.fn()} onEdit={vi.fn()} site={<span>site</span>} /></ToastProvider></MemoryRouter>
  </QueryClientProvider>);
afterEach(cleanup);

it("opens the service, and is neither stopped nor put on the site here", async () => {
  state.product = { ...SERVICE, offering_id: "s1", price_from: true };
  open();
  const link = await screen.findByRole("link", { name: "افتح الخدمة" });
  expect(link.getAttribute("href")).toMatch(/\/helpdesk\?open=s1$/);
  expect(screen.getByText(/تبدأ من/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "إيقاف" })).toBeNull();
  expect(screen.queryByText("site")).toBeNull();
});

it("a service written in the products only is a product like any other", async () => {
  state.product = SERVICE;
  open();
  expect(await screen.findByRole("button", { name: "إيقاف" })).toBeTruthy();
  expect(screen.getByText("site")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "افتح الخدمة" })).toBeNull();
});
