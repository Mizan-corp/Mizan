// @vitest-environment jsdom
import { cleanup, configure, fireEvent, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: calls }));

import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import type { GuideCard, Guides } from "../api";
import GuidesPage from "../screens/GuidesPage";

configure({ asyncUtilTimeout: 5000 });

const service = { source: "helpdesk.services", id: "s1", kind: "service", name: "تنظيف داخلي", name_en: "Inside cleaning", price: null, price_en: null, photo: null, on_site: true };
const card = (more: Partial<GuideCard>): GuideCard =>
  ({ id: "g1", title: "اللابتوب بيسخن ليه؟", title_en: "Why does my laptop overheat?", photo_url: null, published: true, changed_at: new Date().toISOString(), record: service, ...more });
const answer = (items: GuideCard[], more: Partial<Guides> = {}): Guides =>
  ({ items, counts: { all: items.length, published: items.filter((g) => g.published).length, drafts: items.filter((g) => !g.published).length }, address: "https://shop.example/guides", ...more });

function mount(locale: "ar" | "en" = "ar") {
  useI18nStore.setState({ locale });
  document.documentElement.lang = locale;
  renderWithQuery(<MemoryRouter initialEntries={["/c/shop/guides"]}><GuidesPage /></MemoryRouter>);
}
beforeEach(() => { calls.get.mockReset(); });
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("the list of guides", () => {
  it("shows each with what it leads to and where it is, and opens it", async () => {
    calls.get.mockResolvedValue(answer([
      card({}),
      card({ id: "g2", title: "", title_en: "", published: false, record: null }),
      card({ id: "g3", title: "نوع الرامة", record: { ...service, kind: "product", name: "رامة DDR4", on_site: false } }),
      card({ id: "g4", title: "قديم", record: { ...service, name: "", name_en: "", on_site: false } }),
    ]));
    mount();
    const [first, second, third, fourth] = await screen.findAllByRole("link", { name: /على الموقع|مسودة/ }).then((l) => l.filter((a) => /guides\/g/.test(a.getAttribute("href") ?? "")));
    expect(first.getAttribute("href")).toBe("/c/shop/guides/g1");
    expect(first.textContent).toContain("تنظيف داخلي");
    expect(second.textContent).toContain("من غير عنوان");
    expect(second.textContent).toContain("لسه من غير خدمة أو منتج");
    expect(third.textContent).toContain("المنتج اللي في آخره مش على الموقع: رامة DDR4");
    expect(fourth.textContent).toContain("الخدمة اللي في آخره مش على الموقع");
    expect(fourth.textContent).not.toContain("الموقع:");
    expect(screen.getByRole("link", { name: "صفحة الأدلة على موقعك" }).getAttribute("href")).toBe("https://shop.example/guides");
    expect(screen.getByRole("link", { name: "دليل جديد" }).getAttribute("href")).toBe("/c/shop/guides/new");
  });

  it("filters by where they are, and searches once there are more than ten", async () => {
    calls.get.mockResolvedValue(answer([card({}), card({ id: "g2", published: false })], { counts: { all: 11, published: 9, drafts: 2 } }));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "مسودات 2" }));
    await waitFor(() => expect(calls.get).toHaveBeenLastCalledWith("/guides", { show: "drafts", q: undefined }));
    fireEvent.change(screen.getByRole("searchbox", { name: "دوّر في الأدلة" }), { target: { value: "رامة" } });
    await waitFor(() => expect(calls.get).toHaveBeenLastCalledWith("/guides", { show: "drafts", q: "رامة" }));
  });

  it("has no filter or search box for a few that are all in one place", async () => {
    calls.get.mockResolvedValue(answer([card({})]));
    mount();
    await screen.findByText("اللابتوب بيسخن ليه؟");
    expect(screen.queryByRole("group", { name: "اعرض" })).toBeNull();
    expect(screen.queryByRole("searchbox")).toBeNull();
  });

  it("starts a shop with none, with one button", async () => {
    calls.get.mockResolvedValue(answer([], { address: null }));
    mount();
    await screen.findByText("لسه مفيش أدلة");
    expect(screen.getAllByRole("link", { name: "دليل جديد" })).toHaveLength(1);
  });

  it("says when they couldn't be read, and tries again", async () => {
    calls.get.mockRejectedValueOnce(new Error("x")).mockResolvedValue(answer([card({})]));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "جرّب تاني" }));
    await screen.findByText("اللابتوب بيسخن ليه؟");
  });

  it("is in English for an English user, with the Arabic title of a guide that has no other", async () => {
    calls.get.mockResolvedValue(answer([card({}), card({ id: "g2", title: "نوع الرامة", title_en: "", published: false, record: null })]));
    mount("en");
    await screen.findByText("Why does my laptop overheat?");
    for (const said of ["Guides", "New guide", "Inside cleaning", "On the website", "No service or product yet", "All 2", "Drafts 1", "Today"]) expect(screen.getAllByText(said).length, said).toBeGreaterThan(0);
    expect(screen.getByText("نوع الرامة").getAttribute("lang")).toBe("ar");
    expect(arabicShown()).toEqual([]);
  });
});
