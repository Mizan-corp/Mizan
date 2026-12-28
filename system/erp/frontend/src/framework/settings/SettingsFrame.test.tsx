// @vitest-environment jsdom
// The settings pages draw whatever is declared (names here are made up), and never lose what one typed.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";
import type { SettingsAnswer, SettingsViewProps } from "./types";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, put: state.put } }));
vi.mock("@/stores/auth", () => {
  const session = { user: { id: "u1" }, tenant: null };
  return { useAuth: Object.assign((sel: (s: unknown) => unknown) => sel(session), { getState: () => session }) };
});
vi.mock("../registry", () => ({ moduleDefinitions: [{ id: "moon", settings: { "moon.craters": Craters } }] }));
function Craters({ values, onDirty, path }: SettingsViewProps) {
  const [name, setName] = useState("");
  return <label>Crater of {String(values["moon.size"])} at {path || "home"}<input value={name} onChange={(e) => { setName(e.target.value); onDirty(!!e.target.value); }} /></label>;
}

import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import SettingsFrame from "./SettingsFrame";
import { SettingsNav } from "./SettingsNav";

const say = (ar: string, en: string, key = "label") => ({ [key]: ar, [`${key}_en`]: en });
const setting = (key: string, type: string, more = {}) => ({ name: `moon.${key}`, key, type, order: 10, words: "", ...say(`اسم ${key}`, `Name of ${key}`), ...more });
const page = (id: string, group: string, more = {}) => ({ id, group, order: 10, icon: "Store", ...say(`صفحة ${id}`, `Page ${id}`, "title"), ...say(`عن ${id}`, `About ${id}`, "intro"), ...more });
const ANSWER = {
  groups: [{ id: "near", order: 1, ...say("قريب", "Near", "title") }, { id: "far", order: 2, folded: true, ...say("بعيد", "Far", "title") }],
  pages: [page("light", "near"), page("tides", "near"), page("dust", "far", { view: "moon.craters" })],
  sections: [
    { page: "light", id: "all", order: 1, ...say("كله", "All of it", "title"), settings: [
      setting("shines", "boolean"), setting("size", "number", { ...say("كيلو", "km", "unit") }), setting("poem", "text"),
      setting("phase", "choice", { options: [{ value: "full", ...say("بدر", "Full") }, { value: "new", ...say("هلال", "New") }] }), setting("age", "fact"), setting("map", "link", { to: "/maps" }),
    ] },
    { page: "light", id: "rare", order: 9, advanced: true, ...say("متقدّم", "Advanced", "title"), settings: [setting("codes", "long_text")] },
    { page: "tides", id: "sea", order: 1, ...say("البحر", "The sea", "title"), ...say("البحر بيعلى.", "The sea rises.", "note"), settings: [setting("high", "boolean", { also_on: ["light/all"] })] },
  ],
  values: { "moon.shines": true, "moon.size": 5, "moon.poem": "", "moon.phase": "full", "moon.age": { ar: "قديم", en: "Old" }, "moon.codes": "", "moon.high": true },
} as unknown as SettingsAnswer;

function mount(at = "/settings/light", answer = ANSWER, locale: "ar" | "en" = "ar") {
  useI18nStore.setState({ locale });
  window.history.pushState({ idx: 0 }, "", "/pos");
  window.history.pushState({ idx: 1 }, "", at);
  state.get.mockResolvedValue(answer);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}><BrowserRouter>
      <SettingsNav back="/pos" shop="Nour" />
      <Routes><Route path="settings/*" element={<SettingsFrame />} /><Route path="*" element={<p>the work</p>} /></Routes>
      <Link to="/pos">away</Link>
    </BrowserRouter></QueryClientProvider>,
  );
}
const toggle = (name: string) => screen.findByRole("switch", { name });
const save = () => screen.getByRole("button", { name: "احفظ" });

configure({ asyncUtilTimeout: 5000 }); // several steps each wait for the last: a busy machine needs longer than 1 s
beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  state.put.mockImplementation((_: string, { values }: { values: object }) => Promise.resolve({ values: { ...ANSWER.values, ...values } }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the settings pages", () => {
  it("list the pages by group, with a way back to the work", async () => {
    mount("/settings");
    const list = await screen.findByRole("navigation", { name: "الإعدادات" });
    await within(list).findByRole("link", { name: "صفحة light" });
    expect(within(list).queryByRole("link", { name: "صفحة dust" })).toBeNull(); // folded
    fireEvent.click(within(list).getByRole("button", { name: "بعيد" }));
    expect(within(list).getByRole("link", { name: "صفحة dust" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "ارجع للشغل" }).getAttribute("href")).toBe("/pos");
    expect(screen.getByRole("link", { name: /صفحة tides.*عن tides/ })).toBeTruthy();
  });

  it("may be a screen elsewhere for now: both lists lead to it, and so does the page's own address", async () => {
    const answer = { ...ANSWER, pages: [...ANSWER.pages, page("crew", "near", { to: "/crew" })] } as unknown as SettingsAnswer;
    mount("/settings", answer);
    const list = await screen.findByRole("navigation", { name: "الإعدادات" });
    expect((await within(list).findByRole("link", { name: "صفحة crew" })).getAttribute("href")).toBe("/crew");
    expect(screen.getByRole("link", { name: /صفحة crew.*عن crew/ }).getAttribute("href")).toBe("/crew");
    cleanup();
    mount("/settings/crew", answer);
    expect(await screen.findByText("the work")).toBeTruthy();
    expect(window.location.pathname).toBe("/crew");
  });

  it("save what changed in every kind of control with one button, and nothing else", async () => {
    mount();
    fireEvent.click(await toggle("اسم shines"));
    fireEvent.change(screen.getByRole("textbox", { name: "اسم size" }), { target: { value: "١٢٫٥" } });
    fireEvent.change(screen.getByRole("textbox", { name: "اسم poem" }), { target: { value: "يا قمر" } });
    fireEvent.click(screen.getByRole("radio", { name: "هلال" }));
    expect(screen.getByText("4 تغييرات مش محفوظة")).toBeTruthy();
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/values", { values: { "moon.shines": false, "moon.size": 12.5, "moon.poem": "يا قمر", "moon.phase": "new" } }));
    expect(await screen.findByText("اتحفظ")).toBeTruthy();
    expect((screen.getByRole("textbox", { name: "اسم size" }) as HTMLInputElement).value).toBe("12.5");
  });

  it("have nothing to save once a change is taken back", async () => {
    mount();
    fireEvent.click(await toggle("اسم shines"));
    fireEvent.click(await toggle("اسم shines"));
    expect(screen.queryByRole("button", { name: "احفظ" })).toBeNull();
    fireEvent.click(await toggle("اسم shines"));
    fireEvent.click(screen.getByRole("button", { name: "تراجع" }));
    expect((await toggle("اسم shines")).getAttribute("aria-checked")).toBe("true");
  });

  it("have no heading over a single setting, which says what it is itself", async () => {
    const [all, , sea] = ANSWER.sections;
    mount("/settings/tides", { ...ANSWER, sections: [all, { ...sea, note: undefined, note_en: undefined }] });
    expect(await toggle("اسم high")).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
  });

  it("save with Ctrl+S", async () => {
    mount();
    fireEvent.click(await toggle("اسم shines"));
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(state.put).toHaveBeenCalledTimes(1));
  });

  it("say why beside the field, go to it, and keep what was typed", async () => {
    state.put.mockRejectedValue(new ApiError(422, "x", { problems: { "moon.size": { ar: "أكتر حاجة 9.", en: "9 at most." } } }));
    mount();
    const size = await screen.findByRole("textbox", { name: "اسم size" });
    fireEvent.change(size, { target: { value: "10" } });
    fireEvent.click(save());
    expect(await screen.findByText("أكتر حاجة 9.")).toBeTruthy();
    expect(size.getAttribute("aria-invalid")).toBe("true");
    await waitFor(() => expect(document.activeElement).toBe(size));
    // Out from under the save bar, which is at the foot of the screen.
    expect(vi.mocked(Element.prototype.scrollIntoView)).toHaveBeenLastCalledWith({ block: "center" });
    expect((size as HTMLInputElement).value).toBe("10");
    fireEvent.change(size, { target: { value: "9" } });
    expect(screen.queryByText("أكتر حاجة 9.")).toBeNull();
  });

  it("show another page's setting as it is, and open it there", async () => {
    mount();
    const link = await screen.findByRole("link", { name: /اسم high.*من صفحة «صفحة tides».*شغّال/ });
    expect(link.getAttribute("href")).toBe("/settings/tides?at=moon.high");
    fireEvent.click(link);
    expect(await screen.findByText("البحر بيعلى.")).toBeTruthy();
    expect(document.activeElement).toBe(await toggle("اسم high"));
  });

  it("open the folded part when the address points into it", async () => {
    mount("/settings/light?at=moon.codes");
    expect(await screen.findByRole("textbox", { name: "اسم codes" })).toBeTruthy();
  });

  it("give a page its owner draws the values and the rest of its address", async () => {
    mount("/settings/dust/north");
    expect(await screen.findByLabelText("Crater of 5 at north")).toBeTruthy();
  });

  it("have no page for what isn't declared, and say so when there is nothing for one", async () => {
    mount("/settings/sun");
    expect(await screen.findByText("الصفحة دي مش هنا")).toBeTruthy();
    cleanup();
    mount("/settings", { ...ANSWER, groups: [], pages: [], sections: [], values: {} });
    expect(await screen.findByText("مفيش إعدادات تخص دورك")).toBeTruthy();
  });

  it("are in English on an English screen", async () => {
    mount("/settings/light", ANSWER, "en");
    fireEvent.click(await toggle("Name of shines"));
    fireEvent.click(screen.getByRole("button", { name: /^Advanced/ }));
    fireEvent.click(screen.getByText("away"));
    await screen.findByRole("alertdialog");
    expect(screen.getByText("Old")).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });
});

describe("leaving with something unsaved", () => {
  const ask = () => screen.findByRole("alertdialog", { name: "تخرج من غير ما تحفظ؟" });
  const change = async () => { fireEvent.click(await toggle("اسم shines")); };

  it("asks, stays, or leaves without saving", async () => {
    mount();
    await change();
    fireEvent.click(screen.getByText("away"));
    await ask();
    fireEvent.click(screen.getByRole("button", { name: "كمّل تعديل" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(save()).toBeTruthy();
    fireEvent.click(screen.getByText("away"));
    await ask();
    fireEvent.click(screen.getByRole("button", { name: "اخرج من غير حفظ" }));
    expect(await screen.findByText("the work")).toBeTruthy();
    expect(state.put).not.toHaveBeenCalled();
  });

  it("saves and leaves; a refusal keeps one there", async () => {
    mount();
    await change();
    state.put.mockRejectedValueOnce(new ApiError(500, "مفيش نت"));
    fireEvent.click(screen.getByText("away"));
    await ask();
    fireEvent.click(screen.getByRole("button", { name: "احفظ واخرج" }));
    expect(await screen.findByText("مفيش نت")).toBeTruthy();
    expect(window.location.pathname).toBe("/settings/light");
    fireEvent.click(screen.getByText("away"));
    await ask();
    fireEvent.click(screen.getByRole("button", { name: "احفظ واخرج" }));
    expect(await screen.findByText("the work")).toBeTruthy();
  });

  it("asks on Back too, and when the tab is closed", async () => {
    mount();
    await change();
    act(() => window.history.back());
    await ask();
    await waitFor(() => expect(window.location.pathname).toBe("/settings/light"));
    const closing = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(closing);
    expect(closing.defaultPrevented).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "اخرج من غير حفظ" }));
    expect(await screen.findByText("the work")).toBeTruthy();
    expect(window.location.pathname).toBe("/pos");
  });

  it("hears Back before the router, whose own listener would leave: the app loads it first", () => {
    const app = readFileSync(join(__dirname, "../../App.tsx"), "utf8");
    expect(app.split("\n").find((line) => line.startsWith("import "))).toContain("framework/settings/leaving");
  });

  it("asks for a view that saves by itself, which only it can save", async () => {
    mount("/settings/dust");
    fireEvent.change(await screen.findByLabelText("Crater of 5 at home"), { target: { value: "x" } });
    fireEvent.click(screen.getByText("away"));
    await ask();
    expect(screen.queryByRole("button", { name: "احفظ واخرج" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "اخرج من غير حفظ" }));
    expect(await screen.findByText("the work")).toBeTruthy();
  });

  it("lets one go when nothing is unsaved", async () => {
    mount();
    await toggle("اسم shines");
    fireEvent.click(screen.getByText("away"));
    expect(await screen.findByText("the work")).toBeTruthy();
  });
});
