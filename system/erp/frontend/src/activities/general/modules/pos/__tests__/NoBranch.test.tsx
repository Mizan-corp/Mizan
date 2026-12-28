// @vitest-environment jsdom
// A cashier with no branch (#171): the till says what to do and who can do it, instead of a refusal.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { id: "u1", full_name: "Hana Aly" }, tenant: null, perms: ["pos", "shifts"] }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ ...auth, can: (p: string) => auth.perms.includes(p) });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});

import ShiftsPage from "../screens/ShiftsPage";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";

let branches: { id: string; name: string; mine: boolean }[] = [];

async function mount(locale: "ar" | "en") {
  useI18nStore.getState().setLocale(locale);
  api.get.mockImplementation(async (path: string) => {
    if (path === "/stock/warehouses") return branches;
    if (path === "/users/branch-setters") return ["Ammar Mohamed"];
    if (path === "/shifts/current") return null;
    if (path === "/shifts") return [];
    throw new Error(`unexpected ${path}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><ToastProvider><ShiftsPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  useI18nStore.getState().setLocale("ar");
  localStorage.clear();
  vi.clearAllMocks();
  auth.perms = ["pos", "shifts"];
});

describe("a cashier with no branch", () => {
  it("is told whom to ask, and goes on once it is done", async () => {
    branches = [{ id: "a", name: "Main shop", mine: false }, { id: "b", name: "Maadi", mine: false }];
    await mount("en");
    await screen.findByText("Your account has no branch yet");
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Ammar Mohamed"));
    expect(api.get.mock.calls.some(([path]) => path === "/shifts/current")).toBe(false);

    branches = [{ id: "a", name: "Main shop", mine: false }, { id: "b", name: "Maadi", mine: true }];
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    // Only the branch they work in is offered and asked about.
    const picker = await screen.findByRole("combobox", { name: "الفرع" }) as HTMLSelectElement;
    expect([...picker.options].map((o) => o.textContent)).toEqual(["Maadi"]);
    expect(api.get).toHaveBeenCalledWith("/shifts/current", { warehouse_id: "b" });
  });

  it("who manages users is sent to do it", async () => {
    auth.perms = ["pos", "users"];
    branches = [{ id: "a", name: "المحل", mine: false }];
    await mount("ar");
    const link = await screen.findByRole("button", { name: "فتح المستخدمين" });
    expect(link.getAttribute("href")).toContain("/users");
  });

  it("a branch remembered on this till by someone else is not used", async () => {
    localStorage.setItem("mizan.branch", "a");
    branches = [{ id: "a", name: "Main shop", mine: false }, { id: "b", name: "Maadi", mine: true }];
    await mount("ar");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/shifts/current", { warehouse_id: "b" }));
    expect(api.get).not.toHaveBeenCalledWith("/shifts/current", { warehouse_id: "a" });
  });
});
