// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";

const state = vi.hoisted(() => ({ get: vi.fn(), download: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: state.get }, downloadExport: state.download }));

import Plan from "./Plan";
import PlanPaid from "./PlanPaid";
import PlanUse from "./PlanUse";
import type { PlanPage } from "./data";

const PRO: PlanPage = {
  plan: "pro", ends_at: "2027-02-14T21:59:59Z", days_left: 48, ended: null,
  used: { max_monthly_sales: 4100, max_users: 6, max_branches: 2, max_storage_mb: 1229 },
  limits: { max_monthly_sales: 5000, max_users: 15, max_branches: 3, max_storage_mb: 20480 },
  paid: [{ ref: "MZ-7", on: "2026-11-14T10:00:00Z", plan: "pro", months: 3, amount_egp: 2697 }, { ref: "MZ-1", on: "2026-08-14T10:00:00Z", plan: "pro", months: 0, amount_egp: 1500 }],
};
const show = (page: Partial<PlanPage> | Error = {}, owner = false) => {
  useAuth.setState({ user: { id: "u", is_owner: owner } as never, tenant: { id: "t1", slug: "alnour", name: "النور" } as never });
  if (page instanceof Error) state.get.mockRejectedValue(page); else state.get.mockResolvedValue({ ...PRO, ...page });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Plan /><PlanUse /><PlanPaid /></QueryClientProvider>);
};
/** What is read, without the marks that keep a date in its direction. */
const read = () => document.body.textContent!.replace(/[\u2066-\u2069]/g, "");
const message = () => decodeURIComponent(screen.getByRole("link", { name: /جدّد|اشترك|Renew/ }).getAttribute("href")!.split("text=")[1]);

beforeEach(() => vi.useFakeTimers({ now: new Date("2026-12-29T10:00:00Z"), shouldAdvanceTime: true }));
afterEach(() => { cleanup(); vi.useRealTimers(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("the plan", () => {
  it("says until when it's paid, and writes the renewal message", async () => {
    show();
    expect(await screen.findByRole("heading", { name: "باقة المحترفين" })).toBeTruthy();
    expect(read()).toContain("مدفوعة لحد 14 فبراير 2027، فاضل 48 يوم.");
    expect(message()).toBe("عايز أجدد باقة المحترفين لمحل «النور» (alnour). سعرها 899 ج.م في الشهر.");
  });

  it("offers a trial the plans, in the owner's own panel", async () => {
    show({ plan: "trial", days_left: 2, paid: [] }, true);
    expect(await screen.findByRole("heading", { name: "الفترة التجريبية" })).toBeTruthy();
    expect(document.body.textContent).toContain("فاضل يومين.");
    expect(message()).toBe("عايز أشترك في ميزان لمحل «النور» (alnour).");
    expect(screen.getByRole("link", { name: "شوف الباقات وأسعارها" }).getAttribute("href")).toContain("/workspaces/t1?plan=trial");
    expect(screen.getByText("لسه مادفعتش حاجة. أول دفعة هتلاقي إيصالها هنا.")).toBeTruthy();
  });

  it("says it ended, and that the system is view only", async () => {
    show({ ended: "paid", days_left: 0 });
    await waitFor(() => expect(read()).toContain("المدة خلصت يوم 14 فبراير 2027. النظام للعرض بس."));
  });

  it("shows what is used, and which is near its limit", async () => {
    show();
    expect(await screen.findByText(/^فواتير البيع في .ديسمبر.$/)).toBeTruthy();
    expect(screen.getByText("4,100 من 5,000").className).toContain("text-warning-ink");
    expect(screen.getByText("1.2 من 20 جيجا").className).not.toContain("text-warning-ink");
  });

  it("gives each payment's receipt, in English too", async () => {
    useI18nStore.setState({ locale: "en" });
    document.documentElement.lang = "en"; // as the app sets it: dates are written by it
    show();
    expect(await screen.findByText("Pro, 3 months")).toBeTruthy();
    expect(screen.getByText("Setup")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Receipt of .14 Nov 2026/ }));
    await waitFor(() => expect(state.download).toHaveBeenCalledWith("/billing/invoices/MZ-7/receipt.pdf", undefined, "Mizan-receipt-MZ-7.pdf"));
  });

  it("says once that it couldn't be read, and tries again", async () => {
    show(new Error("down"));
    expect(await screen.findAllByRole("alert")).toHaveLength(1);
    state.get.mockResolvedValue(PRO);
    fireEvent.click(screen.getByRole("button", { name: "جرّب تاني" }));
    expect(await screen.findByRole("heading", { name: "باقة المحترفين" })).toBeTruthy();
  });
});
