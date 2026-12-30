// @vitest-environment jsdom
// /website: open the site, edit it, see which products are on it. Pages and the site's data live in the
// Studio (user decisions 2026-11-25), which opens in a NEW browser tab (target _blank + noopener) with the
// page id in the query string, never a token; the ways to them are folded under «متقدّم».
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, configure, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({
  open: vi.fn(),
}));

// The published-products panel has its own suite, as the other screens do (websiteRoutes.test.tsx).
// The pages list reads /site/pages through the studio's own client; the stub returns
// whatever the case needs, so no request leaves the test.
const site = vi.hoisted(() => ({ listPages: vi.fn(), getPublicAccess: vi.fn(), delivery: vi.fn() }));
vi.mock("@app/platform/site/studio/sitePages", () => ({
  createSitePagesClient: () => ({ listPages: site.listPages, getPublicAccess: site.getPublicAccess }),
}));
vi.mock("@app/platform/site/simple/deliveryModel", () => ({ createDeliveryClient: () => ({ get: site.delivery }) }));
const tryOut = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: tryOut }));
vi.mock("./WebsitePublishedProducts", () => ({ default: () => <div data-testid="products-panel" /> }));
// The role's permissions (ERP-GAPS G6): each part of the tab shows for its own area.
const SITE_AREAS = ["inventory", "site.design", "site.orders", "site.customers", "site.messages", "site.settings"];
const auth = vi.hoisted(() => ({ perms: new Set<string>() }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) =>
    sel({ can: (p: string) => p.split("|").some((x) => auth.perms.has(x)) }),
}));

import WebsitePage from "./WebsitePage";
import { studioLaunchUrl } from "./studioLink";
import { getUILang, setUILang } from "@app/platform/site/studio/uiStrings";
import { useI18nStore } from "@/i18n";

vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => p }) }));

configure({ asyncUtilTimeout: 5000 }); // the page asks for its pages, then its address: a busy machine needs longer than 1 s

const mount = () => renderWithQuery(<MemoryRouter><WebsitePage /></MemoryRouter>);

const pageRow = (id: string, title: string, slug: string, status = "published") => ({
  id, slug, titles: { ar: title, en: title }, status, has_draft: false, published: status === "published",
  is_home: slug === "home", created_at: null, updated_at: null,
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

const HOME = pageRow("p1", "الرئيسية", "home");
const live = () => {
  site.listPages.mockResolvedValue({ items: [HOME, pageRow("p2", "من نحن", "about", "draft")] });
  site.getPublicAccess.mockResolvedValue({ enabled: true, host: "shop.example", url: "https://shop.example/home" });
};

describe("WebsitePage", () => {
  beforeEach(() => {
    vi.stubGlobal("open", state.open);
    site.getPublicAccess.mockResolvedValue({ enabled: false, host: null, url: null });
    tryOut.get.mockResolvedValue({ offered: false });
    site.delivery.mockResolvedValue({ zones: [], pickup: { enabled: true, address: null, address_en: null } });
  });

  it("opens a live site at its front page, and the Studio beside it", async () => {
    live();
    mount();
    const link = await screen.findByRole("link", { name: "افتح موقعك" });
    expect([link.getAttribute("href"), link.getAttribute("target"), link.getAttribute("rel")]).toEqual(["https://shop.example/", "_blank", "noopener noreferrer"]);
    expect(site.getPublicAccess).toHaveBeenCalledWith("p1");
    expect(screen.getByText(/شغّال على/).textContent).toContain("shop.example");
    fireEvent.click(screen.getByRole("button", { name: "عدّل موقعك" }));
    expect(state.open).toHaveBeenCalledWith("/studio-preview.html", "_blank", "noopener,noreferrer");
  });

  it.each([
    ["with no pages", [], "لسه ما بنيتش موقعك.", "ابني موقعك"],
    ["with a draft home page", [pageRow("p1", "الرئيسية", "home", "draft")], "موقعك لسه مش ظاهر للناس. كمّله وانشره.", "كمّل موقعك"],
    ["with a home page closed to visitors", [HOME], "موقعك لسه مش ظاهر للناس. كمّله وانشره.", "كمّل موقعك"],
  ])("%s, says so and offers the next step, never a link that leads nowhere", async (_name, items, says, button) => {
    site.listPages.mockResolvedValue({ items });
    mount();
    expect(await screen.findByText(says)).toBeTruthy();
    expect(screen.getByRole("button", { name: button })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "افتح موقعك" })).toBeNull();
  });

  it("opens the site in the new look in a tab of its own, only where it is offered", async () => {
    live();
    tryOut.get.mockResolvedValue({ offered: true });
    tryOut.post.mockResolvedValue({ url: "https://shop.example/_try/pass" });
    const tab = { opener: window, location: { replace: vi.fn() }, close: vi.fn() };
    state.open.mockReturnValueOnce(tab);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "جرّب الشكل الجديد" }));
    await waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith("https://shop.example/_try/pass"));
    expect(tryOut.get).toHaveBeenCalledWith("/site/try-out");
    expect([tryOut.post.mock.calls[0][0], tab.opener]).toEqual(["/site/try-out", null]);
    tryOut.post.mockRejectedValue(new Error("409"));
    state.open.mockReturnValueOnce(tab);
    fireEvent.click(screen.getByRole("button", { name: "جرّب الشكل الجديد" }));
    expect((await screen.findByRole("alert")).textContent).toBe("التجربة ما فتحتش. حاول تاني.");
    expect(tab.close).toHaveBeenCalled();
    cleanup();
    tryOut.get.mockResolvedValue({ offered: false });
    mount();
    await screen.findByRole("link", { name: "افتح موقعك" });
    expect(screen.queryByRole("button", { name: "جرّب الشكل الجديد" })).toBeNull();
  });

  it("closes the site for a while once asked, says so first, and opens it again", async () => {
    live();
    let closed = false;
    tryOut.get.mockImplementation(async (path: string) => (path === "/site/closed" ? { closed } : { offered: false }));
    tryOut.put.mockImplementation(async (_path: string, body: { closed: boolean }) => { closed = body.closed; return { closed }; });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "اقفل الموقع" }));
    const ask = await screen.findByRole("alertdialog", { name: "تقفل الموقع؟" });
    expect(tryOut.put).not.toHaveBeenCalled();
    // What stops, and what stays.
    expect(ask.textContent).toMatch(/هيقف:.*الزوار.*يطلب.*رسالة.*هيفضل:.*صفحاتك ومنتجاتك والطلبات/);
    fireEvent.click(within(ask).getByRole("button", { name: "سيبه مفتوح" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(tryOut.put).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "اقفل الموقع" }));
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "اقفل الموقع" }));
    expect(await screen.findByRole("heading", { name: "موقعك مقفول دلوقتي" })).toBeTruthy();
    expect(tryOut.put).toHaveBeenLastCalledWith("/site/closed", { closed: true });
    expect(screen.queryByRole("link", { name: "افتح موقعك" })).toBeNull();
    expect(screen.queryByText(/شغّال على/)).toBeNull();
    expect(screen.getByRole("link", { name: "شوف اللي بيظهر لهم" }).getAttribute("href")).toBe("https://shop.example/");

    tryOut.put.mockRejectedValueOnce(new Error("503"));
    fireEvent.click(screen.getByRole("button", { name: "افتح الموقع للزوار" }));
    expect((await screen.findByRole("alert")).textContent).toBe("الموقع لسه مقفول. حاول تاني.");
    fireEvent.click(screen.getByRole("button", { name: "افتح الموقع للزوار" }));
    expect(await screen.findByRole("link", { name: "افتح موقعك" })).toBeTruthy();
    expect(tryOut.put).toHaveBeenLastCalledWith("/site/closed", { closed: false });
  });

  it("closing and opening are for whoever has the site's settings", async () => {
    live();
    auth.perms = new Set(["site.design"]);
    tryOut.get.mockImplementation(async (path: string) => (path === "/site/closed" ? { closed: true } : { offered: false }));
    mount();
    expect(await screen.findByText("صاحب المحل هو اللي يقدر يفتحه.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "افتح الموقع للزوار" })).toBeNull();
  });

  it("says delivery isn't set only while it isn't", async () => {
    live();
    site.delivery.mockResolvedValue({ zones: [{ active: false }], pickup: { enabled: false, address: null, address_en: null } });
    mount();
    expect((await screen.findByRole("link", { name: "حدّد التوصيل" })).getAttribute("href")).toBe("/settings/delivery");
    cleanup();
    site.delivery.mockResolvedValue({ zones: [{ active: true }], pickup: { enabled: false, address: null, address_en: null } });
    mount();
    await screen.findByRole("link", { name: "افتح موقعك" });
    await waitFor(() => expect(site.delivery).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("link", { name: "حدّد التوصيل" })).toBeNull();
  });

  it("keeps the pages and the site's data one tap away, closed until asked for", async () => {
    live();
    mount();
    const advanced = (await screen.findByText("متقدّم")).closest("details")!;
    expect(advanced.open).toBe(false);
    expect(within(advanced).getAllByRole("listitem", { hidden: true }).map((li) => li.textContent)).toEqual(["الرئيسية/home", "من نحن/aboutمسودة"]);
    fireEvent.click(within(advanced).getByRole("button", { name: /من نحن/, hidden: true }));
    expect(state.open).toHaveBeenLastCalledWith("/studio-preview.html?page=p2", "_blank", "noopener,noreferrer");
    fireEvent.click(within(advanced).getByRole("button", { name: "بيانات الموقع", hidden: true }));
    expect(state.open).toHaveBeenLastCalledWith("/studio-preview.html?page=p1&panel=data", "_blank", "noopener,noreferrer");
  });

  it("offers a retry when the site's details do not load", async () => {
    site.listPages.mockRejectedValue(new Error("offline"));
    mount();
    expect(await screen.findByRole("alert", undefined, { timeout: 5000 })).toBeTruthy();
    live();
    fireEvent.click(screen.getByRole("button", { name: "حاول تاني" }));
    expect(await screen.findByRole("link", { name: "افتح موقعك" })).toBeTruthy();
  });

  it("syncs embedded Studio components to the ERP locale without persisting over the Studio choice", async () => {
    site.listPages.mockResolvedValue({ items: [] });
    useI18nStore.getState().setLocale("ar");
    mount();
    await waitFor(() => expect(getUILang()).toBe("ar"));
    // The Studio's own saved preference key is untouched by the ERP sync.
    expect(localStorage.getItem("mizan-studio-ui-lang")).toBeNull();
    useI18nStore.getState().setLocale("en");
    await waitFor(() => expect(getUILang()).toBe("en"));
    expect(localStorage.getItem("mizan-studio-ui-lang")).toBeNull();
  });
});
