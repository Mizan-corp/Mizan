// @vitest-environment jsdom
// The new till in a pharmacy: a drug on prescription isn't sold until its prescription is written, and one patient's
// prescription never goes with the next customer's sale.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null, freshCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), checkout: async (_: unknown, __: boolean, send: () => Promise<unknown>) => ({ id: "1", recorded: await send() }) }));

import { ToastProvider } from "@/components/ui";
import TillPage from "../screens/TillPage";

const RX = "6221000000119", CONTROLLED = "6221000000126", SHAMPOO = "6221000000133";
const PRODUCTS = [[RX, "مضاد", { requires_prescription: true }], [CONTROLLED, "مهدئ", { is_controlled: true }], [SHAMPOO, "شامبو", {}]]
  .map(([id, name, extra]) => ({ id, name, barcode: id, unit: "قطعة", retail_price: "45.00", wholesale_price: "0", current_qty: "20", extra }));
const field = (key: string, label: string) => ({ key, label, type: "text" });
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: {} }, "/customers": [], "/wallets": [], "/sales/discount-limit": { percent: "0" },
  "/settings/workspace-profile": { activity: "pharmacy", variants: { pos: "pharmacy" }, fields: { sale: [
    field("doctor_name", "الطبيب"), field("patient_name", "المريض"), field("patient_national_id", "الرقم القومي"), field("doctor_license", "ترخيص الطبيب"),
  ] } },
};

const lines = () => within(screen.getByRole("list", { name: "الفاتورة" })).getAllByRole("listitem");
const scan = async (code: string, then: number) => {
  for (const k of [...code, "Enter"]) {
    const on = document.activeElement ?? document.body;
    if (!fireEvent.keyDown(on, { key: k }) || k.length > 1) continue;
    const to = document.activeElement;
    if (to instanceof HTMLInputElement) fireEvent.input(to, { target: { value: to.value + k } });
  }
  await waitFor(() => expect(lines()).toHaveLength(then));
};
const press = async (name: string | RegExp) => { const el = await screen.findByRole("button", { name }); await act(async () => { fireEvent.click(el); }); };
const write = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const confirm = () => screen.getByRole<HTMLButtonElement>("button", { name: /^تم الدفع|^كمّل البيانات الأول/ });
const sold = () => api.post.mock.calls.filter(([path]) => path === "/sales").map(([, sent]) => (sent as { extra: object }).extra);

beforeEach(() => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  api.get.mockImplementation(async (path: string) => {
    if (path.startsWith("/pos/scan/")) return { product: PRODUCTS.find((p) => path.endsWith(String(p.id))), qty: "1", available: "20" };
    return ANSWERS[path] ?? null;
  });
  api.post.mockResolvedValue({ id: "1", invoice_number: "INV-1", total_amount: "45.00" });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

it.each(["counter", "tablet", "phone"])("a prescription is written before its sale, and is nobody else's (%s)", async (at) => {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: at === "counter" ? /1024/.test(q) : at === "tablet" ? /768/.test(q) : false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {},
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><TillPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByLabelText("امسح أو ابحث");
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path === "/settings/workspace-profile")).toBe(true));
  const toPay = async () => { if (at !== "counter") await press(/^ادفع/); await screen.findByRole("region", { name: "بيانات الروشتة" }); };

  await scan(RX, 1);
  await toPay();
  expect(confirm().disabled).toBe(true);
  fireEvent.keyDown(document.body, { key: "F2" });
  write(/^الطبيب/, "د. سامي");
  expect(confirm().disabled).toBe(true);
  write(/^المريض/, "مريض أ");
  expect(confirm().disabled).toBe(false);
  await press(/^تم الدفع/);
  await waitFor(() => expect(sold()).toEqual([{ doctor_name: "د. سامي", patient_name: "مريض أ" }]));
  await press("بيعة جديدة");

  // The next patient's drug is a controlled one: it asks for more, and nothing of the last one's is there.
  await scan(CONTROLLED, 1);
  await toPay();
  expect(screen.getByLabelText<HTMLInputElement>(/^المريض/).value).toBe("");
  write(/^الطبيب/, "د. هدى"); write(/^المريض/, "مريض ب");
  expect(confirm().disabled).toBe(true);
  write(/^الرقم القومي/, "29001011234567"); write(/^ترخيص الطبيب/, "123");
  await press(/^تم الدفع/);
  await waitFor(() => expect(sold()).toHaveLength(2));
  expect(sold()[1]).toEqual({ doctor_name: "د. هدى", patient_name: "مريض ب", patient_national_id: "29001011234567", doctor_license: "123" });
  await press("بيعة جديدة");

  // Shampoo needs none, and takes none with it.
  await scan(SHAMPOO, 1);
  if (at !== "counter") await press(/^ادفع/);
  expect(screen.queryByRole("region", { name: "بيانات الروشتة" })).toBeNull();
  await press(/^تم الدفع/);
  await waitFor(() => expect(sold()).toHaveLength(3));
  expect(sold()[2]).toEqual({});
}, 60_000);
