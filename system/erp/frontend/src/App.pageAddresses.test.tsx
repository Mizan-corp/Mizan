// @vitest-environment jsdom
// A page opened with no workspace in its address, as an on-site install may: it is that page, its links lead to the workspace's pages,
// and the menu lights its own item. After /c/ a word is the workspace's name, even one that is also a page's.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, renderHook, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";

vi.mock("@app/components/AppShell", () => ({ default: () => <p>the workspace</p> }));

import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import App from "./App";

let at = "";
function Where() {
  at = useLocation().pathname;
  return null;
}
const signedIn = (slug: string) => useAuth.setState({ token: "t", user: { id: "u1", tenant_id: "t1", permissions: ["*"] }, tenant: { id: "t1", name: "x", slug } } as never);
const open = (path: string) => render(
  <QueryClientProvider client={new QueryClient()}>
    <MemoryRouter initialEntries={[path]}><App /><Where /></MemoryRouter>
  </QueryClientProvider>,
);
beforeEach(() => signedIn("al-amir"));
afterEach(cleanup);

describe("an address with no workspace in it", () => {
  it.each(["/accounting/reports", "/repairs/tickets", "/website/orders", "/audit"])("%s is the page it says", (path) => {
    const { result } = renderHook(() => useTenantNav(), { wrapper: ({ children }) => <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter> });
    expect(result.current.tenantTo("/pos")).toBe("/c/al-amir/pos");
    expect([result.current.isPathActive(path), result.current.isPathActive("/reports")]).toEqual([true, false]);
  });

  it("goes home when there is no such page", async () => {
    open("/accounting/nothing-here");
    await waitFor(() => expect(at).toBe("/c/al-amir"));
  });
});

it("a workspace named like a page opens at its own address", async () => {
  signedIn("repairs");
  open("/c/repairs");
  await screen.findByText("the workspace");
  expect(at).toBe("/c/repairs");
});
