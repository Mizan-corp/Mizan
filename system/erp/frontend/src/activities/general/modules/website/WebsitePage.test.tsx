// @vitest-environment jsdom
// Website tab (user decisions 2026-11-25, revised split approved 19:05): the full
// page lifecycle lives in Studio; the Website tab owns modules data/access/orders
// and launches the standalone Studio in a NEW full browser tab (target _blank +
// noopener) with the page id in the query string, never a token.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const state = vi.hoisted(() => ({
  open: vi.fn(),
}));

vi.mock("@app/platform/site/studio/WebsiteModuleSettings", () => ({ default: () => null }));
// Orders and published-products panels have their own suites.
vi.mock("./WebsiteOrders", () => ({ default: () => <div data-testid="orders-panel" /> }));
vi.mock("./WebsiteMaintenance", () => ({ default: () => <div data-testid="maintenance-panel" /> }));
// The pages list reads /site/pages through the studio's own client; the stub returns
// whatever the case needs, so no request leaves the test.
const site = vi.hoisted(() => ({ listPages: vi.fn() }));
vi.mock("@app/platform/site/studio/sitePages", () => ({
  createSitePagesClient: () => ({ listPages: site.listPages }),
}));
vi.mock("./WebsitePublishedProducts", () => ({ default: () => <div data-testid="products-panel" /> }));
vi.mock("./WebsiteDelivery", () => ({ default: () => <div data-testid="delivery-panel" /> }));
vi.mock("./WebsiteCustomers", () => ({ default: () => <div data-testid="customers-panel" /> }));
vi.mock("./WebsiteSubmissions", () => ({ default: () => <div data-testid="messages-panel" /> }));
// The role's permissions (ERP-GAPS G6): each part of the tab shows for its own area.
const SITE_AREAS = ["site.design", "site.orders", "site.customers", "site.messages", "site.settings"];
const auth = vi.hoisted(() => ({ perms: new Set<string>() }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) =>
    sel({ can: (p: string) => p.split("|").some((x) => auth.perms.has(x)) }),
}));

import WebsitePage, { studioLaunchUrl } from "./WebsitePage";
import { getUILang, setUILang } from "@app/platform/site/studio/uiStrings";
import { useI18nStore } from "@/i18n";

const pageRow = (id: string, title: string, slug: string, status = "published") => ({
  id, slug, titles: { ar: title, en: title }, status, has_draft: false, published: status === "published",
  is_home: false, created_at: null, updated_at: null,
});

beforeEach(() => {
  auth.perms = new Set(SITE_AREAS);
});

afterEach(() => {
  site.listPages.mockReset();
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  useI18nStore.getState().setLocale("ar");
  setUILang("en");
  localStorage.clear();
});

describe("studioLaunchUrl", () => {
  it("carries only the page id in the query string", () => {
    expect(studioLaunchUrl("p1")).toBe("/studio-preview.html?page=p1");
    expect(studioLaunchUrl()).toBe("/studio-preview.html");
  });
});

describe("WebsitePage", () => {
  it("launches the standalone Studio in a new tab from the header action", () => {
    site.listPages.mockResolvedValue({ items: [] });
    vi.stubGlobal("open", state.open);
    render(<WebsitePage />);
    fireEvent.click(screen.getByRole("button", { name: /فتح Studio/ }));
    expect(state.open).toHaveBeenCalledWith("/studio-preview.html", "_blank", "noopener,noreferrer");
  });

  it("mounts the orders, maintenance and published-products surfaces", () => {
    site.listPages.mockResolvedValue({ items: [] });
    render(<WebsitePage />);
    expect(screen.getByTestId("orders-panel")).toBeTruthy();
    expect(screen.getByTestId("maintenance-panel")).toBeTruthy();
    expect(screen.getByTestId("products-panel")).toBeTruthy();
  });

  it("shows a role with only site.orders the orders and repair tracking, and no Studio, pages or codes", () => {
    auth.perms = new Set(["site.orders"]);
    site.listPages.mockResolvedValue({ items: [] });
    render(<WebsitePage />);
    expect(screen.getByTestId("orders-panel")).toBeTruthy();
    expect(screen.getByTestId("maintenance-panel")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /فتح Studio/ })).toBeNull();
    expect(screen.queryByRole("region", { name: "صفحات الموقع" })).toBeNull();
    expect(site.listPages).not.toHaveBeenCalled();
    for (const id of ["customers-panel", "messages-panel", "delivery-panel", "products-panel"]) {
      expect(screen.queryByTestId(id)).toBeNull();
    }
    expect(screen.queryByRole("region", { name: "بيانات الموقع" })).toBeNull();
  });

  it("gives each area its own part of the tab", () => {
    site.listPages.mockResolvedValue({ items: [] });
    const parts: Record<string, string[]> = {
      "site.customers": ["customers-panel"],
      "site.messages": ["messages-panel"],
      "site.settings": ["delivery-panel"],
      "site.design": ["products-panel"],
    };
    for (const [perm, ids] of Object.entries(parts)) {
      auth.perms = new Set([perm]);
      const { unmount } = render(<WebsitePage />);
      const shown = ["orders-panel", "maintenance-panel", "customers-panel", "messages-panel", "delivery-panel", "products-panel"]
        .filter((id) => screen.queryByTestId(id));
      expect(shown).toEqual(ids);
      expect(!!screen.queryByRole("button", { name: /فتح Studio/ })).toBe(perm === "site.design");
      unmount();
    }
  });

  // 2026-12-09: the page rows are navigation, not management. Each row opens the Studio
  // on that page so the owner reaches any page in two clicks; creating, designing,
  // publishing, renaming and archiving stay in Studio (the 2026-11-25 split).
  it("opens the Studio on a page when its row is clicked", async () => {
    site.listPages.mockResolvedValue({ items: [pageRow("p1", "الرئيسية", "home"), pageRow("p2", "من نحن", "about", "draft")] });
    vi.stubGlobal("open", state.open);
    render(<WebsitePage />);
    fireEvent.click(await screen.findByRole("button", { name: /من نحن/ }));
    expect(state.open).toHaveBeenCalledWith("/studio-preview.html?page=p2", "_blank", "noopener,noreferrer");
  });

  it("keeps page lifecycle in Studio: the list has no create, publish, rename or archive action", async () => {
    site.listPages.mockResolvedValue({ items: [pageRow("p1", "الرئيسية", "home")] });
    render(<WebsitePage />);
    await screen.findByRole("button", { name: /الرئيسية/ });
    expect(screen.queryByRole("button", { name: /صفحة جديدة/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /نشر|أرشفة|إعادة تسمية/ })).toBeNull();
  });

  it("says there are no pages yet instead of showing an empty list", async () => {
    site.listPages.mockResolvedValue({ items: [] });
    render(<WebsitePage />);
    expect(await screen.findByText(/لسه مفيش صفحات/)).toBeTruthy();
  });

  it("offers a retry when the pages do not load", async () => {
    site.listPages.mockRejectedValueOnce(new Error("offline"));
    render(<WebsitePage />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    site.listPages.mockResolvedValue({ items: [pageRow("p1", "الرئيسية", "home")] });
    fireEvent.click(screen.getByRole("button", { name: "حاول تاني" }));
    expect(await screen.findByRole("button", { name: /الرئيسية/ })).toBeTruthy();
  });

  it("syncs embedded Studio components to the ERP locale without persisting over the Studio choice", async () => {
    site.listPages.mockResolvedValue({ items: [] });
    useI18nStore.getState().setLocale("ar");
    render(<WebsitePage />);
    await waitFor(() => expect(getUILang()).toBe("ar"));
    // The Studio's own saved preference key is untouched by the ERP sync.
    expect(localStorage.getItem("mizan-studio-ui-lang")).toBeNull();
    useI18nStore.getState().setLocale("en");
    await waitFor(() => expect(getUILang()).toBe("en"));
    expect(localStorage.getItem("mizan-studio-ui-lang")).toBeNull();
  });
});
