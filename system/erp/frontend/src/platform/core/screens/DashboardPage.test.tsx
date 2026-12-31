// @vitest-environment jsdom
// The home in English: its heading, its cards and their footers, with no Arabic of its own left; Arabic as it was.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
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
  for (const text of ["Today's revenue", "This month's sales", "Closed", "Open a shift →", "Open Pharmacy and prescriptions"]) {
    expect(await screen.findByText(text), text).toBeTruthy();
  }
  expect(arabicShown()).toEqual([]);
  // Words are in the app's font; only figures are in the figures' one.
  const words = [...document.querySelectorAll("body *")].filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && /[A-Za-z]{3}/.test(n.textContent ?? "")));
  expect(words.filter((e) => e.closest(".font-mono, .font-sans")?.classList.contains("font-mono")).map((e) => e.textContent)).toEqual([]);
}, 20_000);

const TICKETS = { id: "repairs.tickets", path: "/repairs", label: "تذاكر الصيانة", label_en: "Repair tickets", icon: null };
const TILL = { id: "pos.pos", path: "/pos", label: "الكاشير", label_en: "Cashier", icon: null };
function shop(permissions: string[], screens: object[], dashboard: object[] = [], home = "/", features: Record<string, string[]> = {}) {
  localStorage.setItem("mizan.branch", "w1");
  useAuth.setState({ token: "t", user: { id: "u1", permissions }, tenant: { id: "t1", name: "Nour", slug: "nour", sector: "electronics" } } as never);
  get.mockImplementation((url: string) => url === "/settings/screens" ? Promise.resolve({ home, custom: false, shell: null, menu: [], screens, dashboard, features })
    : url === "/stock/warehouses" ? Promise.resolve([{ id: "w1", name: "Main shop", mine: true }])
      : url === "/repairs/tickets/open" ? Promise.resolve({ ready: 2, answer: 1, workshop: 3 }) : Promise.reject(new Error("not in this test: " + url)));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><DashboardPage /></MemoryRouter></QueryClientProvider>);
}
const starts = (name: string | RegExp) => screen.queryAllByRole("button", { name }).concat(screen.queryAllByRole("link", { name }));

it("starts a ticket from the top: the main button of who takes devices in, beside the till for who sells too", async () => {
  shop(["repairs:view", "repairs:manage"], [TICKETS], [], "/repairs");
  await screen.findByText("استلم جهاز");
  const alone = starts("استلم جهاز")[0];
  expect(alone.getAttribute("href")).toMatch(/\/repairs\?new=1$/);
  expect(alone.className).toContain("bg-primary");
  expect(starts(/^فتح /)[0].className).not.toContain("bg-primary "); // the main screen's own button steps back
  expect(screen.queryByText("نقطة البيع")).toBeNull();
  cleanup();

  shop(["repairs:view", "repairs:manage", "pos"], [TILL, TICKETS]);
  await screen.findByText("نقطة البيع");
  expect(screen.getByText("F2").className).toContain("pointer-coarse:hidden");
  expect(starts("استلم جهاز")[0].className).not.toContain("bg-primary ");
  cleanup();

  shop(["repairs:view"], [TICKETS]);
  await screen.findByText("لا توجد مؤشرات لدورك");
  expect(screen.queryByText("استلم جهاز")).toBeNull();
}, 20_000);

it("opens a restaurant's orders from the main button, and a takeaway order where there are no tables", async () => {
  const HALL = { id: "restaurant.restaurant_tables", path: "/restaurant/tables", label: "الصالة والطلبات", label_en: "Tables and orders", icon: null };
  shop(["restaurant:serve", "pos"], [HALL], [], "/", { "restaurant.tables": ["w1"] });
  await screen.findByText("الصالة والطلبات");
  expect(starts(/الصالة والطلبات/)[0].getAttribute("href")).toMatch(/\/restaurant\/tables$/);
  expect(starts(/الصالة والطلبات/)[0].className).toContain("bg-primary");
  expect(screen.queryByText("نقطة البيع")).toBeNull();
  cleanup();

  shop(["restaurant:serve", "pos"], [HALL], [], "/", { "restaurant.tables": ["another"] });
  await screen.findByText("طلب تيك أواي");
  expect(starts(/طلب تيك أواي/)[0].getAttribute("href")).toMatch(/\/restaurant\/orders\/new$/);
}, 20_000);

it("puts the repair cards that are side by side in one card on a phone, and leaves the others as they are", async () => {
  shop(["repairs:view"], [TICKETS], [widget("repairs.ready", "جاهزة", "s"), widget("repairs.answer", "رد", "s"), widget("pos.shift_status", "الوردية", "s"), widget("repairs.workshop", "ورشة", "s")]);
  await waitFor(() => expect(document.querySelectorAll("[data-widget]")).toHaveLength(4));
  const together = [...document.querySelectorAll("section[aria-label] > *")].map((e) => (e.hasAttribute("data-widget") ? [e] : [...e.children]).map((w) => w.getAttribute("data-widget")));
  expect(together).toEqual([["repairs.ready", "repairs.answer"], ["pos.shift_status"], ["repairs.workshop"]]);
}, 20_000);

it("keeps its Arabic", async () => {
  open("ar");
  expect(await screen.findByText("منحنى المبيعات والنشاط (14 يوماً)", {}, { timeout: 10_000 })).toBeTruthy();
  for (const text of ["إجمالي إيراد اليوم", "الوردية مغلقة", "فتح وردية ←", "فتح الصيدلية والروشتات"]) expect(await screen.findByText(text), text).toBeTruthy();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("دفتر اليوم · Main shop");
}, 20_000);
