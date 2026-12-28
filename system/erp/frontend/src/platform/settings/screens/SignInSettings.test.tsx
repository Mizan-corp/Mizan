// @vitest-environment jsdom
// Settings › Look and sign-in, the sign-in page: it saves only what changed, and says when it holds
// something unsaved.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, put: state.put } }));
vi.mock("@/stores/auth", () => {
  const session = { tenant: { id: "t1", slug: "shop" }, user: { id: "u1" } };
  return { useAuth: Object.assign((sel: (s: unknown) => unknown) => sel(session), { getState: () => session }) };
});

import { useI18nStore } from "@/i18n";
import SignInSettings from "./SignInSettings";

const onDirty = vi.fn();
function mount(locale: "ar" | "en" = "ar") {
  useI18nStore.setState({ locale });
  state.get.mockResolvedValue({ store_name: "Nour", company_name_en: "Nour", login_title: "", login_show_powered_by: "true" });
  state.put.mockResolvedValue({});
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SignInSettings onDirty={onDirty} /></QueryClientProvider></MemoryRouter>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the sign-in page's settings", () => {
  it("sends only what changed, and says when something is unsaved", async () => {
    mount();
    fireEvent.change(await screen.findByLabelText("عنوان الصفحة"), { target: { value: "أهلًا" } });
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onDirty).toHaveBeenLastCalledWith(true);
    fireEvent.click(screen.getByRole("button", { name: "احفظ صفحة الدخول" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings", { login_title: "أهلًا", login_show_powered_by: "false" }));
    await waitFor(() => expect(onDirty).toHaveBeenLastCalledWith(false));
  });

  it("leads to Shop details for the name and logo", async () => {
    mount();
    expect((await screen.findByRole("link", { name: "افتح بيانات المحل" })).getAttribute("href")).toMatch(/\/settings\/shop$/);
  });

  it("is in English on an English screen", async () => {
    mount("en");
    await screen.findByLabelText("Headline");
    expect(arabicShown()).toEqual([]);
  });
});
