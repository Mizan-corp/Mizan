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
  const session = { tenant: { id: "t1", slug: "shop", name: "متجر النيل" }, user: { id: "u1", username: "mona", full_name: "Mona" } };
  return { useAuth: Object.assign((sel: (s: unknown) => unknown) => sel(session), { getState: () => session }) };
});

import { useI18nStore } from "@/i18n";
import { ToastProvider } from "@/components/ui";
import SignInSettings from "./SignInSettings";

const onDirty = vi.fn();
function mount(locale: "ar" | "en" = "ar", settings: object = { store_name: "Nour", company_name_en: "Nour", login_title: "", login_show_powered_by: "true" }) {
  useI18nStore.setState({ locale });
  state.get.mockResolvedValue(settings);
  state.put.mockResolvedValue({});
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><SignInSettings onDirty={onDirty} /></ToastProvider></QueryClientProvider></MemoryRouter>);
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
    expect(await screen.findByText("اتحفظ")).toBeTruthy();
    await waitFor(() => expect(onDirty).toHaveBeenLastCalledWith(false));
  });

  it("keeps what is typed while it saves, and says nothing of a save that failed", async () => {
    mount();
    const title = await screen.findByLabelText<HTMLInputElement>("عنوان الصفحة"), save = () => fireEvent.click(screen.getByRole("button", { name: "احفظ صفحة الدخول" }));
    let answered: () => void = () => undefined;
    state.put.mockImplementationOnce(() => new Promise((done) => { answered = () => done({}); }));
    fireEvent.change(title, { target: { value: "أهلًا" } });
    save();
    await waitFor(() => expect(state.put).toHaveBeenCalledTimes(1));
    fireEvent.change(title, { target: { value: "أهلًا بيكم" } });
    answered();
    expect(await screen.findByText("اتحفظ")).toBeTruthy();
    expect(title.value).toBe("أهلًا بيكم");
    state.put.mockRejectedValueOnce(new Error("النت قطع"));
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "احفظ صفحة الدخول" }).disabled).toBe(false));
    save();
    expect(await screen.findByText("النت قطع")).toBeTruthy();
    expect(screen.getAllByText("اتحفظ").length).toBe(1); // the first save's
  });

  it("offers the page's three looks, drawn with the shop's own name, and saves the one picked", async () => {
    mount();
    const names = await screen.findByRole("radio", { name: /^اختار اسمك/ }) as HTMLInputElement;
    expect([names.checked, screen.getAllByRole("radio").length, document.querySelectorAll(".si").length]).toEqual([true, 3, 3]);
    expect(document.querySelector("input[type=password], input[autocomplete=username]")).toBeNull(); // pictures: nothing a browser could fill
    for (const page of document.querySelectorAll(".si")) expect(page.textContent).toContain("Nour");
    expect(screen.queryByText("الصورة اللي ورا الكارت")).toBeNull(); // the picture is the card's only
    const pictures = () => [...document.querySelectorAll(".si")].map((page) => page.textContent!);
    fireEvent.change(screen.getByLabelText("عنوان الصفحة"), { target: { value: "أهلًا بيكم" } });
    fireEvent.change(screen.getByLabelText("مين يساعد لو حد مش عارف يدخل"), { target: { value: "كلّم أحمد" } });
    fireEvent.click(screen.getByRole("checkbox"));
    expect(pictures().every((page) => page.includes("أهلًا بيكم") && page.includes("كلّم أحمد") && !page.includes("يعمل على ميزان"))).toBe(true); // before saving
    fireEvent.click(screen.getByRole("button", { name: "تراجع" }));
    expect(pictures().every((page) => page.includes("يعمل على ميزان") && !page.includes("كلّم أحمد"))).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: /^كارت على لون أو صورة/ }));
    expect(screen.getByText("الصورة اللي ورا الكارت")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "احفظ صفحة الدخول" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings", { login_look: "card" }));
  });

  it("draws the shop's registered name when the settings hold none, as the page does", async () => {
    mount("ar", { store_name: "" });
    expect((await screen.findAllByText("متجر النيل")).length).toBe(3);
  });

  it("leads to Shop details for the name and logo", async () => {
    mount();
    expect((await screen.findByRole("link", { name: "افتح بيانات المحل" })).getAttribute("href")).toMatch(/\/settings\/shop$/);
  });

  it("is in English on an English screen", async () => {
    mount("en");
    await screen.findByLabelText("Headline");
    expect(arabicShown().filter((said) => said !== "العربية")).toEqual([]); // the language button in the pictures
  });
});
