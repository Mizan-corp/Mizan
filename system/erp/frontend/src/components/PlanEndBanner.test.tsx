// @vitest-environment jsdom
// The notice that the trial or the plan has ended. It came from the session's workspace, whose public details carry no
// dates: after a reload, or when the owner opened the system from the panel, nothing said why everything was refused.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useI18nStore } from "@/i18n";
import type { Access } from "@app/lib/access";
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
    expect(screen.getByRole("status").textContent).toContain("انتهى اشتراك «Wirya»");
    expect(screen.getByRole("status").textContent).toContain("كلّم صاحب المحل");
    expect(link()).toBeNull();
  });

  it("takes the owner to the workspace in the panel, where paying is explained", async () => {
    await show({ trial: true, ended: "trial", ends_at: inDays(-1), pays: true });
    expect(screen.getByRole("status").textContent).toContain("انتهت الفترة التجريبية لـ«Wirya»");
    expect(screen.queryByText(/كلّم صاحب المحل/)).toBeNull();
    expect(link()?.href).toMatch(/\/workspaces\/t1$/);
  });

  it("warns the owner within the week before, and not staff", async () => {
    await show({ ends_at: inDays(3), pays: true });
    expect(screen.getByText("ينتهي الاشتراك بعد 3 أيام")).toBeTruthy();
    expect(link()).toBeTruthy();
    for (const quiet of [{ ends_at: inDays(3) }, { ends_at: inDays(20), pays: true }, { trial: true, ends_at: inDays(20), pays: true }, { pays: true }, { ended: "licence" as const }]) {
      cleanup();
      await show(quiet);
      expect(screen.queryByRole("status")).toBeNull();
    }
  });

  it("appears by itself on a screen left open when the plan ends", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await show({ ends_at: new Date(Date.now() + 60_000).toISOString() });
    expect(screen.queryByRole("status")).toBeNull();
    server.access = { trial: false, ends_at: new Date(Date.now()).toISOString(), ended: "paid", pays: false };
    await act(async () => { await vi.advanceTimersByTimeAsync(62_000); });
    expect(screen.getByRole("status").textContent).toContain("انتهى اشتراك");
  });

  it("is in English in English mode, on the till too", async () => {
    useI18nStore.setState({ locale: "en" });
    await show({ ended: "paid", pays: true });
    render(<><SellingEnded why="paid" pays /><SellingEnded why="trial" pays={false} /><SellingEnded why="licence" pays={false} /></>);
    expect(arabicShown()).toEqual([]);
  });
});
