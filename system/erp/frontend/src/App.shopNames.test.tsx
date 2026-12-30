// @vitest-environment jsdom
// A shop may be named like one of the app's own pages ("gym", "sales"): after /c/ the name is always a shop's.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, useLocation } from "react-router-dom";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: { get, post: vi.fn(async () => ({})) } }));
vi.mock("@app/components/AppShell", () => ({ default: () => <main>the shop<Outlet /></main> }));
vi.mock("@app/platform/core/screens/LoginPage", () => ({ default: ({ tenantSlug }: { tenantSlug?: string }) => <main>sign in to {tenantSlug}</main> }));
vi.mock("@app/platform/core/screens/DashboardPage", () => ({ default: () => <p>home</p> }));

import { useAuth } from "@/stores/auth";
import App from "./App";

let at = "";
let moves = 0;
let seen = "";
function Where() {
  const { pathname, key } = useLocation();
  if (key !== seen) moves += 1;
  seen = key;
  at = pathname;
  if (moves > 20) throw new Error(`sent round in circles, now at ${pathname}`); // it never ends by itself
  return null;
}
const open = (path: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><App /><Where /></MemoryRouter>
  </QueryClientProvider>,
);

beforeEach(() => {
  at = "";
  moves = 0;
  seen = "";
  get.mockReset().mockImplementation(async (path: string) => {
    const slug = path.match(/^\/tenants\/resolve\/(.+)$/)?.[1];
    return slug ? { id: `id-${slug}`, name: slug, slug, active_modules: [] } : [];
  });
});
afterEach(cleanup);

const NAMES = ["al-amir", "gym", "sales", "print"];

it.each(NAMES)("a shop named %s opens at /c/ for whoever is signed in to it", async (slug) => {
  useAuth.setState({ token: "t", user: { id: "u1", tenant_id: `id-${slug}`, permissions: ["*"] }, tenant: { id: `id-${slug}`, name: slug, slug } } as never);
  open(`/c/${slug}`);
  await waitFor(() => expect(screen.getByText("the shop")).toBeTruthy());
  expect([at, moves]).toEqual([`/c/${slug}`, 1]);
});

it.each(NAMES)("a shop named %s asks at /c/ for its own sign-in", async (slug) => {
  useAuth.setState({ token: null, user: null, tenant: null } as never);
  open(`/c/${slug}`);
  await waitFor(() => expect(screen.getByText(`sign in to ${slug}`)).toBeTruthy());
  expect([at, moves]).toEqual([`/c/${slug}`, 1]);
});

it("a page's own word with no page behind it leads home, and stops there", async () => {
  useAuth.setState({ token: "t", user: { id: "u1", tenant_id: "id-al-amir", permissions: ["*"] }, tenant: { id: "id-al-amir", name: "x", slug: "al-amir" } } as never);
  open("/restaurant");
  await waitFor(() => expect(at).toBe("/c/al-amir"));
  await waitFor(() => expect(screen.getByText("the shop")).toBeTruthy());
});
