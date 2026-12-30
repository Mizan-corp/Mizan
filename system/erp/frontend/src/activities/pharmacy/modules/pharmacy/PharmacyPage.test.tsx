// @vitest-environment jsdom
import { cleanup, configure, screen } from "@testing-library/react";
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
