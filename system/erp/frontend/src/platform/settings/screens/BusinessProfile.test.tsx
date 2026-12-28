// @vitest-environment jsdom
// Settings › Business profile (PLAN E1-07): what the shop says of itself in one screen, each detail with
// its own "show on the site" switch, off until the owner turns it on. Only what changed is sent.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), postForm: vi.fn(), setTenant: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, put: state.put, postForm: state.postForm },
}));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: unknown) => unknown) => sel({ setTenant: state.setTenant }) }));

import { useI18nStore } from "@/i18n";
import BusinessProfile from "./BusinessProfile";

const DETAILS = ["name", "logo", "phone", "phone2", "whatsapp", "email", "address", "map", "facebook", "instagram", "review", "register", "tax_number"];
const VALUES = { name: "Nour", name_ar: "", name_en: "Nour", phone: "0623334444", phone2: "", whatsapp: "", greeting_ar: "", greeting_en: "", email: "", address: "", address_en: "",
  map_url: "", facebook: "", instagram: "", review_url: "", commercial_register: "", tax_number: "", logo_url: "" };
const answer = (values = {}, show = {}, site_wears_logo = false) =>
  ({ values: { ...VALUES, ...values }, show: { ...Object.fromEntries(DETAILS.map((d) => [d, false])), ...show }, site_wears_logo });

const onDirty = vi.fn();
function mount(data = answer(), locale: "ar" | "en" = "ar") {
  useI18nStore.setState({ locale });
  state.get.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { tenant: { id: "t1", logo_url: "/uploads/n.png" } } : data));
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><BusinessProfile onDirty={onDirty} /></MemoryRouter></QueryClientProvider>);
}
const save = () => screen.getByRole("button", { name: /^(حفظ|Save)$/ }) as HTMLButtonElement;
const shows = (name: string) => screen.getByRole("switch", { name });

beforeEach(() => { state.put.mockImplementation((_: string, body: { values: object; show: object }) => Promise.resolve(answer(body.values, body.show))); });
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the business profile", () => {
  it("shows the tax number, which is written on the Tax page only", async () => {
    mount(answer({ tax_number: "123-456-789" }));
    expect((await screen.findByRole("link", { name: "غيّره من «الضريبة والعملة»" })).getAttribute("href")).toMatch(/\/settings\/tax$/);
    expect(screen.getByText("123-456-789")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "رقم التسجيل الضريبي" })).toBeNull();
    expect(shows("اعرض الرقم الضريبي في الموقع").hasAttribute("data-disabled")).toBe(false);
  });

  it("shows each detail's switch off, and one with nothing written can't be turned on", async () => {
    mount();
    await screen.findByLabelText("التليفون");
    const all = screen.getAllByRole("switch");
    expect(all).toHaveLength(DETAILS.length);
    expect(all.every((s) => s.getAttribute("aria-checked") === "false")).toBe(true);
    expect(shows("اعرض التليفون في الموقع").hasAttribute("data-disabled")).toBe(false);
    expect(shows("اعرض واتساب في الموقع").hasAttribute("data-disabled")).toBe(true);
    expect(save().disabled).toBe(true);
  });

  it("sends only what changed: a detail and its switch", async () => {
    mount();
    fireEvent.change(await screen.findByLabelText("رقم واتساب"), { target: { value: "01012345678" } });
    fireEvent.click(shows("اعرض واتساب في الموقع"));
    expect(onDirty).toHaveBeenLastCalledWith(true);
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/business-profile?lang=ar", { values: { whatsapp: "01012345678" }, show: { whatsapp: true } }));
    expect(await screen.findByText("اتحفظت.")).toBeTruthy();
    await waitFor(() => expect(onDirty).toHaveBeenLastCalledWith(false));
    expect(save().disabled).toBe(true);
  });

  it("turns a detail's switch off when it is emptied", async () => {
    mount(answer({}, { phone: true }));
    const phone = await screen.findByLabelText("التليفون");
    expect(shows("اعرض التليفون في الموقع").getAttribute("aria-checked")).toBe("true");
    fireEvent.change(phone, { target: { value: " " } });
    expect(shows("اعرض التليفون في الموقع").getAttribute("aria-checked")).toBe("false");
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith(expect.anything(), { values: { phone: " " }, show: { phone: false } }));
  });

  it("keeps what was typed when the server refuses it, and says why", async () => {
    state.put.mockRejectedValue(new Error("انسخ رابط المحل من خرائط جوجل"));
    mount();
    const map = await screen.findByLabelText("رابط المحل على خرائط جوجل");
    fireEvent.change(map, { target: { value: "https://example.com" } });
    fireEvent.click(save());
    expect((await screen.findByRole("alert")).textContent).toContain("خرائط جوجل");
    expect((map as HTMLInputElement).value).toBe("https://example.com");
    expect(save().disabled).toBe(false);
  });

  it("uploads the logo at once and refreshes the one the ERP shows", async () => {
    state.postForm.mockResolvedValue({ logo_url: "/uploads/n.png" });
    mount();
    const file = new File(["x"], "logo.png", { type: "image/png" });
    fireEvent.change(await screen.findByLabelText("ارفع الشعار"), { target: { files: [file] } });
    await waitFor(() => expect(state.postForm).toHaveBeenCalledWith("/settings/upload-logo", expect.any(FormData)));
    await waitFor(() => expect(state.setTenant).toHaveBeenCalledWith(expect.objectContaining({ logo_url: "/uploads/n.png" })));
  });

  it("says when the site already wears the logo, whatever the switch", async () => {
    mount(answer({ logo_url: "/uploads/x.png" }, {}, true));
    const logo = (await screen.findByText(/موقعك ماشي على مظهر مساحة العمل/)).closest("section")!;
    expect(within(logo).getByRole("switch", { name: "اعرض الشعار في الموقع" }).getAttribute("aria-checked")).toBe("true");
    expect(within(logo).getByRole("switch", { name: "اعرض الشعار في الموقع" }).hasAttribute("data-disabled")).toBe(true);
  });

  it("is in English on an English screen, asking the server for English too", async () => {
    mount(answer(), "en");
    fireEvent.change(await screen.findByLabelText("Phone"), { target: { value: "0621112222" } });
    expect(screen.getByRole("switch", { name: "Show Phone on the site" })).toBeTruthy();
    expect(screen.getByText(/Everyone who opens your site will see these numbers/)).toBeTruthy();
    expect(arabicShown()).toEqual([]);
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/business-profile?lang=en", expect.anything()));
  });
});
