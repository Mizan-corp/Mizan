// @vitest-environment jsdom
// The notice that the trial or the plan has ended. It came from the session's workspace, whose public details carry no
// dates: after a reload, or when the owner opened the system from the panel, nothing said why everything was refused.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useI18nStore } from "@/i18n";
import { dayMonth } from "@/lib/format";
import type { Access } from "@app/lib/access";
import { noteConnection } from "@app/lib/connection";
import { arabicShown } from "@app/testing/arabicShown";

const server = vi.hoisted(() => ({ access: null as unknown }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: vi.fn(async (path: string) => (path === "/billing/access" ? server.access : null)) },
}));
// The workspace as /tenants/resolve gives it: no trial_ends_at, no paid_until.
const auth = vi.hoisted(() => ({ user: { id: "u1" }, tenant: { id: "t1", name: "Wirya", plan: "pro" } }));
vi.mock("@/stores/auth", () => ({
  useAuth: Object.assign((sel?: (s: typeof auth) => unknown) => (sel ? sel(auth) : auth), { getState: () => auth }),
}));
vi.mock("@app/lib/saleSync", () => ({ useSaleQueue: () => ({ mine: [{}, {}] }) }));

import { PlanEndBanner } from "./PlanEndBanner";
import { SellingEnded } from "@activities/general/modules/pos/components/SellingEnded";

const inDays = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString();
afterEach(() => { cleanup(); vi.useRealTimers(); useI18nStore.setState({ locale: "ar" }); });

async function show(access: Partial<Access>) {
  server.access = { trial: false, ends_at: null, ended: null, pays: false, ...access };
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><PlanEndBanner /></QueryClientProvider>);
  await waitFor(() => expect(client.isFetching()).toBe(0));
}
const link = () => screen.queryByRole("link", { name: "كيف تدفع" }) as HTMLAnchorElement | null;

describe("the plan-end banner", () => {
  it("tells staff why, and to talk to the owner", async () => {
    await show({ ended: "paid", ends_at: inDays(-1) });
    expect(screen.getByRole("status").textContent).toContain("انتهى الاشتراك");
    expect(screen.getByRole("status").textContent).toContain("كلّم صاحب المحل");
    expect(link()).toBeNull();
  });

  it("takes the owner to where paying is explained, in the owner panel", async () => {
    await show({ trial: true, ended: "trial", ends_at: inDays(-1), pays: true });
    expect(screen.getByRole("status").textContent).toContain("انتهت الفترة التجريبية");
    expect(screen.queryByText(/كلّم صاحب المحل/)).toBeNull();
    expect(link()?.href).toMatch(/\/workspaces\/t1\?plan=pro$/);
  });

  it("warns the owner within the week before, and not staff", async () => {
    await show({ ends_at: inDays(3), days_left: 3, pays: true });
    expect(screen.getByText("ينتهي الاشتراك خلال 3 أيام")).toBeTruthy();
    expect(link()).toBeTruthy();
    for (const quiet of [{ ends_at: inDays(3), days_left: 3 }, { ends_at: inDays(20), days_left: 20, pays: true }, { trial: true, ends_at: inDays(20), days_left: 20, pays: true }, { pays: true }, { ended: "licence" as const }]) {
      cleanup();
      await show(quiet);
      expect(screen.queryByRole("status")).toBeNull();
    }
  });

  it.each([
    [true, 2, "تنتهي التجربة المجانية خلال يومين", "Your free trial ends within 2 days"],
    [true, 1, "آخر يوم في التجربة", "Last day of the trial"],
    [false, 1, "آخر يوم في الاشتراك", "Last day of the subscription"],
  ])("says the server's count, and the last day in words (trial %s, %i)", async (trial, days_left, ar, en) => {
    // This device's clock is wrong by a week: the count isn't its own.
    const access = { trial, days_left, ends_at: inDays(8), pays: true };
    await show(access);
    expect(screen.getByRole("status").querySelector("strong")!.textContent).toBe(ar);
    cleanup();
    useI18nStore.setState({ locale: "en" });
    await show(access);
    expect(screen.getByRole("status").querySelector("strong")!.textContent).toBe(en);
    expect(arabicShown()).toEqual([]);
  });

  it("says the date without a connection: the count is as old as the last answer", async () => {
    await show({ trial: true, days_left: 3, ends_at: "2099-01-09T12:00:00Z", pays: true });
    act(() => noteConnection(false));
    try {
      expect(screen.getByRole("status").querySelector("strong")!.textContent).toBe(`تنتهي التجربة المجانية في ${dayMonth("2099-01-09T12:00:00Z")}`);
    } finally { noteConnection(true); }
  });

  it("appears by itself on a screen left open when the plan ends", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await show({ ends_at: new Date(Date.now() + 60_000).toISOString() });
    expect(screen.queryByRole("status")).toBeNull();
    server.access = { trial: false, ends_at: new Date(Date.now()).toISOString(), ended: "paid", pays: false };
    await act(async () => { await vi.advanceTimersByTimeAsync(62_000); });
    expect(screen.getByRole("status").textContent).toContain("انتهى الاشتراك");
  });

  it("is in English in English mode, on the till too", async () => {
    useI18nStore.setState({ locale: "en" });
    await show({ ended: "paid", pays: true });
    render(<SellingEnded />);
    expect(arabicShown()).toEqual([]);
  });
});
