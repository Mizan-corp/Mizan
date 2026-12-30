// @vitest-environment jsdom
// The Website tab was seven sections on one scrolling page with one address (PLAN E1-15, ERP-GAPS §4).
// Each is its own screen: its own address and permission, back and forward between them, and a sub-menu
// that folds away on a phone.
import { Suspense } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";

const auth = vi.hoisted(() => ({ perms: new Set<string>() }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) =>
    sel({ can: (p: string) => p.split("|").some((x) => auth.perms.has(x)) }),
}));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => `/c/shop${p}` }) }));
vi.mock("@app/platform/site/studio/sitePages", () => ({ createSitePagesClient: () => ({ listPages: async () => ({ items: [] }) }) }));
const panel = (id: string) => ({ default: () => <div data-testid="panel">{id}</div> });
vi.mock("./WebsiteOrders", () => panel("orders"));
vi.mock("./WebsiteSubmissions", () => panel("messages"));
vi.mock("./WebsiteCustomers", () => panel("customers"));
vi.mock("./WebsitePublishedProducts", () => panel("site"));

import { useI18nStore } from "@/i18n";
import definition from "./index";
import { WEBSITE_SCREENS } from "./websiteScreens";
import { moduleDefinitions } from "@app/framework/registry";
import { ERP_PATH } from "@app/platform/site/simple/todayModel";

const ALL = ["inventory", "site.design", "site.orders", "site.customers", "site.messages", "site.settings"];
const routes = definition.routes ?? [];

function open(path: string) {
  const router = createMemoryRouter(
    [...routes.map((r) => ({ path: `/c/shop/${r.path}`, element: <Suspense fallback={null}><r.component /></Suspense> })),
      { path: "/c/shop/settings/delivery", element: <div data-testid="panel">delivery</div> }],
    { initialEntries: [`/c/shop${path}`] });
  render(<QueryClientProvider client={new QueryClient()}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}
// The first screen also waits for its code to load.
const shown = async (id: string) => waitFor(() => expect(screen.getByTestId("panel").textContent).toBe(id), { timeout: 15_000 });
const menu = () => screen.getByRole("navigation", { name: /أقسام الموقع|Website sections/ });

beforeEach(() => { auth.perms = new Set(ALL); });
afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

describe("the Website module's screens", () => {
  it("each has a route of its own, gated by its own area and the module", () => {
    expect(routes.map((r) => [r.path, r.perm, r.module])).toEqual([
      ["website", "site.design|site.orders|site.customers|site.messages|site.settings", "website"],
      ["website/orders", "site.orders", "website"],
      ["website/messages", "site.messages", "website"],
      ["website/customers", "site.customers", "website"],
      ["website/delivery", "site.settings", "website"],
    ]);
  });

  it.each(WEBSITE_SCREENS.filter((s) => s.id !== "delivery").map((s) => [s.path, s.id, s.label] as const))("%s shows only its own part, marked in the menu", async (path, id, label) => {
    open(path);
    await shown(id);
    expect(screen.getAllByTestId("panel")).toHaveLength(1);
    const current = within(menu()).getAllByRole("link", { hidden: true }).filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual([label]);
  });

  it("is where the Studio's «افتح في ميزان» goes for an order and a message", () => {
    const paths = moduleDefinitions.flatMap((m) => m.routes ?? []).map((r) => `/${r.path}`);
    for (const to of [ERP_PATH.order, ERP_PATH.message]) expect(paths).toContain(to);
    expect([ERP_PATH.order, ERP_PATH.message]).toEqual(["/website/orders", "/website/messages"]);
  });

  it("goes back and forward between them", async () => {
    const router = open("/website/orders");
    await shown("orders");
    fireEvent.click(within(menu()).getByRole("link", { name: "الرسائل", hidden: true }));
    await shown("messages");
    expect(router.state.location.pathname).toBe("/c/shop/website/messages");
    fireEvent.click(within(menu()).getByRole("link", { name: "العملاء", hidden: true }));
    await shown("customers");
    await act(() => router.navigate(-1));
    await shown("messages");
    await act(() => router.navigate(-1));
    await shown("orders");
    await act(() => router.navigate(1));
    await shown("messages");
  });

  it.each([
    [["site.orders"], "/website/orders", "orders", []],
    [["site.messages"], "/website/messages", "messages", []],
    [["site.customers", "site.messages"], "/website/messages", "messages", ["الرسائل", "العملاء"]],
  ] as const)("a role with %j opens /website on its first screen, and Back leaves it", async (perms, path, id, links) => {
    auth.perms = new Set(perms);
    const router = open("/website");
    await shown(id);
    expect(router.state.location.pathname).toBe(`/c/shop${path}`);
    expect(router.state.historyAction).toBe("REPLACE");
    // Only its own areas in the menu; no menu for a single one.
    expect(screen.queryByRole("navigation") ? within(menu()).getAllByRole("link", { hidden: true }).map((a) => a.textContent) : []).toEqual(links);
    expect(screen.queryByRole("button", { name: /موقعك/ })).toBeNull();
    // One screen has no menu to name it, so the page does.
    if (!links.length) expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(WEBSITE_SCREENS.find((s) => s.id === id)!.label);
  });

  it.each(["/website", "/website/delivery"])("opens delivery on its settings page, from %s", async (path) => {
    auth.perms = new Set(["site.settings"]);
    const router = open(path);
    await shown("delivery");
    expect(router.state.location.pathname).toBe("/c/shop/settings/delivery");
    expect(router.state.historyAction).toBe("REPLACE");
  });

  it("keeps the other screens in view on the site's own, so a phone shows what came in", async () => {
    open("/website");
    await shown("site");
    expect(within(menu()).queryByRole("button")).toBeNull();
    expect(within(menu()).getByRole("list").className).not.toMatch(/(^| )hidden( |$)/);
  });

  it("folds the menu behind one button on a phone, which names the screen open now", async () => {
    open("/website/orders");
    await shown("orders");
    const button = within(menu()).getByRole("button", { name: /الطلبات/ });
    const list = document.getElementById(button.getAttribute("aria-controls")!)!;
    expect(button.className).toContain("md:hidden");
    expect([button.getAttribute("aria-expanded"), list.className.split(" ").includes("hidden")]).toEqual(["false", true]);
    expect(list.className).toContain("md:flex"); // always open from tablet width up
    fireEvent.click(button);
    expect([button.getAttribute("aria-expanded"), list.className.split(" ").includes("hidden")]).toEqual(["true", false]);
    fireEvent.click(within(menu()).getByRole("link", { name: "الرسائل" }));
    await shown("messages");
    expect(within(menu()).getByRole("button", { name: /الرسائل/ }).getAttribute("aria-expanded")).toBe("false");
  });

  it("is in English on an English screen", async () => {
    useI18nStore.getState().setLocale("en");
    open("/website/messages");
    await shown("messages");
    await waitFor(() => expect(within(menu()).getAllByRole("link", { hidden: true }).map((a) => a.textContent)).toEqual(
      ["Site", "Orders", "Messages", "Customers", "Delivery"]));
  });
});
