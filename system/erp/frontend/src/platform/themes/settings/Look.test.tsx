// @vitest-environment jsdom
// The look's page: colours and a font to choose, drawn before they are saved.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), postForm: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: h }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { arabicShown } from "@app/testing/arabicShown";
import type { Setting, SettingValue } from "@app/framework/settings/types";
import Colours from "./Colours";
import FromFile from "./FromFile";
import Saved from "./Saved";
import SystemPreview from "./SystemPreview";

const theme = (id: string, primary: string, more = {}) => ({ id, name: `لون ${id}`, name_en: id, source: "mizan", current: false, colours: { primary, background: "#F4FCE3", sidebar: "#1864AB", accent: "#EEEEEE", card: "#FFFFFF" }, ...more });
const NAMES = ["amber", "cobalt", "cyan", "emerald", "grape", "honey", "indigo", "mizan", "rose", "slate", "teal", "violet"];
const LIST = (current = "mizan", more: object[] = []) => ({ current, fonts: [{ family: "Cairo", src: "/themes/assets/fonts/cairo/cairo.ttf", weight: "200 1000" }], items: [...NAMES.map((id) => theme(id, id === "rose" ? "#A61E4D" : "#651E2C")), ...more] });
const set = vi.fn();
const SETTING = { name: "themes.theme" } as Setting;
const props = (values: Record<string, SettingValue>) => ({ setting: SETTING, values, set, problems: {}, path: "", onDirty: vi.fn(), onWork: vi.fn(), about: () => null, aboutHelp: () => null });
const show = (what: React.ReactNode, list: object | Error | ((path: string) => Promise<object>) = LIST()) => {
  useAuth.setState({ user: { id: "u", permissions: ["themes.manage"] } as never });
  if (list instanceof Error) h.get.mockRejectedValue(list); else if (typeof list === "function") h.get.mockImplementation(list as never); else h.get.mockResolvedValue(list);
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider>{what}</ToastProvider></QueryClientProvider>);
};
const ids = () => screen.getAllByRole<HTMLInputElement>("radio").map((x) => x.value);
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the colours", () => {
  it("shows a few first, the rest with a tap, and hands over the one picked", async () => {
    show(<Colours {...props({ "themes.theme": "mizan" })} />);
    await screen.findAllByRole("radio");
    expect(ids()).toEqual(["mizan", "amber", "cobalt", "emerald", "slate", "indigo", "rose", "teal"]);
    fireEvent.click(screen.getByRole("button", { name: "باقي الألوان (4)" }));
    expect(ids()).toHaveLength(12);
    fireEvent.click(screen.getByRole("radio", { name: "لون violet" }));
    expect(set).toHaveBeenCalledWith("themes.theme", "violet");
  });

  it("always shows what the shop wears, and a look made for it", async () => {
    show(<Colours {...props({ "themes.theme": "azure" })} />, LIST("azure", [theme("azure", "#00A8E8"), theme("acme.sun", "#FF0000", { source: "package", developer: "acme" })]));
    await screen.findAllByRole("radio");
    expect(ids()).toHaveLength(8);
    expect(ids()).toEqual(expect.arrayContaining(["azure", "acme.sun"]));
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /azure/ }).checked).toBe(true);
  });

  it("offers to try again when they don't come", async () => {
    show(<Colours {...props({})} />, new Error("off"));
    expect(await screen.findByRole("button", { name: "جرّب تاني" })).toBeTruthy();
  });
});

describe("the system's picture", () => {
  it("wears what is on the page, saved or not, in the shop's name", async () => {
    const { container } = show(<SystemPreview {...props({ "themes.theme": "rose", "themes.font": "Cairo", "settings.name": "النور" })} />);
    const box = container.firstElementChild!.querySelector<HTMLElement>("[aria-hidden]") ?? container.querySelector<HTMLElement>("[aria-hidden]")!;
    await waitFor(() => expect(within(box).getByText("فاتورة جديدة").style.background).toBe("rgb(166, 30, 77)"));
    expect(box.textContent).toContain("النور");
    expect(box.style.fontFamily).toContain("Cairo");
    expect(box.querySelector("style")!.textContent).toContain("/themes/assets/fonts/cairo/cairo.ttf");
  });
});

describe("a look from a developer's file", () => {
  it("says it changes nothing by itself, and isn't removed while the shop wears it, in English too", async () => {
    useI18nStore.setState({ locale: "en" });
    show(<FromFile />, LIST("acme.sun", [theme("acme.sun", "#FF0000", { source: "package", developer: "acme", version: "1.0.0", current: true }), theme("acme.sea", "#0000FF", { source: "package", developer: "acme", version: "2.0.0" })]));
    expect(await screen.findByText("The shop wears it now")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Remove/ })).toHaveLength(1);
    h.postForm.mockResolvedValue({ id: "acme.moon", name: "Moon", description: "", version: "1.0.0", developer: "acme", installed_version: null, swatches: ["#000000"] });
    fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "a.mzm")] } });
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("The shop's look doesn't change until you choose it.");
    expect(arabicShown(document.body)).toEqual([]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Install it" }));
    await waitFor(() => expect(h.postForm).toHaveBeenLastCalledWith("/themes/packages/install", expect.any(FormData)));
  });
});

it("goes back to a look the shop kept, and keeps the one it wears by a name", async () => {
  useI18nStore.setState({ locale: "en" });
  show(<Saved />, (path: string) => Promise.resolve(path === "/themes/profiles" ? { items: [{ id: "p1", name: "Ramadan", theme: "mizan", palette: "rose", fonts: { body: "Cairo" } }] } : LIST()));
  expect(await screen.findByText("rose · Cairo font")).toBeTruthy();
  h.post.mockResolvedValue({ id: "mizan" });
  fireEvent.click(screen.getByRole("button", { name: "Wear “Ramadan”" }));
  await waitFor(() => expect(h.post).toHaveBeenCalledWith("/themes/profiles/p1/apply"));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: " Eid " } });
  fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
  await waitFor(() => expect(h.post).toHaveBeenLastCalledWith("/themes/profiles", { name: "Eid" }));
  expect(arabicShown(document.body)).toEqual([]);
});
