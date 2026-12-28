// @vitest-environment jsdom
// The home in English: its heading, its cards and their footers, with no Arabic of its own left; Arabic as it was.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post: vi.fn(), put: vi.fn() } }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import DashboardPage from "./DashboardPage";

const widget = (id: string, label: string, size: string) => ({ id, label, size, module: id.split(".")[0] });

function open(locale: "ar" | "en") {
  localStorage.setItem("mizan.branch", "w1");
  useI18nStore.getState().setLocale(locale);
  useAuth.setState({ token: "t", user: { id: "u1", permissions: ["pos", "reports"] }, tenant: { id: "t1", name: "Nour", slug: "nour", sector: "pharmacy" } } as never);
  get.mockImplementation((url: string) => {
    if (url === "/settings/screens") return Promise.resolve({ home: "/pharmacy", custom: false, shell: null, menu: [],
      screens: [{ id: "pos.pos", path: "/pos", label: "الكاشير", label_en: "Cashier", icon: null },
        { id: "pharmacy.pharmacy", path: "/pharmacy", label: "الصيدلية والروشتات", label_en: "Pharmacy and prescriptions", icon: null }],
      dashboard: [widget("reporting.sales_today", "إيراد اليوم", "s"), widget("reporting.sales_month", "مبيعات الشهر", "s"),
        widget("pos.shift_status", "الوردية", "s"), widget("reporting.sales_trend", "المنحنى", "l")] });
    if (url === "/stock/warehouses") return Promise.resolve([{ id: "w1", name: "Main shop", mine: true }]);
    if (url === "/shifts/current") return Promise.resolve(null);
    return Promise.reject(new Error("not in this test: " + url));
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><DashboardPage /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { get.mockReset(); });
afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); localStorage.clear(); });

it("is in English for an English reader", async () => {
  open("en");
  expect(await screen.findByText("Sales over the last 14 days", {}, { timeout: 10_000 })).toBeTruthy();
  for (const text of ["Today's revenue", "This month's sales", "Closed", "Open a shift →", "Open Pharmacy and prescriptions", "Made for: pharmacies"]) {
    expect(await screen.findByText(text), text).toBeTruthy();
  }
  expect(arabicShown()).toEqual([]);
}, 20_000);

it("keeps its Arabic", async () => {
  open("ar");
  expect(await screen.findByText("منحنى المبيعات والنشاط (14 يوماً)", {}, { timeout: 10_000 })).toBeTruthy();
  for (const text of ["إجمالي إيراد اليوم", "الوردية مغلقة", "فتح وردية ←", "فتح الصيدلية والروشتات"]) expect(await screen.findByText(text), text).toBeTruthy();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("دفتر اليوم · Main shop");
}, 20_000);
