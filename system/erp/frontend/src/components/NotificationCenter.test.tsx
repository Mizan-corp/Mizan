// @vitest-environment jsdom
// The bell and its panel (NotificationCenter): every button has an accessible name of its own. A
// `title` tooltip alone is not one: screen readers treat it unevenly, and touch and keyboard users
// never see it. The buttons on a notification name it («امسح التنبيه: …»), so a screen reader user
// knows which one they delete, and the bell says how many are unread. Arabic and English.
// Decorative icons are hidden from screen readers (docs/ui-ux-kit); each row's «عرض» link names its
// notification too, so no two controls in the panel sound the same.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const ORDER = "طلب جديد من الموقع #1042";
const STOCK = "Low stock: Panadol 500";
const SYNCED = "تمت مزامنة المتجر";

function item(id: string, title: string, is_read: boolean, extra: Record<string, unknown> = {}) {
  return {
    id, title, is_read, type: "system", severity: "info", body: "نص التنبيه", link: null, data: {},
    read_at: is_read ? "2026-12-25T08:00:00Z" : null, created_at: "2026-12-25T07:00:00Z", ...extra,
  };
}

const state = vi.hoisted(() => ({
  locale: "ar" as "ar" | "en",
  data: { unread_count: 0, total_count: 0, items: [] as unknown[] },
  del: vi.fn(async () => ({})),
  scan: { generated_count: 0, message: "" },
  toast: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async () => state.data),
    post: vi.fn(async () => state.scan),
    del: state.del,
  },
}));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn() } }));
vi.mock("sonner", () => ({ toast: state.toast }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (path: string) => path }) }));
vi.mock("@/i18n", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/i18n")>()),
  useI18nStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: state.locale }),
}));

import { NotificationCenter } from "./NotificationCenter";

afterEach(() => {
  cleanup();
  state.del.mockClear();
  state.toast.success.mockClear();
  state.scan = { generated_count: 0, message: "" };
});

function withThree() {
  state.data = {
    unread_count: 2,
    total_count: 3,
    items: [
      item("n1", ORDER, false, { type: "storefront_order", link: "/sales/1042" }),
      item("n2", STOCK, false, { type: "low_stock", severity: "warning", link: "/inventory/products/7" }),
      item("n3", SYNCED, true, { severity: "success" }),
    ],
  };
}

function renderBell() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <NotificationCenter />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return document.querySelector<HTMLButtonElement>('[data-slot="popover-trigger"]')!;
}

async function openPanel(shown = ORDER) {
  const bell = renderBell();
  await waitFor(() => expect(bell.textContent).toBe(state.data.unread_count > 9 ? "9+" : state.data.unread_count ? String(state.data.unread_count) : ""));
  fireEvent.click(bell);
  await screen.findByText(shown);
}

describe("NotificationCenter accessible names", () => {
  it.each(["ar", "en"] as const)(
    "every button in the bell and its panel has a name without its title (%s)",
    async (locale) => {
      state.locale = locale;
      withThree();
      await openPanel();
      for (const el of document.querySelectorAll("[title]")) el.removeAttribute("title");

      const buttons = screen.getAllByRole("button");
      const named = new Set(screen.queryAllByRole("button", { name: /\S/ }));
      // The bell; refresh and «قراءة الكل»; five filters; per notification: delete, and mark as
      // read on the two unread ones.
      expect(buttons.length).toBeGreaterThanOrEqual(13);
      expect(buttons.filter((b) => !named.has(b)).map((b) => b.outerHTML.slice(0, 200))).toEqual([]);
    },
  );

  it.each([
    ["ar", "علّمه كمقروء: ", "امسح التنبيه: ", "التنبيهات: تنبيهين مش مقروءين", "غير مقروء"],
    ["en", "Mark as read: ", "Delete notification: ", "Notifications, 2 unread", "Unread"],
  ] as const)("a notification's buttons name it (%s)", async (locale, read, del, bell, unread) => {
    state.locale = locale;
    withThree();
    await openPanel();

    expect(screen.getByRole("button", { name: bell })).toBeTruthy();
    for (const title of [ORDER, STOCK]) {
      expect(screen.getByRole("button", { name: read + title })).toBeTruthy();
      expect(screen.getByRole("button", { name: del + title })).toBeTruthy();
    }
    expect(screen.queryByRole("button", { name: read + SYNCED })).toBeNull();
    expect(screen.getByRole("button", { name: del + SYNCED })).toBeTruthy();
    expect(screen.getAllByRole("img", { name: unread })).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: del + STOCK }));
    await waitFor(() => expect(state.del).toHaveBeenCalledWith("/notifications/n2"));
  });

  it.each([
    ["ar", 12, "التنبيهات: 12 تنبيه مش مقروء"],
    ["en", 12, "Notifications, 12 unread"],
    ["ar", 0, "التنبيهات"],
    ["en", 0, "Notifications"],
  ] as const)("the bell says the real unread count, not the badge's 9+ (%s, %i)", async (locale, count, name) => {
    state.locale = locale;
    state.data = { unread_count: count, total_count: count, items: [] };
    renderBell();
    expect(await screen.findByRole("button", { name })).toBeTruthy();
  });
});

const panel = () => document.querySelector<HTMLElement>('[data-slot="popover-content"]')!;

/** Every element of `role` in `container` with its accessible name, as testing-library computes it. */
function namesOf(container: HTMLElement, role: "button" | "link") {
  const found: string[] = [];
  within(container).queryAllByRole(role, {
    name: (name: string) => {
      found.push(name);
      return false;
    },
  });
  return found;
}

describe("NotificationCenter icons and links", () => {
  it.each(["three notifications", "none"] as const)(
    "every icon is hidden from screen readers or the labelled content of a control (%s)",
    async (which) => {
      state.locale = "ar";
      if (which === "none") {
        state.data = { unread_count: 0, total_count: 0, items: [] };
        fireEvent.click(renderBell());
        await screen.findByText("مفيش تنبيهات جديدة");
      } else {
        withThree();
        await openPanel();
      }

      const icons = [...document.querySelectorAll(
        '[data-slot="popover-trigger"] svg, [data-slot="popover-content"] svg, [data-slot="popover-content"] [role="img"]',
      )];
      expect(icons.length).toBeGreaterThanOrEqual(which === "none" ? 4 : 10);
      const exposed = icons.filter((icon) => {
        if (icon.closest('[aria-hidden="true"]')) return false;
        if (icon.getAttribute("role") === "img" && icon.getAttribute("aria-label")?.trim()) return false;
        return !icon.closest("button, a")?.getAttribute("aria-label")?.trim();
      });
      expect(exposed.map((icon) => icon.outerHTML.slice(0, 120))).toEqual([]);
    },
  );

  it.each([
    ["ar", "عرض التنبيه: "],
    ["en", "View notification: "],
  ] as const)("each row's «عرض» link is named after its notification (%s)", async (locale, view) => {
    state.locale = locale;
    withThree();
    await openPanel();

    expect(screen.getByRole("link", { name: view + ORDER }).getAttribute("href")).toBe("/sales/1042");
    expect(screen.getByRole("link", { name: view + STOCK }).getAttribute("href")).toBe("/inventory/products/7");
    expect(screen.queryByRole("link", { name: view + SYNCED })).toBeNull();
    expect(screen.getAllByRole("link")).toHaveLength(2);
  });

  it.each(["ar", "en"] as const)("no two buttons or links in the panel share a name (%s)", async (locale) => {
    state.locale = locale;
    withThree();
    await openPanel();

    const names = [...namesOf(panel(), "button"), ...namesOf(panel(), "link")];
    // Refresh, «قراءة الكل», five filters, mark as read on two rows, delete on three, two «عرض».
    expect(names).toHaveLength(14);
    expect(names.filter((name, i) => names.indexOf(name) !== i)).toEqual([]);
  });
});

// The panel in English (E1-06b, sf4): the bell, the rows, «عرض», «تحديد كمقروء», the filters and the
// empty state had English names (#507) but Arabic words. These rows' titles are English already;
// a notification's own two languages are below.
describe("NotificationCenter in English", () => {
  const english = () => {
    state.data = {
      unread_count: 1,
      total_count: 2,
      items: [
        item("e1", "New website order #1042", false, { type: "storefront_order", link: "/sales/1042", body: "Wirya: 315 EGP" }),
        item("e2", STOCK, true, { type: "low_stock", severity: "warning", body: "3 left" }),
      ],
    };
  };

  it("writes the panel, its rows and its filters in English, left to right", async () => {
    state.locale = "en";
    english();
    const bell = renderBell();
    await waitFor(() => expect(bell.textContent).toContain("1"));
    fireEvent.click(bell);
    await screen.findByText("New website order #1042");
    expect(panel().getAttribute("dir")).toBe("ltr");
    for (const text of ["Notifications", "1 new", "Mark all read", "All", "Unread", "Orders", "Stock", "Billing", "View", "Warning"]) {
      expect(within(panel()).getAllByText(text).length, text).toBeGreaterThan(0);
    }
    expect(arabicShown()).toEqual([]);
  });

  it("says there is nothing new in English", async () => {
    state.locale = "en";
    state.data = { unread_count: 0, total_count: 0, items: [] };
    fireEvent.click(renderBell());
    await screen.findByText("No new notifications");
    expect(arabicShown()).toEqual([]);
  });
});

// A notification's own words (v170): Mizan writes each one in Arabic and in English (title_en,
// body_en) and the panel shows the screen's language. One written before has only its Arabic: an
// English screen shows it as written, marked as Arabic, and its buttons name it by it.
describe("A notification in both languages", () => {
  const ORDER_AR = "طلب متجر إلكتروني جديد (ORD-2612-0001)";
  const ORDER_EN = "New online shop order (ORD-2612-0001)";
  const OLD = "تنبيه: انخفاض المخزون عن حد إعادة الطلب";
  const both = () => {
    state.data = {
      unread_count: 2,
      total_count: 2,
      items: [
        item("b1", ORDER_AR, false, {
          type: "storefront_order", link: "/storefront", title_en: ORDER_EN,
          body: "قام العميل «Wirya» بإرسال طلب جديد بقيمة 315 ج.م بانتظار التجهيز.",
          body_en: "Wirya placed a new order worth 315 EGP, waiting to be prepared.",
        }),
        // Written in English with the shop's Arabic name of a product that has no English one.
        item("b3", "تنبيه: أصناف قاربت على النفاد بالمستودع", true, {
          type: "low_stock", severity: "warning", title_en: "Products running low in stock",
          body: "يوجد 1 منتجات وصلت للحد الأدنى للمخزون ومنها: (زبادي).",
          body_en: "1 product reached the minimum stock, including: (زبادي). Please raise a purchase order.",
        }),
        item("b2", OLD, false, { type: "low_stock", severity: "warning", link: "/inventory", title_en: null,
                                 body: "وصلت 1 منتجات للحد الأدنى لإعادة الطلب", body_en: null }),
      ],
    };
  };

  async function open() {
    const bell = renderBell();
    await waitFor(() => expect(bell.textContent).toContain("2"));
    fireEvent.click(bell);
  }

  it("shows a notification's English on an English screen, and an older one's Arabic marked as Arabic", async () => {
    state.locale = "en";
    both();
    await open();
    await screen.findByText(ORDER_EN);
    expect(screen.getByText("Wirya placed a new order worth 315 EGP, waiting to be prepared.")).toBeTruthy();
    expect(screen.queryByText(ORDER_AR)).toBeNull();
    expect(screen.getByRole("button", { name: "Mark as read: " + ORDER_EN })).toBeTruthy();
    expect(screen.getByRole("link", { name: "View notification: " + ORDER_EN })).toBeTruthy();

    expect(screen.getByText(OLD).getAttribute("lang")).toBe("ar");
    expect(screen.getByText("وصلت 1 منتجات للحد الأدنى لإعادة الطلب").getAttribute("lang")).toBe("ar");
    expect(screen.getByText(ORDER_EN).getAttribute("lang")).toBeNull();
    expect(screen.getByRole("button", { name: "Delete notification: " + OLD })).toBeTruthy();
    // The English sentence stays English (not marked Arabic) around the product's Arabic name.
    const english = screen.getByText(/^1 product reached the minimum stock/);
    expect(english.getAttribute("lang")).toBeNull();
    expect(arabicShown(document.body, [OLD, "زبادي"]).filter((t) => !t.includes("زبادي"))).toEqual([]);
  });

  // dir="auto" follows the first letter: a customer's Arabic name turned the English sentence around.
  it("lays an English sentence out left to right when it starts with an Arabic name", async () => {
    state.locale = "en";
    const said = "محمد عبد الله placed a new order worth 315 EGP, waiting to be prepared.";
    state.data = { unread_count: 2, total_count: 2, items: [
      item("d1", ORDER_AR, false, { title_en: ORDER_EN, body: "قام العميل «محمد عبد الله» بإرسال طلب جديد", body_en: said }),
      item("d2", OLD, false, { title_en: null, body_en: null }),
    ] };
    await open();
    expect((await screen.findByText(said)).getAttribute("dir")).toBe("ltr");
    expect(screen.getByText(ORDER_EN).getAttribute("dir")).toBe("ltr");
    expect(screen.getByText(OLD).getAttribute("dir")).toBe("auto");
  });

  it("shows the Arabic on an Arabic screen", async () => {
    state.locale = "ar";
    both();
    await open();
    await screen.findByText(ORDER_AR);
    expect(screen.queryByText(ORDER_EN)).toBeNull();
    expect(screen.getByRole("button", { name: "علّمه كمقروء: " + ORDER_AR })).toBeTruthy();
    expect(screen.getByText(ORDER_AR).closest("[lang]")?.getAttribute("lang") ?? null).not.toBe("en");
  });

  it.each([
    ["en", 2, "2 new alerts"],
    ["en", 0, "No new alerts"],
    ["ar", 2, "2 تنبيهات جديدة"],
  ] as const)("the scan says what it found in the screen's language (%s, %i)", async (locale, count, said) => {
    state.locale = locale;
    state.scan = { generated_count: count, message: count ? `${count} تنبيهات جديدة` : "مفيش تنبيهات جديدة" };
    both();
    await open();
    await screen.findByText(locale === "en" ? ORDER_EN : ORDER_AR);
    const refresh = locale === "en" ? "Check and refresh notifications" : "شوف التنبيهات الجديدة";
    fireEvent.click(screen.getByRole("button", { name: refresh }));
    await waitFor(() => expect(state.toast.success).toHaveBeenCalledWith(said));
  });
});

// Numbers in Arabic: «منذ 5 ساعة» and «1 جديد» showed (the tester, 28 Dec).
describe("the bell's counts and touch sizes", () => {
  const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000 - 5_000).toISOString();
  const TIMES = [
    [1, "من دقيقة", "1 min ago"], [2, "من دقيقتين", "2 min ago"], [5, "من 5 دقايق", "5 min ago"], [11, "من 11 دقيقة", "11 min ago"],
    [60, "من ساعة", "1 h ago"], [120, "من ساعتين", "2 h ago"], [300, "من 5 ساعات", "5 h ago"], [660, "من 11 ساعة", "11 h ago"],
    [1440, "من يوم", "1 day ago"], [2880, "من يومين", "2 days ago"], [4320, "من 3 أيام", "3 days ago"], [17280, "من 12 يوم", "12 days ago"],
  ] as const;

  it.each(["ar", "en"] as const)("says how long ago in the right form (%s)", async (locale) => {
    state.locale = locale;
    state.data = { unread_count: 0, total_count: TIMES.length, items: TIMES.map(([m], i) => item(`t${i}`, `n${i}`, true, { created_at: ago(m) })) };
    await openPanel("n0");
    for (const [, ar, en] of TIMES) expect(within(panel()).getAllByText(locale === "ar" ? ar : en)).toHaveLength(1);
  });

  it.each([[1, "واحد جديد"], [2, "اتنين جداد"], [3, "3 جديدة"], [11, "11 جديد"]] as const)(
    "counts what is new (%i)", async (unread_count, text) => {
      state.locale = "ar";
      state.data = { unread_count, total_count: 1, items: [item("n1", ORDER, false)] };
      await openPanel();
      // `num` is left to right, for a number alone: on the phrase it read «جديدة 3».
      expect(within(panel()).getByText(text).classList.contains("num")).toBe(false);
    });

  it("has no line below the list", async () => {
    state.locale = "ar";
    withThree();
    await openPanel();
    expect(panel().lastElementChild!.textContent).toContain(SYNCED);
  });

  it("gives every control of the panel 44 px on a phone, and the number stays on the bell", async () => {
    state.locale = "ar";
    withThree();
    await openPanel();
    const controls = [...within(panel()).getAllByRole("button"), ...within(panel()).getAllByRole("link")];
    expect(controls.filter((c) => !/max-lg:(size-11|h-11|min-h-11)/.test(c.className)).map((c) => c.getAttribute("aria-label") ?? c.textContent)).toEqual([]);
    const badge = [...document.querySelectorAll("span.absolute")].find((s) => s.textContent === "2")!;
    expect(badge.parentElement!.querySelector("svg")).not.toBeNull(); // placed by the icon, not by the 44 px button
  });
});
