// @vitest-environment jsdom
// The sign-in page's settings: its link, its three looks and its picture, drawn before saving.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: h }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import type { Setting, SettingValue } from "@app/framework/settings/types";
import SignInLink from "./SignInLink";
import SignInLooks from "./SignInLooks";
import SignInNow from "./SignInNow";

const LOOK = { name: "settings.login_look", options: [["people", "اختار اسمك", "Choose your name"], ["big_name", "اسم المحل كبير", "Large"], ["card", "كارت", "Card"]]
  .map(([value, label, label_en]) => ({ value, label, label_en, help: "شرح", help_en: "about" })) } as unknown as Setting;
const set = vi.fn();
const VALUES = { "settings.name": "النور", "settings.name_en": "Nour", "settings.login_look": "people", "settings.login_title": "أهلًا بيكم", "settings.login_support_contact": "كلّم منى", "settings.login_show_powered_by": true, "themes.theme": "rose" };
const props = (values: Record<string, SettingValue> = {}) => ({ setting: LOOK, values: { ...VALUES, ...values }, set, problems: {}, path: "", onDirty: vi.fn(), onWork: vi.fn(), about: () => null, aboutHelp: () => null });
const show = (what: React.ReactNode, locale: "ar" | "en" = "ar") => {
  useI18nStore.setState({ locale });
  useAuth.setState({ user: { id: "u", username: "mona", full_name: "منى", permissions: ["settings"], acting_role: { id: "r", code: "cashier", name: "كاشير", name_en: "Cashier" } } as never, tenant: { id: "t1", slug: "alnour", name: "متجر النور" } as never });
  h.get.mockResolvedValue({ current: "mizan", fonts: [], items: [{ id: "rose", name: "وردي", source: "mizan", current: false, colours: { primary: "#A61E4D" } }] });
  return render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{what}</QueryClientProvider></MemoryRouter>);
};
const pictures = () => [...document.querySelectorAll<HTMLElement>(".si")];
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the sign-in page's settings", () => {
  it("draws the three looks with the shop's own name and words, and hands over the one picked", () => {
    show(<SignInLooks {...props()} />);
    expect(pictures()).toHaveLength(3);
    expect(pictures().every((x) => x.textContent!.includes("النور") && x.textContent!.includes("كلّم منى"))).toBe(true);
    expect(document.querySelector("input[type=password], input[autocomplete=username]")).toBeNull(); // pictures: nothing a browser could fill
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /اختار اسمك/ }).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: /كارت/ }));
    expect(set).toHaveBeenCalledWith("settings.login_look", "card");
  });

  it("shows the chosen look as it will be, in the colours on the page", async () => {
    show(<SignInNow {...props({ "settings.login_look": "big_name", "settings.login_show_powered_by": false })} />, "en");
    const [page] = pictures();
    expect([page.querySelector(".si-big")?.textContent, page.textContent!.includes("Runs on Mizan")]).toEqual(["Nour", false]);
    await waitFor(() => expect(page.style.getPropertyValue("--si-button")).toBe("#A61E4D"));
  });

  it("copies the shop's own link", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    show(<SignInLink />);
    fireEvent.click(screen.getByRole("button", { name: "انسخه" }));
    expect(await screen.findByText("اتنسخ")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/c/alnour`);
  });
});
