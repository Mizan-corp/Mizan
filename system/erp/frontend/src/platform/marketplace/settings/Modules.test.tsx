// @vitest-environment jsdom
// The modules page says what comes on with a module and what goes with it before it does either.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: h.get, post: h.post } }));
vi.mock("@/lib/sound", () => ({ sound: new Proxy({}, { get: () => () => {} }) }));

import "@app/components/shellStrings"; // the shell's words come first, as in the app: its «مسح» is "Clear"
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { useModulesStore } from "@app/stores/modules";
import Modules from "./Modules";

const module = (id: string, name: string, name_en: string, more = {}) => ({
  id, name, name_en, category: "x", version: "1", icon: "Boxes", description: "", dependencies: [], is_core: false,
  is_installed: false, installable: true, comes_with: [], ...more,
});
const CATALOG = [
  module("repairs", "تذاكر الصيانة", "Repairs", { comes_with: ["inventory", "sales"] }),
  module("inventory", "المخزون", "Inventory"),
  module("sales", "المبيعات", "Sales"),
];
const named = (id: string) => { const m = CATALOG.find((x) => x.id === id)!; return { id, name: m.name, name_en: m.name_en }; };
const CLINIC = { id: "clinic", name: "العيادة", name_en: "Clinic" };

let on: string[];
let preview: object;
let client: QueryClient;
const SETTINGS = { groups: [], pages: [], sections: [], checks: [], now: {}, values: {} };
function mount() {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["role-screens", "r1"], { menu: [] });
  return render(<MemoryRouter><QueryClientProvider client={client}><ToastProvider><Modules /></ToastProvider></QueryClientProvider></MemoryRouter>);
}
const menuReadAgain = () => client.getQueryState(["role-screens", "r1"])?.isInvalidated;
const catalog = () => CATALOG.map((m) => ({ ...m, is_installed: on.includes(m.id) }));
const turn = (way: string, name: string) => screen.getByRole("button", { name: new RegExp(`^${way} [«“]${name}[»”]$`) });
const toggle = (name: string) => turn("(?:شغّل|وقّف|Turn on|Turn off)", name);

beforeEach(() => {
  on = [];
  h.get.mockImplementation((path: string) => Promise.resolve(path === "/modules/retention" ? [] : path === "/settings/pages" ? SETTINGS : path.endsWith("/uninstall-preview") ? preview
    : { active_preset: "general", active_modules: on, catalog: catalog(), presets: [], categories: [] }));
  h.post.mockImplementation(() => Promise.resolve({ active_modules: ["repairs", "inventory", "sales"], removed: ["inventory", "healthcare_clinic"], mode: "keep" }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });
const start = () => useModulesStore.setState({ catalog: catalog(), activeModules: on, presets: [], families: [] });

describe("what the page lists", () => {
  it("follows the server's list, and finds one by its name once there are many", () => {
    const many = Array.from({ length: 12 }, (_, i) => module(`m${i}`, `وحدة ${i}`, `Module ${i}`));
    useModulesStore.setState({ presets: [], families: [], activeModules: ["clinic"], catalog: [module("inventory", "المخزون", "Inventory"),
      module("restaurant", "المطعم", "Restaurant", { listed: false }), module("clinic", "العيادة", "Clinic", { is_installed: true }), ...many] as never });
    h.get.mockImplementation(() => new Promise(() => {}));
    mount();
    expect(turn("وقّف", "العيادة")).toBeTruthy();
    expect(turn("شغّل", "المخزون")).toBeTruthy();
    expect(screen.queryByText("المطعم")).toBeNull();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "clinic" } });
    expect([screen.queryByText("المخزون"), screen.queryByText("العيادة")].map(Boolean)).toEqual([false, true]);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "المطعم" } });
    expect(screen.getByText("مفيش وحدة بالاسم ده.")).toBeTruthy();
  });

  it("speaks the reader's language, leads to a module's settings, and lets nobody turn off what every shop has", async () => {
    useI18nStore.setState({ locale: "en" });
    on = ["inventory", "contacts"];
    useModulesStore.setState({ activeModules: on, presets: [], families: [],
      catalog: [module("inventory", "المخزون", "Inventory", { is_installed: true, description: "منتجاتك وكمياتها.", description_en: "Your products and how many you have." }),
        module("contacts", "العملاء", "Customers", { is_installed: true, is_core: true }),
        module("core", "النواة", "Core", { is_installed: true, is_core: true, listed: false }), module("batches", "التشغيلات", "Batches")] as never });
    const setting = (name: string, type = "boolean") => ({ name, key: name, type, order: 1, label: "x", label_en: "x", words: "" });
    h.get.mockImplementation((path: string) => path === "/settings/pages" ? Promise.resolve({ groups: [], checks: [], now: {}, values: {}, pages: [{ id: "told" }, { id: "stock" }],
      sections: [{ page: "told", id: "a", settings: [setting("inventory.low", "notice")] }, { page: "stock", id: "b", settings: [setting("inventory.codes")] }] }) : new Promise(() => {}));
    const { container } = mount();
    expect((await screen.findByRole("link", { name: "Settings of “Inventory”" })).getAttribute("href")).toMatch(/\/settings\/stock$/);
    expect(container.textContent).not.toMatch(/[\u0600-\u06FF]/);
    expect(container.textContent).toContain("Your products and how many you have.");
    expect(container.textContent).toContain("In every shopCustomers.");
    expect(container.textContent).not.toMatch(/core/i);
    expect(screen.getAllByRole("button").map((x) => x.getAttribute("aria-label"))).toEqual(["Turn off “Inventory”", "Turn on “Batches”"]);
  });

  it("says what is left of one that was turned off, and gives its copy", async () => {
    start();
    h.get.mockImplementation((path: string) => Promise.resolve(path === "/modules/retention" ? [
      { id: "1", module_id: "repairs", mode: "kept", has_export: false }, { id: "2", module_id: "gone", mode: "deleted", has_export: true }]
      : path === "/settings/pages" ? SETTINGS : { active_preset: "general", active_modules: [], catalog: catalog(), presets: [], categories: [] }));
    mount();
    expect(await screen.findByText(/بياناتها محفوظة\. شغّلها وهتلاقيها زي ما هي/)).toBeTruthy();
    expect(within(screen.getByText("وحدات وقّفتها").parentElement!).getByRole("button", { name: "نزّل النسخة" })).toBeTruthy();
  });

  it("offers to try again when the list doesn't come", async () => {
    useModulesStore.setState({ catalog: [], isLoaded: false, isLoading: false });
    h.get.mockRejectedValue(new Error("off"));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "جرّب تاني" }));
    expect(h.get.mock.calls.filter(([path]) => path === "/modules")).toHaveLength(2);
  });
});

describe("turning a module on", () => {
  it("says what comes with it, and does nothing until it is agreed to", async () => {
    start(); mount();
    fireEvent.click(toggle("تذاكر الصيانة"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["المخزون", "المبيعات"]);
    expect(h.post).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "شغّل الوحدات" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/repairs/toggle", { enabled: true }));
  });

  it("names all that came on, and asks for the side menu again", async () => {
    start(); mount();
    h.post.mockResolvedValue({ active_modules: ["repairs", "inventory", "sales"], added: ["repairs", "inventory", "sales"] });
    fireEvent.click(toggle("تذاكر الصيانة"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "شغّل الوحدات" }));
    expect(await screen.findByText("اشتغلت «تذاكر الصيانة»، ومعاها: المخزون، المبيعات")).toBeTruthy();
    expect(menuReadAgain()).toBe(true);
  });

  it("turns a stopped part of Mizan on again, and none that is on off", async () => {
    const core = (id: string, name: string, on: boolean) => module(id, name, id, { is_core: true, is_installed: on });
    useModulesStore.setState({ presets: [], families: [], catalog: [
      { ...core("purchases", "المشتريات", false), dependencies: ["finance", "inventory"] }, core("finance", "المالية", true), core("inventory", "المخزون", false)] as never });
    h.get.mockImplementation(() => new Promise(() => {}));
    mount();
    expect(screen.getAllByRole("button").map((x) => x.getAttribute("aria-label"))).toEqual(["شغّل «المشتريات»", "شغّل «المخزون»"]);
    fireEvent.click(toggle("المشتريات"));
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/purchases/toggle", { enabled: true }));
  });

  it("asks nothing when it comes alone", async () => {
    start(); mount();
    fireEvent.click(toggle("المخزون"));
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/inventory/toggle", { enabled: true }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("turning a module off", () => {
  const open = async (id: string) => {
    on = ["repairs", "inventory", "sales"]; start(); mount();
    const { name, name_en } = named(id);
    fireEvent.click(toggle(useI18nStore.getState().locale === "en" ? name_en : name));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findAllByText(/محفوظ|kept|مينفعش/);
    return dialog;
  };

  it("names what goes with it, says nothing is deleted, and asks for a plain yes", async () => {
    useI18nStore.setState({ locale: "en" });
    preview = { module: "inventory", removed: [named("inventory"), named("repairs"), named("sales")], roles: [{ name: "كاشير", name_en: "Cashier" }],
      data_kept_always: ["inventory", "repairs", "sales"], blocked_by: [] };
    const dialog = await open("inventory");
    expect(within(dialog).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Repairs", "Sales"]);
    expect(dialog.textContent).toContain("No data is deleted.");
    expect(dialog.textContent).toContain("These roles will no longer see this: Cashier");
    expect(within(dialog).queryAllByRole("radio")).toEqual([]);
    expect(within(dialog).queryByRole("textbox")).toBeNull();
    expect(dialog.textContent).not.toMatch(/[\u0600-\u06FF]/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Turn them off" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/inventory/uninstall", { confirm: "", data: "keep" }));
    await waitFor(() => expect(menuReadAgain()).toBe(true));
  });

  it("says first what isn't finished in them, by name, and lets the owner go on or back", async () => {
    preview = { module: "sales", removed: [named("sales")], roles: [], data_kept_always: ["sales"], blocked_by: [],
      open_work: [{ module: "pos", text: "وردية كريم لسه مفتوحة (الفرع، من {at})", text_en: "x", at: "2026-12-29T09:05:00Z" }] };
    const dialog = await open("sales");
    const said = within(dialog).getByRole("alert").textContent;
    expect(said).toContain("وردية كريم لسه مفتوحة");
    expect(said).not.toContain("{at}");
    expect(within(dialog).getByRole<HTMLButtonElement>("button", { name: "وقّف الوحدة" }).disabled).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "إلغاء" }));
    expect(h.post).not.toHaveBeenCalled();
  });

  it("says which part the activity is built on, by its name in the reader's language", async () => {
    const all = { module: "inventory", removed: [named("inventory"), CLINIC], roles: [], data_kept_always: ["inventory"] };
    preview = { ...all, blocked_by: [CLINIC] };
    expect((await open("inventory")).textContent).toContain(`مينفعش توقّفها، لأن «${CLINIC.name}» هتقف معاها، ونشاط المنشأة بيعتمد عليها.`);
    cleanup();
    preview = { ...all, blocked_by: [named("inventory")] };
    expect((await open("inventory")).textContent).toContain("مينفعش توقّفها، لأن نشاط المنشأة بيعتمد عليها.");
  });

  it("asks only about the data that can be deleted, and for the word in the user's language", async () => {
    preview = { module: "inventory", removed: [named("inventory"), CLINIC], roles: [], data_kept_always: ["inventory"], blocked_by: [] };
    const dialog = await open("inventory");
    expect(within(dialog).getAllByRole("radio")).toHaveLength(2);
    expect(dialog.textContent).toContain("نعمل إيه في بيانات العيادة؟");
    expect(dialog.textContent).toContain("بيانات المخزون بتفضل محفوظة");
    expect(within(dialog).getByRole<HTMLInputElement>("radio", { name: /^خلّيها محفوظة ومخفية/ }).checked).toBe(true);
    expect(dialog.textContent).toContain("وترجع زي ما كانت لو شغّلت الوحدة تاني.");
    expect(dialog.textContent).not.toMatch(/يوم|[0-9]/); // no date: nothing is deleted by itself
    expect(dialog.textContent).not.toMatch(/ثبّت/); // the button on the page says «شغّل»
    expect(dialog.textContent).not.toContain("مفيش بيانات هتتمسح");
    const go = within(dialog).getByRole<HTMLButtonElement>("button", { name: "إزالة الوحدات" });
    expect(dialog.textContent).toContain("للتأكيد اكتب مسح");
    expect(go.disabled).toBe(true);
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: " مسح " } });
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/inventory/uninstall", { confirm: " مسح ", data: "keep" }));
    cleanup();
    useI18nStore.setState({ locale: "en" });
    const inEnglish = await open("inventory");
    const box = within(inEnglish).getByRole("textbox"), word = box.closest("label")!.querySelector("strong")!.textContent;
    fireEvent.change(box, { target: { value: word } });
    expect(inEnglish.querySelector<HTMLButtonElement>("button[type=submit]")!.disabled, `it asks for “${word}”`).toBe(false);
  });
});
