// @vitest-environment jsdom
// The bell and its panel (NotificationCenter): every button has an accessible name of its own. A
// `title` tooltip alone is not one: screen readers treat it unevenly, and touch and keyboard users
// never see it. The buttons on a notification name it («احذف التنبيه: …»), so a screen reader user
// knows which one they delete, and the bell says how many are unread. Arabic and English.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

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
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async () => state.data),
    post: vi.fn(async () => ({ generated_count: 0, message: "" })),
    del: state.del,
  },
}));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn() } }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (path: string) => path }) }));
vi.mock("@/i18n", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/i18n")>()),
  useI18nStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: state.locale }),
}));

import { NotificationCenter } from "./NotificationCenter";

afterEach(() => {
  cleanup();
  state.del.mockClear();
});

function withThree() {
  state.data = {
    unread_count: 2,
    total_count: 3,
    items: [
      item("n1", ORDER, false, { type: "storefront_order", link: "/sales/1042" }),
      item("n2", STOCK, false, { type: "low_stock", severity: "warning" }),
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

async function openPanel() {
  const bell = renderBell();
  await waitFor(() => expect(bell.textContent).toContain("2"));
  fireEvent.click(bell);
  await screen.findByText(ORDER);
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
    ["ar", "حدّد كمقروء: ", "احذف التنبيه: ", "التنبيهات، 2 غير مقروءة", "غير مقروء"],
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
    ["ar", 12, "التنبيهات، 12 غير مقروءة"],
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
