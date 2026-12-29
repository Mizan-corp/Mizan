// @vitest-environment jsdom
// A prescription is one patient's: it stayed at the till when a sale was held, cleared or emptied, and the next
// customer's sale was recorded with it.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
// What the device keeps isn't what this is about: a sale goes straight to the server.
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), checkout: async (_: unknown, __: boolean, send: () => Promise<unknown>) => ({ id: "1", recorded: await send() }) }));

import { ToastProvider } from "@/components/ui";
import PosPage from "../PosPage";

const product = (id: string, name: string, extra: object) => ({ id, name, barcode: id, unit: "قطعة", retail_price: "45.00", wholesale_price: "0", current_qty: "20", extra });
const PRODUCTS = [product("11111111", "دواء", { requires_prescription: true }), product("22222222", "شامبو", {})];
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: {} }, "/customers": [], "/wallets": [], "/sales/discount-limit": { percent: "0" },
  "/settings/workspace-profile": { activity: "pharmacy", variants: { pos: "pharmacy" }, fields: { sale: [{ key: "doctor_name", label: "الطبيب", type: "text" }, { key: "patient_name", label: "المريض", type: "text" }] } },
};

afterEach(() => { cleanup(); localStorage.clear(); });

it("a prescription stays with its own sale", async () => {
  api.get.mockImplementation(async (path: string) => {
    if (path.startsWith("/pos/scan/")) return { product: PRODUCTS.find((p) => path.endsWith(p.id)), qty: "1", available: "20" };
    return ANSWERS[path] ?? null;
  });
  api.post.mockImplementation(async () => ({ id: "1", invoice_number: "INV-1", total_amount: "45.00" }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><PosPage /></ToastProvider></MemoryRouter></QueryClientProvider>);

  const key = (k: string) => fireEvent.keyDown(document.body, { key: k });
  const lines = () => screen.queryAllByRole("button", { name: "حذف الصنف" });
  const patient = () => screen.getByLabelText<HTMLInputElement>(/^المريض/);
  const scan = async (code: string) => {
    const had = lines().length, box = screen.getByLabelText("بحث أو باركود");
    fireEvent.change(box, { target: { value: code } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(lines()).toHaveLength(had + 1));
  };
  const pay = async () => { key("F2"); await screen.findByRole("button", { name: /تأكيد الفاتورة/ }); };
  const write = (name: string) => {
    fireEvent.change(screen.getByLabelText(/^الطبيب/), { target: { value: "د. سامي" } });
    fireEvent.change(patient(), { target: { value: name } });
    key("Escape");
  };
  const nobodys = async () => { await scan("11111111"); await pay(); expect(patient().value).toBe(""); };
  const sold = async () => {
    fireEvent.click(screen.getByRole("button", { name: /تأكيد الفاتورة/ }));
    await waitFor(() => expect(lines()).toHaveLength(0));
    const sent = api.post.mock.calls.filter(([path]) => path === "/sales").at(-1)![1] as { extra: object };
    fireEvent.click(await screen.findByRole("button", { name: /فاتورة جديدة/ }));
    return sent.extra;
  };

  await screen.findByLabelText("بحث أو باركود");
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path === "/settings/workspace-profile")).toBe(true));

  // Held; then a sale that needs none, and one that does.
  await scan("11111111"); await pay(); write("مريض أ"); key("F4");
  await waitFor(() => expect(lines()).toHaveLength(0));
  await scan("22222222"); await pay();
  expect(await sold()).toEqual({});
  await nobodys();

  // Emptied line by line.
  write("مريض ب");
  fireEvent.click(lines()[0]);
  await nobodys();

  // The medicine is taken out, and something else is bought.
  write("مريض ج");
  await scan("22222222");
  fireEvent.click(lines()[0]);
  await pay();
  expect(await sold()).toEqual({});

  // The held one has its own again.
  key("F4");
  fireEvent.click(await screen.findByRole("button", { name: /استئناف/ }));
  await pay();
  expect(await sold()).toEqual({ doctor_name: "د. سامي", patient_name: "مريض أ" });
}, 30_000);
