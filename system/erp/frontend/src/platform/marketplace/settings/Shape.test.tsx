// @vitest-environment jsdom
// «شكل الشغل» shows what the server says follows from each press, and nothing changes until it is saved.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: h.get, post: h.post, put: h.put } }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { today } from "@/lib/format";
import { moduleDefinitions } from "@app/framework/registry";
import type { Work } from "@app/framework/settings/types";
import { usePlace } from "@app/framework/settings/place";
import { useModulesStore } from "@app/stores/modules";
import ShapePage, { type Line, type Shape } from "./Shape";

configure({ asyncUtilTimeout: 10_000 });

const said = (ar: string, en: string) => ({ ar, en });
const line = (name: string, label: [string, string], on: boolean, more: Partial<Line> = {}): Line => ({
  name, label: said(...label), about: said(`عن ${label[0]}.`, `About ${label[1]}.`), intro: null, icon: "Boxes", on, was: on, may_close: true,
  because: null, says: null, inside: [], ...more,
});
const stock = (on: boolean, more = {}) => line("inventory", ["المخزون", "Stock"], on, more);
const till = (on: boolean, more = {}) => line("pos", ["الكاشير", "Till"], on, more);
const repairs = (on: boolean, more = {}) => line("repairs", ["الصيانة", "Repairs"], on, more);
const advances = (on: boolean, more = {}) => line("hr.advances", ["السلف", "Cash advances"], on, more);
const staff = (on: boolean, inside = [advances(true)], more = {}) =>
  line("hr", ["الموظفين والمرتبات", "Staff and salaries"], on, { inside: on ? inside : [], intro: said("ملف كل موظف موجود دايمًا.", "Each employee's file is always there."), ...more });
const shape = (lines: Line[], more: Partial<Shape> = {}): Shape => ({ lines, always: [said("العملاء", "Customers"), said("التقارير", "Reports")], presses: [], changes: [], unfinished: null, ...more });
const change = (l: Line) => ({ name: l.name, label: l.label, on: l.on });

const shift = (who: string, at: string) => ({
  names: [who, "المعادي"], text: "وردية مفتوحة من {at}", text_en: "Shift open since {at}", at, to: "/shifts", open: "افتح الورديات", open_en: "Open shifts",
});
const plain = (el: HTMLElement) => el.textContent!.replace(/[\u2066-\u2069]/g, "");

const KEPT = shape([stock(true), till(true), staff(true), repairs(false)]);
const CLOSED = shape([stock(false, { was: true }), till(false, { was: true, because: { kind: "gone", name: said("المخزون", "Stock") } }), staff(true), repairs(false)], {
  presses: [{ name: "inventory", on: false }],
  changes: [change(stock(false)), change(till(false)), { name: "sales", label: null, on: false }],
});
const setting = (name: string, type = "boolean") => ({ name, key: name, type, order: 1, label: "x", label_en: "x", words: "" });
const SETTINGS = { groups: [], checks: [], now: {}, values: {},
  pages: [{ id: "staff", title: "الموظفين", title_en: "Staff", intro: "المرتبات والحضور.", intro_en: "Pay and attendance.", group: "shop", order: 1 }],
  sections: [{ page: "staff", id: "pay", order: 1, settings: [setting("hr.start"), setting("hr.more", "link")] }] };

let kept: Shape;
let work: Work | null;
const onWork = (w: Work | null) => { work = w; };
const Place = () => <output data-testid="place">{JSON.stringify(usePlace())}</output>;
const mount = (path = "") => render(
  <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider>
    <ShapePage {...({ path, onWork } as unknown as Parameters<typeof ShapePage>[0])} /><Place />
  </ToastProvider></QueryClientProvider></MemoryRouter>);
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const told = () => document.querySelector("p[role=status]")!.textContent; // beside the messages' own
const group = (name: string) => within(screen.getByRole("region", { name }));

beforeEach(() => {
  kept = KEPT;
  work = null;
  h.get.mockImplementation((path: string) => Promise.resolve(path === "/modules/shape" ? kept : path === "/settings/pages" ? SETTINGS : { active_modules: ["core", "hr"] }));
  h.post.mockResolvedValue(CLOSED);
  h.put.mockImplementation(async () => (kept = shape([staff(true), stock(false), till(false), repairs(false)])));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("the parts of the work", () => {
  it("are listed by whether they are on, with what every shop has under them", async () => {
    mount();
    await button("اقفل المخزون");
    expect(group("شغّال عندك").getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["اقفل المخزون", "اقفل الكاشير"]);
    expect(group("شغّال عندك").getByText("العملاء، التقارير.")).toBeTruthy();
    expect(group("شغّال عندك").getByRole("link", { name: /الموظفين والمرتبات/ }).getAttribute("href")).toContain("/settings/work/hr");
    expect(group("تقدر تشغّله").getByRole("button").getAttribute("aria-label")).toBe("شغّل الصيانة");
    expect(work).toBeNull();
  });

  it("say what a press closes before it is saved, and saving sends just that", async () => {
    mount();
    fireEvent.click(await button("اقفل المخزون"));
    expect(await screen.findByText("هيتقفل كمان: مابيشتغلش من غير «المخزون».")).toBeTruthy();
    expect(h.post).toHaveBeenCalledWith("/modules/shape/look", { presses: [{ name: "inventory", on: false }] });
    expect(told()).toBe("المخزون: هيتقفل. لسه ماتحفظش.");
    await waitFor(() => expect(document.activeElement?.getAttribute("aria-label"), "it moved to the other list, and is still the one in hand").toBe("شغّل المخزون"));
    expect(work!.count, "what only goes along isn't counted").toBe(2);
    render(<>{work!.says}</>);
    expect(screen.getByText("المخزون، الكاشير")).toBeTruthy();
    expect(screen.queryByText("هيظهر:")).toBeNull();
    expect(h.put).not.toHaveBeenCalled();

    await act(() => work!.save());
    expect(h.put).toHaveBeenCalledWith("/modules/shape", { presses: [{ name: "inventory", on: false }], expects: ["inventory", "pos", "sales"] });
    expect(work).toBeNull();
    await waitFor(() => expect(useModulesStore.getState().activeModules, "the menu follows").toEqual(["core", "hr"]));
  });

  it("add a press to those before it, and go back all at once", async () => {
    mount();
    fireEvent.click(await button("اقفل المخزون"));
    fireEvent.click(await button("شغّل الصيانة"));
    await waitFor(() => expect(h.post).toHaveBeenLastCalledWith("/modules/shape/look", { presses: [{ name: "inventory", on: false }, { name: "repairs", on: true }] }));
    await waitFor(() => expect(work).toBeTruthy());
    act(() => work!.discard());
    expect(await button("اقفل المخزون")).toBeTruthy();
    expect(work).toBeNull();
  });

  it("leave nothing to save once a press is taken back", async () => {
    mount();
    fireEvent.click(await button("اقفل المخزون"));
    h.post.mockResolvedValue(KEPT);
    fireEvent.click(await button("شغّل المخزون"));
    expect(await button("اقفل المخزون")).toBeTruthy();
    await waitFor(() => expect(work).toBeNull());
  });

  it("aren't closed over work that isn't finished: it is named, with where to finish it", async () => {
    h.post.mockResolvedValue(shape(KEPT.lines, { unfinished: { name: "inventory", of: said("الكاشير", "Till"), work: [
      shift("منى", "2020-12-29T08:00:00Z"), shift("كريم", `${today().slice(0, 4)}-06-15T08:00:00Z`)] } }));
    mount();
    fireEvent.click(await button("اقفل المخزون"));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("«الكاشير» مابيشتغلش من غيره. خلّص ده الأول:");
    expect(within(alert).getAllByRole("listitem").map(plain), "the year is said when it isn't this one").toEqual([
      "منى · المعادي · وردية مفتوحة من 29 ديسمبر 2020، 10:00 ص", expect.stringMatching(/^كريم · المعادي · وردية مفتوحة من 15 يونيو، 1[01]:00 ص$/)]);
    expect(within(alert).getAllByRole("link").map((a) => a.getAttribute("href")), "one place, one link").toEqual([expect.stringContaining("/shifts")]);
    expect(work).toBeNull();
    expect(told()).toBe("");
  });

  it("name three of what isn't finished and count the rest, each name in its own direction in English too", async () => {
    useI18nStore.setState({ locale: "en" });
    h.post.mockResolvedValue(shape(KEPT.lines, { unfinished: { name: "pos", of: null, work: Array.from({ length: 20 }, (_, n) => shift(`كريم ${n}`, "2020-12-29T08:00:00Z")) } }));
    mount();
    fireEvent.click(await button("Turn off Till"));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getAllByRole("listitem")).toHaveLength(3);
    expect([...alert.querySelectorAll("li:first-child bdi")].map((b) => b.textContent)).toEqual(["كريم 0", "المعادي"]);
    expect(plain(alert)).toMatch(/^Finish this first:كريم 0 · المعادي · Shift open since .*and 17 moreOpen shifts$/);
  });

  it("are looked at again when saving is refused, and the refusal is passed on", async () => {
    h.put.mockRejectedValue(new Error("حد تاني غيّر شكل الشغل"));
    mount();
    fireEvent.click(await button("اقفل المخزون"));
    await waitFor(() => expect(work).toBeTruthy());
    h.post.mockClear();
    await act(() => expect(work!.save()).rejects.toThrow("حد تاني"));
    expect(h.post).toHaveBeenCalledWith("/modules/shape/look", { presses: [{ name: "inventory", on: false }] });
    expect(work, "still there to save").toBeTruthy();
    expect((await button("شغّل المخزون")).hasAttribute("disabled")).toBe(false);
  });

  it("open the window of one that has come on, only once it is saved, until it is closed", async () => {
    const definition = moduleDefinitions.find((m) => m.id === "repairs")!, before = definition.turnedOn;
    definition.turnedOn = ({ onClose }) => <div role="dialog"><button onClick={onClose}>بعدين</button></div>;
    try {
      h.post.mockResolvedValue(shape([stock(true), repairs(true, { was: false })], { presses: [{ name: "repairs", on: true }], changes: [change(repairs(true))] }));
      h.put.mockImplementation(async () => (kept = shape([stock(true), repairs(true)])));
      mount();
      fireEvent.click(await button("شغّل الصيانة"));
      await waitFor(() => expect(work).toBeTruthy());
      expect(screen.queryByRole("dialog")).toBeNull();
      await act(() => work!.save());
      fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button"));
      expect(screen.queryByRole("dialog")).toBeNull();

      h.post.mockResolvedValue(shape([stock(true), repairs(false, { was: true })], { presses: [{ name: "repairs", on: false }], changes: [change(repairs(false))] }));
      h.put.mockImplementation(async () => (kept = KEPT));
      fireEvent.click(await button("اقفل الصيانة"));
      await waitFor(() => expect(work).toBeTruthy());
      await act(() => work!.save());
      expect(await button("شغّل الصيانة")).toBeTruthy();
      expect(screen.queryByRole("dialog"), "nor when it is turned off").toBeNull();
    } finally {
      definition.turnedOn = before;
    }
  });

  it("say so when they don't load, and load again", async () => {
    h.get.mockRejectedValueOnce(new Error("لا"));
    mount();
    expect((await screen.findByRole("alert")).textContent).toContain("شكل الشغل ماتحمّلش.");
    fireEvent.click(await button("جرّب تاني"));
    expect(await button("اقفل المخزون")).toBeTruthy();
  });
});

describe("one part, opened", () => {
  it("has a switch for each thing in it, the way to its settings, and closes as a whole", async () => {
    h.post.mockResolvedValue(shape([staff(true, [advances(false, { was: true, says: said("اللي اتصرف بيفضل.", "What was paid stays.") })])], {
      presses: [{ name: "hr.advances", on: false }], changes: [change(advances(false))] }));
    mount("hr");
    const one = await screen.findByRole("switch", { name: "السلف" });
    expect(one.getAttribute("aria-checked")).toBe("true");
    expect(JSON.parse(screen.getByTestId("place").textContent!)).toEqual({ title: "الموظفين والمرتبات", back: "/settings/work", intro: "ملف كل موظف موجود دايمًا." });
    expect((await screen.findByRole("link", { name: /المرتبات والحضور/ })).getAttribute("href")).toContain("/settings/staff");
    fireEvent.click(one);
    await waitFor(() => expect(screen.getByRole("switch", { name: "السلف" }).getAttribute("aria-checked")).toBe("false"));
    expect(h.post).toHaveBeenCalledWith("/modules/shape/look", { presses: [{ name: "hr.advances", on: false }] });
    expect(screen.getByRole("switch", { name: "السلف" }).getAttribute("aria-describedby")).toBeTruthy();
    expect(screen.getByText("اللي اتصرف بيفضل.")).toBeTruthy();
    await waitFor(() => expect(work?.count).toBe(1));
    h.post.mockResolvedValue(shape([staff(false, [], { was: true })], { presses: [{ name: "hr", on: false }], changes: [change(staff(false))] }));
    fireEvent.click(await button("اقفل الكل في الموظفين والمرتبات"));
    expect(await button("شغّل الموظفين والمرتبات")).toBeTruthy();
    expect(screen.getByText("هيستخبى من عند الكل لما تحفظ، وكل اللي سجّلته بيفضل.")).toBeTruthy();
  });

  it("is the whole list for an address that isn't one", async () => {
    mount("nothing");
    expect(await button("اقفل المخزون")).toBeTruthy();
    expect(screen.getByTestId("place").textContent).toBe("null");
  });

  it("speaks English", async () => {
    useI18nStore.setState({ locale: "en" });
    document.documentElement.lang = "en";
    mount();
    fireEvent.click(await button("Turn off Stock"));
    expect(await screen.findByText("Turns off too: it can't work without “Stock”.")).toBeTruthy();
    expect(document.querySelector("section")!.parentElement!.textContent).not.toMatch(/[\u0600-\u06ff]/);
    await waitFor(() => expect(work).toBeTruthy());
    render(<div data-testid="says">{work!.says}</div>);
    expect(screen.getByTestId("says").textContent).toBe("Will be hidden:Stock, Till");
    cleanup();
    mount("hr");
    expect(await button("Turn all off in Staff and salaries")).toBeTruthy();
    expect(document.querySelector("section")!.parentElement!.textContent).not.toMatch(/[\u0600-\u06ff]/);
  });
});
