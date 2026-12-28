// @vitest-environment jsdom
// Settings › General after the business profile (PLAN E1-07): the shop's name, logo, phone, address and
// tax number are typed in one place. General no longer has their fields, and saving it can't write an
// old one over what the profile holds.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), postForm: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: state }));
vi.mock("@/stores/auth", () => {
  const session = { tenant: { id: "t1", slug: "shop" }, user: { id: "u1" }, setTenant: vi.fn() };
  return { useAuth: Object.assign((sel: (s: unknown) => unknown) => sel(session), { getState: () => session }) };
});
vi.mock("@app/stores/modules", () => ({ useModulesStore: (sel: (s: unknown) => unknown) => sel({ hasModule: () => false }) }));
vi.mock("@app/platform/themes/components/OwnerThemePicker", () => ({ OwnerThemePicker: () => null }));

import WorkspaceSettings from "./WorkspaceSettings";

const SETTINGS = { store_name: "محل النور", company_name_ar: "النور", store_phone: "0623334444", store_address: "السويس", logo_url: "/uploads/n.png", currency: "EGP", paper_size: "80" };
const onProfile = vi.fn();
function mount(vat = { vat_registered: false, prices_include_vat: true, tax_number: "123456789", tax_number_display: "123-456-789", codes: [], default_code: "V" }) {
  state.get.mockImplementation((path: string) => Promise.resolve(path === "/settings" ? SETTINGS : path === "/settings/vat" ? vat : { settings: {} }));
  state.put.mockResolvedValue({});
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WorkspaceSettings onProfile={onProfile} /></QueryClientProvider></MemoryRouter>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("Settings › General", () => {
  it("leaves the shop's details to the business profile, and opens it", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "افتح بيانات المحل" }));
    expect(onProfile).toHaveBeenCalledTimes(1);
    const typed = () => [...document.querySelectorAll<HTMLInputElement>("input, textarea")].map((i) => i.value);
    fireEvent.click(screen.getByRole("button", { name: "المتجر والفوترة" }));
    for (const value of Object.values(SETTINGS).slice(0, 5)) expect(typed()).not.toContain(value);
    // The tax number is shown where VAT is switched on, and changed in the profile.
    expect(await screen.findByText("123-456-789")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "غيّره في بيانات المحل" }));
    expect(onProfile).toHaveBeenCalledTimes(2);
  });

  it("saves without sending any of them", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "المتجر والفوترة" }));
    fireEvent.change(screen.getByDisplayValue("80"), { target: { value: "58" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ التغييرات" }));
    await waitFor(() => expect(state.put).toHaveBeenCalled());
    const [path, sent] = state.put.mock.calls[0];
    expect([path, sent.paper_size]).toEqual(["/settings", "58"]);
    for (const key of ["store_name", "company_name_ar", "company_name_en", "store_phone", "store_address", "logo_url", "tax_number"]) expect(sent).not.toHaveProperty(key);
  });
});
