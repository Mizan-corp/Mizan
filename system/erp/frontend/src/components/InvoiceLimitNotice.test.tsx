// @vitest-environment jsdom
// The month's invoices near the plan's: a notice on the home and plans pages for those who run the
// workspace (`settings`), with the count and a way to upgrade. Sales never stop, and it says so. A
// cashier's home never asks and never shows it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get },
}));

window.matchMedia ??= ((query: string) => ({ matches: false, media: query, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} })) as never;

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import PricingPage from "@/features/billing/PricingPage";
import { HomeInvoiceLimitNotice } from "./HomeInvoiceLimitNotice";

const subscription = (used: number, notice: "near" | "reached" | null) => ({
  plan: "starter", limits: { max_users: 5, max_branches: 1, max_monthly_sales: 500 },
  usage: { current_users: 1, current_branches: 1, current_monthly_sales: used }, is_trial: false, trial_remaining_days: null, is_writable: true,
  quotas: { monthly_sales: { used, max: 500, percentage: 80, notice } },
});

function mount(ui: React.ReactElement, { used = 412, notice = "near" as "near" | "reached" | null, perms = ["settings"], locale = "ar" as "ar" | "en" } = {}) {
  useAuth.setState({ user: { id: "u1", permissions: perms }, tenant: { id: "t1", slug: "shop", name: "x", plan: "starter" } } as never);
  useI18nStore.setState({ locale });
  state.get.mockResolvedValue(subscription(used, notice));
  return render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider></MemoryRouter>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the invoice limit's notice", () => {
  it.each([
    ["ar", 412, "near", "اقتربت من حد فواتير الباقة: 412 من 500 هذا الشهر", "البيع مستمر", "ترقية الباقة"],
    ["en", 412, "near", "Close to your plan's invoices for this month: 412 of 500", "Sales carry on", "Upgrade the plan"],
    ["ar", 500, "reached", "وصلت إلى حد فواتير الباقة: 500 من 500 هذا الشهر", "البيع مستمر", "ترقية الباقة"],
    ["en", 500, "reached", "Your plan's invoices for this month are used up: 500 of 500", "Sales carry on", "Upgrade the plan"],
    ["ar", 1512, "reached", "تجاوزت حد فواتير الباقة: 1,512 من 500 هذا الشهر", "البيع مستمر", "ترقية الباقة"],
    ["en", 1512, "reached", "Past your plan's invoices for this month: 1,512 of 500", "Sales carry on", "Upgrade the plan"],
  ] as const)("on the home (%s, %i)", async (locale, used, notice, title, body, link) => {
    mount(<HomeInvoiceLimitNotice />, { used, notice, locale });
    const box = await screen.findByRole("status");
    expect(box.textContent).toContain(title);
    expect(box.textContent).toContain(body);
    expect(screen.getByRole("link", { name: link }).getAttribute("href")).toMatch(/\/pricing$/);
  });

  it("on the plans page, on to the workspace in the owner panel", async () => {
    mount(<PricingPage />, { used: 500, notice: "reached" });
    expect((await screen.findByRole("status")).textContent).toContain("500 من 500");
    expect(screen.getByRole("link", { name: "ترقية الباقة" }).getAttribute("href")).toMatch(/\/workspaces\/t1$/);
    expect(screen.getAllByText(/لا يتوقف البيع/).length).toBeGreaterThan(0); // the plans file's rule and the FAQ
  });

  it("is nowhere below 80%", async () => {
    const { container } = mount(<HomeInvoiceLimitNotice />, { used: 399, notice: null });
    await waitFor(() => expect(state.get).toHaveBeenCalled());
    expect(container.textContent).toBe("");
    cleanup();
    mount(<PricingPage />, { used: 399, notice: null });
    await screen.findByText(/399/);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("isn't asked for by a cashier's home", async () => {
    const { container } = mount(<HomeInvoiceLimitNotice />, { perms: ["pos", "sales"] });
    await new Promise((r) => setTimeout(r, 20));
    expect(state.get).not.toHaveBeenCalled();
    expect(container.textContent).toBe("");
  });
});
