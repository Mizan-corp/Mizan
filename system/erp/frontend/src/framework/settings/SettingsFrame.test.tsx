// @vitest-environment jsdom
// The settings pages draw whatever is declared (names here are made up), and never lose what one typed.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";
import type { SettingsAnswer, SettingsViewProps } from "./types";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: state }));
vi.mock("@/stores/auth", () => {
  const session = { user: { id: "u1" }, tenant: null };
  return { useAuth: Object.assign((sel: (s: unknown) => unknown) => sel(session), { getState: () => session }) };
});
vi.mock("../registry", () => ({ moduleDefinitions: [{ id: "moon", settings: { "moon.craters": Craters } }] }));
let turn: SettingsViewProps["set"]; // changes a value as something that ends later does (a picture that was read)
function Craters({ values, set, onDirty, path }: SettingsViewProps) {
  const [name, setName] = useState("");
  turn = set;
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
  now: { light: { ar: "بيلمع · بدر", en: "Shining · Full" } },
  checks: [
    { page: "tides", done: false, ...say("المد", "Tides", "name"), ...say("اكتب ارتفاع البحر", "Write the sea's height", "title"), ...say("من غيره المركب بتغرز.", "Without it boats get stuck.", "help") },
    { page: "light", done: true, ...say("النور", "Light", "name"), title: "", title_en: "", help: "", help_en: "" },
  ],
} as unknown as SettingsAnswer;

function List() {
  return <SettingsNav find={useLocation().pathname !== "/settings"} back="/pos" shop="Nour" />;
}
function mount(at = "/settings/light", answer: SettingsAnswer | Promise<SettingsAnswer> = ANSWER, locale: "ar" | "en" = "ar") {
  useI18nStore.setState({ locale });
  window.history.pushState({ idx: 0 }, "", "/pos");
  window.history.pushState({ idx: 1 }, "", at);
  state.get.mockReturnValue(Promise.resolve(answer));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}><BrowserRouter>
      <List />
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
  state.put.mockImplementation((_: string, { values }: { values: object }) => {
    const now = { ...ANSWER.values, ...values };
    state.get.mockResolvedValue({ ...ANSWER, values: now });
    return Promise.resolve({ values: now });
  });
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
    expect(within(list).getByRole("link", { name: /صفحة tides.*ناقص حاجة/ })).toBeTruthy();
  });

  it("say on the first page how each is set, and what is still to finish", async () => {
    mount("/settings");
    expect((await screen.findByRole("link", { name: /صفحة light.*بيلمع · بدر/ })).getAttribute("href")).toBe("/settings/light");
    const todo = screen.getByRole("region", { name: "كمّل دول الأول" });
    expect(within(todo).getByRole("button", { name: "كمّلها: اكتب ارتفاع البحر" }).getAttribute("href")).toBe("/settings/tides");
    expect(todo.textContent).toContain("خلصت: النور");
    cleanup();
    mount("/settings", { ...ANSWER, checks: ANSWER.checks.filter((c) => c.done) });
    await screen.findByRole("region", { name: "متظبطة إزاي دلوقتي" });
    expect(screen.queryByText("كمّل دول الأول")).toBeNull(); // nothing to finish, nothing said
  });

  it("find a setting as one types, open it with the keyboard, and come back to what was found", async () => {
    mount("/settings");
    const box = await screen.findByRole("textbox", { name: "دوّر في الإعدادات" });
    fireEvent.change(box, { target: { value: "المقاس" } });
    fireEvent.change(box, { target: { value: "size" } });
    expect(screen.queryByText("متظبطة إزاي دلوقتي")).toBeNull();
    const hit = screen.getByRole("link", { name: /size.*صفحة light/ });
    expect(hit.textContent).toContain("5 كيلو");
    await waitFor(() => expect(window.location.search).toBe("?q=size"));
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(document.activeElement).toBe(hit);
    fireEvent.keyDown(hit, { key: "ArrowUp" });
    expect(document.activeElement).toBe(box);
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(window.location.pathname + window.location.search).toBe("/settings/light?at=moon.size"));
    window.history.back();
    await waitFor(() => expect((screen.getByRole("textbox", { name: "دوّر في الإعدادات" }) as HTMLInputElement).value).toBe("size"));
    fireEvent.keyDown(screen.getByRole("textbox", { name: "دوّر في الإعدادات" }), { key: "Escape" });
    expect(await screen.findByText("متظبطة إزاي دلوقتي")).toBeTruthy();
  });

  // The moment the box is on the screen, before anything the page still has to do (a slow phone, a fast hand).
  const atOnce = (text: string, act: (box: HTMLInputElement) => void) => new Promise<void>((done) => {
    const drawn = new MutationObserver(() => {
      const box = document.querySelector<HTMLInputElement>('input[aria-label="دوّر في الإعدادات"]');
      if (box?.value !== text) return;
      drawn.disconnect();
      act(box);
      done();
    });
    drawn.observe(document.body, { childList: true, subtree: true });
  });
  const type = (box: HTMLInputElement, text: string) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  };

  it("keep what is pressed the moment they are drawn: the first letter, Escape after Back, and the word's next letter", async () => {
    const first = atOnce("", (box) => type(box, "s"));
    mount("/settings");
    await first;
    await waitFor(() => expect(window.location.search).toBe("?q=s"));
    expect((screen.getByRole("textbox", { name: "دوّر في الإعدادات" }) as HTMLInputElement).value).toBe("s");
    cleanup();

    mount("/settings");
    fireEvent.change(await screen.findByRole("textbox", { name: "دوّر في الإعدادات" }), { target: { value: "size" } });
    await waitFor(() => expect(window.location.search).toBe("?q=size"));
    fireEvent.click(screen.getByRole("link", { name: /size.*صفحة light/ }));
    await screen.findByRole("heading", { level: 1, name: "صفحة light" });
    const escaped = atOnce("size", (box) => box.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    window.history.back();
    await escaped;
    expect(await screen.findByText("متظبطة إزاي دلوقتي")).toBeTruthy();
    cleanup();

    mount("/settings/light");
    await screen.findByRole("heading", { level: 1, name: "صفحة light" });
    const small = screen.getByRole("textbox", { name: "دوّر في الإعدادات" }) as HTMLInputElement;
    const next = atOnce("s", (box) => { if (box !== small) type(box, "si"); });
    type(small, "s");
    await next;
    await waitFor(() => expect(window.location.search).toBe("?q=si"));
    expect((screen.getByRole("textbox", { name: "دوّر في الإعدادات" }) as HTMLInputElement).value).toBe("si");
  });

  it("say so when nothing is found, with a way to all of them", async () => {
    mount("/settings?q=zzzz");
    expect(await screen.findByText("مفيش إعداد لـ «zzzz»")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "كل الإعدادات" }));
    expect(screen.getByText("متظبطة إزاي دلوقتي")).toBeTruthy();
  });

  it("go on with the word started in the list's box: one step back, and no letter lost", async () => {
    mount("/settings/light");
    await screen.findByRole("heading", { level: 1, name: "صفحة light" });
    const steps = window.history.length;
    const box = () => screen.getByRole("textbox", { name: "دوّر في الإعدادات" }) as HTMLInputElement;
    const small = box();
    fireEvent.change(small, { target: { value: "s" } });
    await waitFor(() => expect(box()).not.toBe(small)); // never two of them
    expect([box().value, box().selectionStart, document.activeElement === box()]).toEqual(["s", 1, true]);
    fireEvent.change(box(), { target: { value: "si" } });
    expect(screen.getByRole("link", { name: /size.*صفحة light/ })).toBeTruthy();
    expect(window.history.length).toBe(steps + 1);
  });

  it("keep what is typed in the list's box while they are loading, and hand it over whole", async () => {
    let arrive = (_: SettingsAnswer) => {};
    mount("/settings/light", new Promise<SettingsAnswer>((ok) => { arrive = ok; }));
    const steps = window.history.length;
    const box = () => screen.getByRole("textbox", { name: "دوّر في الإعدادات" }) as HTMLInputElement;
    const small = box();
    for (const typed of ["s", "si", "siz"]) fireEvent.change(small, { target: { value: typed } });
    expect([box(), window.location.pathname]).toEqual([small, "/settings/light"]);
    arrive(ANSWER);
    await waitFor(() => expect(box()).not.toBe(small));
    expect([box().value, box().selectionStart, document.activeElement === box()]).toEqual(["siz", 3, true]);
    expect(window.history.length).toBe(steps + 1);
  });

  it("may be a screen elsewhere for now: both lists lead to it, and so does the page's own address", async () => {
    const answer = { ...ANSWER, pages: [...ANSWER.pages, page("crew", "near", { to: "/crew" })] } as unknown as SettingsAnswer;
    mount("/settings", answer);
    await waitFor(() => expect(screen.getAllByRole("link", { name: "صفحة crew" }).map((a) => a.getAttribute("href"))).toEqual(["/crew", "/crew"]));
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

  it.each([["the button", () => save().click()], ["Ctrl+S", () => window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", ctrlKey: true }))]])(
    "save by %s what changed that very moment", async (_, press) => {
      mount("/settings/dust");
      await screen.findByLabelText(/Crater of 5/);
      const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
      env.IS_REACT_ACT_ENVIRONMENT = false; // drawn as a browser draws it: what a drawing leaves for after comes later
      await new Promise<void>((done) => {
        const drawn = new MutationObserver(() => {
          if (!screen.queryByRole("button", { name: "احفظ" })) return;
          drawn.disconnect();
          press();
          done();
        });
        drawn.observe(document.body, { childList: true, subtree: true });
        turn("moon.size", 7);
      });
      env.IS_REACT_ACT_ENVIRONMENT = true;
      expect(await screen.findByText("اتحفظ")).toBeTruthy();
      expect(state.put.mock.calls).toEqual([["/settings/values", { values: { "moon.size": 7 } }]]);
    });

  it("keep what is changed while it saves, still to be saved", async () => {
    let answered: () => void = () => undefined;
    state.put.mockImplementationOnce((_: string, { values }: { values: object }) => new Promise((done) => { answered = () => done({ values: { ...ANSWER.values, ...values } }); }));
    mount();
    fireEvent.change(await screen.findByRole("textbox", { name: "اسم poem" }), { target: { value: "يا قمر" } });
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledTimes(1));
    fireEvent.click(await toggle("اسم shines"));
    fireEvent.change(screen.getByRole("textbox", { name: "اسم poem" }), { target: { value: "يا قمر الليل" } });
    await act(async () => answered());
    expect(await screen.findByText("تغييرين مش محفوظين")).toBeTruthy();
    expect(screen.queryByText("اتحفظ")).toBeNull();
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenLastCalledWith("/settings/values", { values: { "moon.shines": false, "moon.poem": "يا قمر الليل" } }));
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
    const high = await toggle("اسم high");
    await waitFor(() => expect(document.activeElement).toBe(high));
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

describe("what a page makes", () => {
  const drawn = { ...say("صورة القمر", "The moon's picture", "title"), ...say("شوف القمر", "See the moon", "open"), ...say("المقاس من", "Its size is from", "note"), source: "tides" };
  const made = (name: string) => ({ ...say(name, `${name} en`, "title"), ...say(`${name} مثال.`, `${name} is made up.`, "note") });
  const MADE = {
    ...ANSWER,
    pages: [page("light", "near", { preview: drawn }), page("tides", "near")],
    sections: [
      { ...ANSWER.sections[0], preview: made("بدر") },
      { page: "light", id: "dark", order: 2, ...say("الضلمة", "The dark", "title"), preview: made("هلال"), settings: [setting("craters", "text", { suggest: "حفرة كبيرة" }), setting("note", "text")] },
      ANSWER.sections[2],
    ],
    values: { ...ANSWER.values, "moon.craters": "", "moon.note": "" },
  } as unknown as SettingsAnswer;
  const pictures = () => [...document.querySelectorAll("iframe")].map((f) => f.getAttribute("srcdoc"));
  const asked = () => state.post.mock.lastCall?.[1] as { section: string; lang: string; values: Record<string, unknown> };
  beforeEach(() => { state.post.mockReset().mockImplementation(async (_: string, { section, lang }: { section: string; lang: string }) => ({ html: `<p>${section} ${lang}</p>`, width: 80, height: null })); });

  it("is drawn from what is typed and not saved, for the section one works in, in either language", async () => {
    mount("/settings/light", MADE);
    await waitFor(() => expect(pictures()).toContain("<p>light/all ar</p>"));
    expect(asked().values).toEqual({ "moon.shines": true, "moon.size": 5, "moon.poem": "", "moon.phase": "full", "moon.craters": "", "moon.note": "" });
    const field = screen.getByLabelText("اسم craters");
    fireEvent.focus(field);
    fireEvent.change(field, { target: { value: "كبيرة" } });
    await waitFor(() => expect(asked()).toMatchObject({ section: "light/dark", values: { "moon.craters": "كبيرة" } }));
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    await waitFor(() => expect(pictures()).toContain("<p>light/dark en</p>"));
    expect(state.put).not.toHaveBeenCalled();
    expect([...document.querySelectorAll("iframe")].map((f) => f.getAttribute("sandbox")).join()).not.toContain("allow-scripts");
  });

  it("says where the rest comes from, or what is missing there", async () => {
    mount("/settings/light", MADE);
    const box = await screen.findByRole("complementary", { name: "صورة القمر" });
    expect(within(box).getByRole("link", { name: "اكتب ارتفاع البحر" }).getAttribute("href")).toBe("/settings/tides");
    cleanup();
    mount("/settings/light", { ...MADE, checks: [] });
    expect((await screen.findByRole("complementary", { name: "صورة القمر" })).textContent).toContain("بدر مثال. المقاس من صفحة tides");
  });

  it("opens over the page on a phone, and says its name once", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
    mount("/settings/light", { ...MADE, sections: [MADE.sections[0], ANSWER.sections[2]] });
    fireEvent.click(await screen.findByRole("button", { name: "شوف القمر" }));
    const box = await screen.findByRole("dialog", { name: "صورة القمر" });
    await waitFor(() => expect(pictures()).toContain("<p>light/all ar</p>"));
    expect(within(box).queryByText("بدر")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("can be asked for again when it doesn't come, and keeps the page usable", async () => {
    state.post.mockRejectedValueOnce(new ApiError(500, "x"));
    mount("/settings/light", MADE);
    fireEvent.click(await screen.findByRole("button", { name: "جرّب تاني" }));
    await waitFor(() => expect(pictures()).toContain("<p>light/all ar</p>"));
    expect(screen.queryByText("مقدرناش نجيب الشكل.")).toBeNull();
  });

  it("offers words for an empty text: one tap writes them, and only that", async () => {
    mount("/settings/light", MADE);
    const offer = await screen.findByRole("button", { name: /حفرة كبيرة/ });
    expect(screen.getByLabelText<HTMLInputElement>("اسم craters").value).toBe("");
    fireEvent.click(offer);
    expect(screen.getByLabelText<HTMLInputElement>("اسم craters").value).toBe("حفرة كبيرة");
    expect(screen.queryByRole("button", { name: /حفرة كبيرة/ })).toBeNull();
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/values", { values: { "moon.craters": "حفرة كبيرة" } }));
  });
});

describe("the words the search box offers", () => {
  const box = () => screen.findByRole("textbox", { name: /دوّر في الإعدادات|Search settings/ });
  const discount = { ...ANSWER, sections: [{ ...ANSWER.sections[0], settings: [setting("shines", "boolean", { words: "خصم discount" })] }] } as unknown as SettingsAnswer;

  it.each([["ar", "جرّب: خصم"], ["en", "Try discount"]] as const)("are only what this person finds in this shop (%s)", async (locale, hint) => {
    mount("/settings", discount, locale);
    expect((await box()).getAttribute("placeholder")).toBe(hint);
  });

  it("are none when none of them is here", async () => {
    mount("/settings");
    expect((await box()).getAttribute("placeholder")).toBe("اكتب اللي عايز تغيّره");
  });
});

describe("something the shop has none of", () => {
  it("is said once from the first page", async () => {
    mount("/settings", { ...ANSWER, checks: [{ ...ANSWER.checks[0], ...say("مفيش بحر", "There is no sea", "none") }, ANSWER.checks[1]] } as SettingsAnswer);
    const none = await screen.findByRole("button", { name: "مفيش بحر" });
    state.put.mockResolvedValueOnce({ ok: true });
    state.get.mockResolvedValue({ ...ANSWER, checks: [] });
    fireEvent.click(none);
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/none", { page: "tides", none: true }));
    await waitFor(() => expect(screen.queryByText("كمّل دول الأول")).toBeNull());
    expect(document.activeElement?.id).toBe("set-now");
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

describe("several choices, and what needs another", () => {
  const DAYS = [{ value: "sat", ...say("السبت", "Saturday") }, { value: "sun", ...say("الأحد", "Sunday") }, { value: "fri", ...say("الجمعة", "Friday") }];
  const answer = {
    ...ANSWER,
    sections: [
      { page: "light", id: "all", order: 1, ...say("كله", "All of it", "title"), settings: [
        setting("lands", "boolean"), setting("where", "choice", { needs: "moon.lands", options: [{ value: "here", ...say("هنا", "Here") }, { value: "there", ...say("هناك", "There") }] }),
        setting("spot", "text", { needs: "moon.where=there" }), setting("nights", "many", { max: 2, options: DAYS }),
      ] },
      { page: "tides", id: "sea", order: 1, ...say("البحر", "The sea", "title"), settings: [setting("low", "many", { also_on: ["light/all"], options: DAYS })] },
    ],
    values: { "moon.lands": false, "moon.where": "here", "moon.spot": "", "moon.nights": "fri", "moon.low": "sat,fri" },
  } as unknown as SettingsAnswer;

  it("keeps several in their own order, and no more than allowed", async () => {
    mount("/settings/light", answer);
    const group = await screen.findByRole("group", { name: "اسم nights" });
    const day = (name: string) => within(group).getByRole("checkbox", { name }) as HTMLInputElement;
    expect([day("السبت").checked, day("الجمعة").checked]).toEqual([false, true]);
    fireEvent.click(day("السبت"));
    expect(day("الأحد").disabled).toBe(true);
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/values", { values: { "moon.nights": "sat,fri" } }));
  });

  it("names them where they are shown as a link", async () => {
    mount("/settings/light", answer, "en");
    expect((await screen.findByRole("link", { name: /Name of low/ })).textContent).toContain("Saturday, Friday");
  });

  it("draws one only when what it needs is on, or chosen", async () => {
    mount("/settings/light", answer);
    fireEvent.click(await toggle("اسم lands"));
    expect(screen.getByRole("radio", { name: "هنا" })).toBeTruthy();
    expect(screen.queryByLabelText("اسم spot")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "هناك" }));
    expect(screen.getByLabelText("اسم spot")).toBeTruthy();
    fireEvent.click(await toggle("اسم lands"));
    expect(screen.queryByRole("radio", { name: "هنا" })).toBeNull();
    expect(screen.queryByLabelText("اسم spot")).toBeNull();
  });

  it("finds one that isn't drawn at what it needs", async () => {
    mount("/settings/light?at=moon.spot", answer);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("switch", { name: "اسم lands" })));
  });
});

describe("a whole section that needs an answer, a long choice and hours", () => {
  const PHASES = ["new", "young", "half", "full", "old"].map((value) => ({ value, ...say(`شكل ${value}`, `Phase ${value}`) }));
  const answer = {
    ...ANSWER,
    sections: [
      { page: "light", id: "ask", order: 1, settings: [setting("seen", "choice", { options: [{ value: "yes", ...say("أيوه", "Yes") }, { value: "no", ...say("لأ", "No") }] })] },
      { page: "light", id: "night", order: 2, needs: "moon.seen=yes", ...say("الليل", "The night", "title"), settings: [
        setting("shape", "choice", { options: PHASES }), setting("up", "hours"), setting("loud", "boolean"),
      ] },
    ],
    values: { "moon.seen": null, "moon.shape": "full", "moon.up": "", "moon.loud": false },
  } as unknown as SettingsAnswer;

  it("isn't there until the answer, its switches neither", async () => {
    mount("/settings/light", answer);
    fireEvent.click(await screen.findByRole("radio", { name: "لأ" }));
    expect(screen.queryByRole("heading", { name: "الليل" })).toBeNull();
    expect(screen.queryByRole("switch")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "أيوه" }));
    expect(screen.getByRole("heading", { name: "الليل" })).toBeTruthy();
    expect(screen.getByRole("switch", { name: "اسم loud" })).toBeTruthy();
  });

  it("is found at the question, whatever in it was looked for", async () => {
    for (const at of ["moon.loud", "light/night"]) {
      mount(`/settings/light?at=${at}`, answer);
      await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("radio", { name: "أيوه" })));
      cleanup();
    }
  });

  it("opens more than four choices as a list, and takes both ends of the hours as one", async () => {
    mount("/settings/light", { ...answer, values: { ...answer.values, "moon.seen": "yes" } });
    const list = await screen.findByRole("combobox", { name: "اسم shape" }) as HTMLSelectElement;
    expect(list.value).toBe("full");
    fireEvent.change(list, { target: { value: "half" } });
    fireEvent.change(screen.getByLabelText("اسم up: من"), { target: { value: "20:00" } });
    fireEvent.change(screen.getByLabelText("اسم up: لحد"), { target: { value: "04:30" } });
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/values", { values: { "moon.shape": "half", "moon.up": "20:00-04:30" } }));
  });
});

describe("what is a person's own", () => {
  const own = { ...page("mine", ""), group: undefined };
  const mine = { page: "mine", id: "all", order: 1, settings: [setting("hat", "boolean")] };

  it("stands at the foot of the list, in no group", async () => {
    mount("/settings", { ...ANSWER, pages: [...ANSWER.pages, own], sections: [...ANSWER.sections, mine] } as unknown as SettingsAnswer);
    const list = await screen.findByRole("navigation", { name: "الإعدادات" });
    await within(list).findByRole("link", { name: "صفحة light" });
    expect(within(list).queryByRole("link", { name: "صفحة mine" })).toBeNull();
    expect(screen.getAllByRole("link", { name: "صفحة mine" }).map((l) => l.getAttribute("href"))).toEqual(["/settings/mine", "/settings/mine"]); // the list's, and the first page's on a phone
  });

  it("is all there is for whoever has no say in the shop's", async () => {
    mount("/settings", { ...ANSWER, groups: [], pages: [own], sections: [mine], values: { "moon.hat": false }, now: {}, checks: [] } as unknown as SettingsAnswer);
    expect(await toggle("اسم hat")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "صفحة mine" })).toBeTruthy();
    expect(screen.getByText("إعدادات المحل مع المدير.")).toBeTruthy();
  });
});

describe("fields with a column of switches", () => {
  const column = { ...say("على القمر", "On the moon", "title"), ...say("باين", "Show it"), ...say("ظاهر", "Shown", "on"), ...say("مخفي", "Hidden", "off") };
  const FLAG = "data:image/png;base64,AAAA";
  const answer = (values: object, missing: string[] = []) => ({
    ...ANSWER,
    sections: [
      { page: "light", id: "all", order: 1, ...say("كله", "All of it", "title"), beside: column, settings: [
        setting("motto", "text", say("ناقص، ومكانه فاضي.", "Missing, and its place is empty.", "missing")), setting("say_motto", "boolean", { beside: "moon.motto", ...say("اعرض الشعار", "Show the motto") }),
        setting("flag", "image", { ...say("العلم", "Flag"), ...say("PNG.", "PNG.", "help") }), setting("fly_flag", "boolean", { beside: "moon.flag", ...say("ارفع العلم فوق", "Fly the flag") }),
        setting("lonely", "boolean", { beside: "moon.gone" }), setting("loud", "boolean", { needs: "moon.say_motto" }),
      ] },
    ],
    values: { "moon.motto": "", "moon.say_motto": false, "moon.flag": "", "moon.fly_flag": false, "moon.lonely": true, "moon.loud": true, ...values },
    checks: [{ ...ANSWER.checks[0], page: "light", missing }],
  }) as unknown as SettingsAnswer;
  const pick = (file: File) => fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [file] } });

  it("has nothing to switch on until the field is written, and is off again once it's emptied", async () => {
    mount("/settings/light", answer({}));
    const shown = await toggle("اعرض الشعار");
    expect(shown.hasAttribute("disabled") || shown.getAttribute("aria-disabled") === "true").toBe(true);
    expect(screen.getByText("اكتبه الأول")).toBeTruthy();
    expect(screen.getByText("ارفعه الأول")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("اسم motto"), { target: { value: "للأمام" } });
    fireEvent.click(await toggle("اعرض الشعار"));
    expect(screen.getByText("ظاهر")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("اسم motto"), { target: { value: "" } });
    expect((await toggle("اعرض الشعار")).getAttribute("aria-checked")).toBe("false");
  });

  it("says what is wrong right under the field, before its switch", async () => {
    state.put.mockRejectedValue(new ApiError(422, "x", { problems: { "moon.motto": { ar: "طويل.", en: "Too long." } } }));
    mount("/settings/light", answer({}));
    const motto = await screen.findByLabelText("اسم motto");
    fireEvent.change(motto, { target: { value: "للأمام" } });
    fireEvent.click(save());
    const why = await screen.findByText("طويل.");
    expect(motto.parentElement!.contains(why)).toBe(true);
    expect(why.compareDocumentPosition(await toggle("اعرض الشعار")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByText("طويل.")).toHaveLength(1);
  });

  it("gives a switch whose field isn't here a line of its own, and rests one that needs another", async () => {
    mount("/settings/light", answer({ "moon.motto": "للأمام" }));
    expect((await toggle("اسم lonely")).getAttribute("aria-checked")).toBe("true");
    const loud = await toggle("اسم loud");
    expect(loud.getAttribute("aria-disabled") ?? loud.getAttribute("disabled")).not.toBeNull();
    fireEvent.click(await toggle("اعرض الشعار"));
    expect((await toggle("اسم loud")).getAttribute("aria-disabled")).not.toBe("true");
  });

  it("says a field is missing only while the shop is asked for it, or has just emptied it", async () => {
    const { unmount } = mount("/settings/light", answer({}));
    await screen.findByLabelText("اسم motto");
    expect(screen.queryByText("ناقص، ومكانه فاضي.")).toBeNull();
    unmount();
    mount("/settings/light", answer({}, ["moon.motto"]));
    expect(await screen.findByText("ناقص، ومكانه فاضي.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("اسم motto"), { target: { value: "للأمام" } });
    expect(screen.queryByText("ناقص، ومكانه فاضي.")).toBeNull();
  });

  it("takes a picture with the page's save, and says why another won't do", async () => {
    mount("/settings/light", answer({}));
    await screen.findByRole("button", { name: "ارفع العلم" });
    pick(new File(["x"], "flag.gif", { type: "image/gif" }));
    expect(screen.getByRole("alert").textContent).toContain("PNG أو JPG أو WebP");
    const big = new File(["x"], "flag.png", { type: "image/png" });
    Object.defineProperty(big, "size", { value: 6 * 1024 * 1024 });
    pick(big);
    expect(screen.getByRole("alert").textContent).toContain("أكبر من 5 ميجا");
    // A text file renamed .png says it's one: the browser can't open it.
    vi.stubGlobal("createImageBitmap", vi.fn().mockRejectedValueOnce(new Error("no picture")).mockResolvedValue({ close: vi.fn() }));
    pick(new File(["a note"], "note.png", { type: "image/png" }));
    expect(await screen.findByText(/الملف ده مش صورة/)).toBeTruthy();
    pick(new File([new Uint8Array([0, 0, 0])], "flag.png", { type: "image/png" }));
    expect((await screen.findByAltText("العلم")).getAttribute("src")).toBe(FLAG);
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(save());
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/values", { values: { "moon.flag": FLAG } }));
    vi.unstubAllGlobals();
  }, 20_000);

  it("opens the page at the first thing still to write", async () => {
    mount("/settings", answer({}, ["moon.motto", "moon.flag"]));
    const link = await screen.findByRole("button", { name: /^كمّلها/ });
    expect(link.getAttribute("href")).toBe("/settings/light?at=moon.motto");
  });
});
