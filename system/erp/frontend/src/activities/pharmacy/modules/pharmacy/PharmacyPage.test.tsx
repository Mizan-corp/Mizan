// @vitest-environment jsdom
import { cleanup, configure, fireEvent, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api }));

import { ToastProvider } from "@/components/ui";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import PharmacyPage from "./PharmacyPage";

configure({ asyncUtilTimeout: 10_000 });
afterEach(() => { cleanup(); vi.useRealTimers(); });

it("counts a medicine's days from the shop's day, also just after midnight", async () => {
  vi.useFakeTimers({ now: new Date("2026-12-31T22:30:00Z"), toFake: ["Date"] }); // 00:30 on 1 January in Cairo
  const drug = (id: string, nearest_expiry: string) => ({
    id, trade_name: id, scientific_name: null, dosage_form: null, strength: null, unit_price: "10.00", requires_prescription: false, is_controlled: false,
    sellable_qty: "5", stock_qty: "5", nearest_expiry,
  });
  api.get.mockImplementation(async (path: string) => (path === "/pharmacy/drugs" ? [drug("panadol", "2026-12-31"), drug("brufen", "2027-01-11")] : {}));
  renderWithQuery(<MemoryRouter><ToastProvider><PharmacyPage /></ToastProvider></MemoryRouter>);
  expect((await screen.findByText(/2026-12-31/)).textContent).toBe("2026-12-31 · منتهية");
  expect(screen.getByText(/2027-01-11/).textContent).toBe("2027-01-11 · 10 يوم");
});

it("shows one branch's medicines with no date when it is led to them, then every branch's", async () => {
  api.get.mockImplementation(async (path: string, params: { warehouse_id?: string } = {}) => (path === "/pharmacy/summary" ? { undated_products: 15, undated_pieces: "160.000" }
    : path === "/pharmacy/batches/undated" ? { items: [], found: 0, page: 1, pages: 1, ...(params.warehouse_id === "w1" ? { total: 12, pieces: "145" } : { total: 15, pieces: "160" }) } : []));
  renderWithQuery(<MemoryRouter initialEntries={["/pharmacy?tab=batches&show=undated&branch=w1"]}><ToastProvider><PharmacyPage /></ToastProvider></MemoryRouter>);
  expect(await screen.findByRole("heading", { name: "12 صنف (145 قطعة) في الفرع من غير تاريخ صلاحية" })).toBeTruthy();
  expect(document.body.textContent).not.toContain("15 صنف"); // one number at a time
  fireEvent.click(screen.getByRole("button", { name: "كل الفروع" }));
  expect(await screen.findByRole("heading", { name: "15 صنف (160 قطعة) من غير تاريخ صلاحية" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "كل الفروع" })).toBeNull();
});

it("says how many no expiry figure can judge, and leads to them", async () => {
  api.get.mockImplementation(async (path: string) => (path === "/pharmacy/summary" ? { expired_batches: 1, expiring_batches: 2, undated_products: 12, undated_pieces: "145.000" }
    : path === "/pharmacy/batches/undated" ? { items: [], found: 0, page: 1, pages: 1, total: 0, pieces: "0" } : []));
  renderWithQuery(<MemoryRouter><ToastProvider><PharmacyPage /></ToastProvider></MemoryRouter>);
  expect(await screen.findByText("12 صنف (145 قطعة) من غير تاريخ صلاحية، فمش محسوبين في المنتهي ولا اللي قرّب ينتهي.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "اكتب التواريخ" }));
  expect((await screen.findByRole("radio", { name: "من غير تاريخ" })).getAttribute("aria-checked")).toBe("true");
  expect(await screen.findByText("كل اللي في المخزن ليه تاريخ صلاحية")).toBeTruthy();
});
