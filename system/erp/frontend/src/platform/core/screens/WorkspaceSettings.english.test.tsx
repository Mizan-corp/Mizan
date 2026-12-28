// @vitest-environment jsdom
// Settings › General in English (E1-07's follow-up, the last Arabic screen of Settings), and holding only
// what works: a low-stock limit no rule reads since #578, a theme, a language and two notification
// switches nothing ever read, and a link to a shop address nothing serves, are gone.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), postForm: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: state }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: unknown) => unknown) => sel({ tenant: { id: "t1", slug: "shop" }, setTenant: vi.fn() }) }));
vi.mock("@app/platform/themes/components/OwnerThemePicker", () => ({ OwnerThemePicker: () => null }));

import { useI18nStore } from "@/i18n";
import WorkspaceSettings from "./WorkspaceSettings";

const VAT = { vat_registered: true, prices_include_vat: true, tax_number: "", tax_number_display: "", codes: [], default_code: "V" };
function mount(locale: "ar" | "en", settings = {}) {
  useI18nStore.getState().setLocale(locale);
  state.get.mockImplementation((path: string) => Promise.resolve(path === "/settings/vat" ? VAT : { store_name: "Al Nour", company_name_en: "Al Nour Computers", company_name_ar: "النور", currency: "EGP", paper_size: "A4", ...settings }));
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WorkspaceSettings /></QueryClientProvider></MemoryRouter>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.getState().setLocale("ar"); });

describe("Settings › General", () => {
  it("is in English on an English screen, the sign-in page's preview too", async () => {
    mount("en");
    expect(await screen.findByRole("heading", { name: "Settings and customisation" })).toBeTruthy();
    expect(screen.getByText("Sign in to Al Nour Computers")).toBeTruthy();
    expect(arabicShown()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Shop and invoices" }));
    expect(screen.getByRole("heading", { name: "Value added tax" })).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });

  it("keeps its Arabic", async () => {
    mount("ar");
    expect(await screen.findByRole("heading", { name: "الإعدادات والتخصيص" })).toBeTruthy();
    expect(screen.getByText("تسجيل الدخول إلى النور")).toBeTruthy();
  });

  it.each(["ar", "en"] as const)("offers nothing that does nothing (%s)", async (locale) => {
    mount(locale);
    await screen.findAllByRole("button");
    expect(state.get).not.toHaveBeenCalledWith("/users/me/settings");
    const seen = () => document.body.textContent!;
    expect(seen()).not.toMatch(/إعداداتي الشخصية|My preferences/);
    fireEvent.click(screen.getByRole("button", { name: /^(المتجر والفوترة|Shop and invoices)$/ }));
    expect(seen()).not.toMatch(/حد المخزون|Low stock|المتجر الإلكتروني|Online shop/);
    expect(document.querySelector('a[href^="/store/"]')).toBeNull();
  });
});
