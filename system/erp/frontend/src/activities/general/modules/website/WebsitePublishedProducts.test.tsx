// @vitest-environment jsdom
// The products on the site, once: a read-only view over the existing consent endpoints. A product that
// left the catalogue is named or left out, never shown as its id.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useAuth } from "@/stores/auth";
import { renderWithQuery } from "@app/testing/renderWithQuery";

vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => `/c/shop${p}` }) }));

import WebsitePublishedProducts from "./WebsitePublishedProducts";

const CARDS = {
  value: {
    show_price: true,
    show_image: false,
    show_description: true,
    currency: "EGP",
  },
};
const CHOICES = {
  products: {
    shown: [
      { id: "p1", name: "عصير ليمون" },
      { id: "p2", name: "تشيز كيك" },
    ],
  },
};

const mount = () => renderWithQuery(<MemoryRouter><WebsitePublishedProducts apiBase="/api" /></MemoryRouter>);

function stubFetch(cards: unknown = CARDS, choices: unknown = CHOICES, fail = false, simple = true) {
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    if (fail) return new Response("{}", { status: 500 });
    const payload = input.includes("/cards") ? cards : input.includes("/simple/state") ? { enabled: simple } : choices;
    return new Response(JSON.stringify(payload), { headers: { "Content-Type": "application/json" } });
  }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("WebsitePublishedProducts", () => {
  it("asks with the session's token: a shop opened from the owner panel has no cookie", async () => {
    stubFetch();
    useAuth.setState({ token: "handed-over" });
    mount();
    await screen.findByText("عصير ليمون");
    useAuth.setState({ token: null });
    const sent = vi.mocked(fetch).mock.calls.filter(([url]) => String(url).includes("/site/module-settings/"));
    expect(sent.map(([, init]) => (init?.headers as Record<string, string>).Authorization)).toEqual(["Bearer handed-over", "Bearer handed-over"]);
  });

  it("says how many are on the site and names them, with the way to choose", async () => {
    stubFetch();
    mount();
    expect(await screen.findByText("عصير ليمون")).toBeTruthy();
    expect(screen.getByText("تشيز كيك")).toBeTruthy();
    expect(screen.getByText("2 منتج · السعر ظاهر · الصورة مخفية")).toBeTruthy();
    expect(screen.getByRole("link", { name: "اختار المنتجات" }).getAttribute("href")).toBe("/c/shop/inventory");
    expect(screen.queryByRole("button", { name: /شوف الكل/ })).toBeNull();
  });

  it("opens the Studio to choose them where the product has no switch of its own", async () => {
    const open = vi.fn();
    stubFetch(CARDS, CHOICES, false, false);
    vi.stubGlobal("open", open);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "اختار المنتجات" }));
    expect(open).toHaveBeenCalledWith("/studio-preview.html", "_blank", "noopener,noreferrer");
  });

  it("names a product that stopped being sold, and never shows an id", async () => {
    stubFetch(CARDS, { products: { ...CHOICES.products, unavailable: [
      { id: "off", name: "شاشة قديمة", reason: "inactive" }, { id: "deleted", name: null, reason: "missing" },
    ] } });
    mount();
    expect(await screen.findByText(/^2 منتج/)).toBeTruthy();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["عصير ليمون", "تشيز كيك"]);
    expect(screen.getByText(/متوقّفة عن البيع/).textContent).toContain("شاشة قديمة");
    expect(document.body.textContent).not.toMatch(/deleted|off/);
  });

  it("counts what a visitor sees, not a product still in the cards' list after it was hidden", async () => {
    stubFetch({ value: { ...CARDS.value, products: ["p1", "p2", "hidden"] } },
      { products: { ...CHOICES.products, items: [...CHOICES.products.shown, { id: "hidden", name: "كيك مخفي" }] } });
    mount();
    expect(await screen.findByText(/^2 منتج/)).toBeTruthy();
    expect(screen.queryByText("كيك مخفي")).toBeNull();
  });

  it("shows the first names of a long list, and all of them when asked", async () => {
    const items = Array.from({ length: 48 }, (_, i) => ({ id: `x${i}`, name: `منتج رقم ${i + 1}` }));
    stubFetch(CARDS, { products: { shown: items } });
    mount();
    const more = await screen.findByRole("button", { name: "شوف الكل (48)" });
    expect(screen.queryByText("منتج رقم 9")).toBeNull();
    fireEvent.click(more);
    expect(screen.getByText("منتج رقم 48")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "اعرض أقل" }));
    expect(screen.queryByText("منتج رقم 48")).toBeNull();
  });

  it("shows the empty state, with the same way to choose, when nothing is on the site", async () => {
    stubFetch({ value: { show_price: false, show_image: false } }, { products: { shown: [] } });
    mount();
    expect(await screen.findByText("لسه مفيش منتجات على موقعك")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "اختار المنتجات" })).toHaveLength(1);
  });

  it("shows the retry state on failure and reloads", async () => {
    stubFetch(undefined, undefined, true);
    mount();
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة/ });
    stubFetch();
    fireEvent.click(retry);
    expect(await screen.findByText("عصير ليمون")).toBeTruthy();
  });
});
