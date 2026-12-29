// @vitest-environment jsdom
// The modules page says what comes on with a module and what goes with it before it does either.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: h.get, post: h.post } }));
vi.mock("@/lib/sound", () => ({ sound: new Proxy({}, { get: () => () => {} }) }));
vi.mock("@app/platform/community/components/CommunityModules", () => ({ CommunityModules: () => null }));
vi.mock("@app/platform/themes/components/ThemesSection", () => ({ ThemesSection: () => null }));
vi.mock("@app/platform/marketplace/components/StoreSection", () => ({ StoreSection: () => null }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { useModulesStore } from "@app/stores/modules";
import "@app/components/shellStrings"; // loaded first, as in the app: its «مسح» is "Clear"
import ModulesPage from "./ModulesPage";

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
const CLINIC = { id: "healthcare_clinic", name: "العيادة", name_en: "Clinic" };

let on: string[];
let preview: object;
let client: QueryClient;
function mount() {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["role-screens", "r1"], { menu: [] });
  return render(<MemoryRouter><QueryClientProvider client={client}><ToastProvider><ModulesPage /></ToastProvider></QueryClientProvider></MemoryRouter>);
}
const menuReadAgain = () => client.getQueryState(["role-screens", "r1"])?.isInvalidated;
const catalog = () => CATALOG.map((m) => ({ ...m, is_installed: on.includes(m.id) }));
const toggle = (name: string) => screen.getByRole("switch", { name: new RegExp(`[«“]${name}[»”]`) });

beforeEach(() => {
  on = [];
  h.get.mockImplementation((path: string) => Promise.resolve(path === "/modules/retention" ? [] : path.endsWith("/uninstall-preview") ? preview
    : { active_preset: "general", active_modules: on, catalog: catalog(), presets: [], categories: [] }));
  h.post.mockImplementation(() => Promise.resolve({ active_modules: ["repairs", "inventory", "sales"], removed: ["inventory", "healthcare_clinic"], mode: "keep" }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });
const start = () => useModulesStore.setState({ catalog: catalog(), activeModules: on, presets: [], families: [] });

describe("what the page lists", () => {
  it("follows the server's list, and leaves out a filter with nothing behind it", () => {
    const at = (id: string, name: string, category: string, more = {}) => module(id, name, id, { category, ...more });
    useModulesStore.setState({ activeModules: ["healthcare_clinic"], presets: [],
      families: [{ id: "trade", name: "تجارة" }, { id: "food", name: "مطاعم" }, { id: "care", name: "رعاية" }] as never,
      catalog: [at("inventory", "المخزون", "trade"), at("restaurant", "المطعم", "food", { listed: false }),
        at("healthcare_clinic", "العيادة", "care", { listed: true, is_installed: true })] as never });
    h.get.mockImplementation(() => new Promise(() => {}));
    mount();
    expect(screen.getByRole("heading", { name: "المخزون" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "العيادة" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "المطعم" })).toBeNull();
    expect(screen.queryByRole("button", { name: /مطاعم/ })).toBeNull();
    expect(screen.getByRole("button", { name: /رعاية/ })).toBeTruthy();
    expect(screen.queryByText("مفيش وحدة بالاسم ده.")).toBeNull();
    fireEvent.change(screen.getByPlaceholderText("ابحث عن وحدة…"), { target: { value: "المطعم" } });
    expect(screen.getByText("مفيش وحدة بالاسم ده.")).toBeTruthy();
  });

  it("speaks the reader's language, names what a module needs, and gives no switch to a part of Mizan", () => {
    useI18nStore.setState({ locale: "en" });
    on = ["inventory", "contacts"];
    useModulesStore.setState({ activeModules: on, activity: { name: "محل صيانة وإلكترونيات", name_en: "Repair & electronics shop" },
      families: [{ id: "x", name: "عام", name_en: "General" }] as never,
      catalog: [module("inventory", "المخزون", "Inventory", { is_installed: true, description: "منتجاتك وكمياتها.", description_en: "Your products and how many you have." }),
        module("contacts", "العملاء", "Customers", { is_installed: true, is_core: true, dependencies: ["core"] }),
        module("core", "النواة", "Core", { is_installed: true, is_core: true, listed: false }),
        module("batches", "التشغيلات", "Batches", { dependencies: ["core", "contacts", "inventory"] })] as never });
    h.get.mockImplementation(() => new Promise(() => {}));
    const { container } = mount();
    expect(container.textContent).not.toMatch(/[\u0600-\u06FF]/);
    expect(container.textContent).toContain("Your business: Repair & electronics shop (1 on)");
    expect(container.textContent).toContain("Your products and how many you have.");
    // A workspace with no activity of its own isn't given one.
    act(() => useModulesStore.setState({ activity: null }));
    expect(container.textContent).not.toContain("Your business");
    expect(container.textContent).toContain("1 on");
    expect(container.textContent).toContain("Needs: Inventory");
    expect(container.textContent).not.toMatch(/core|v1/i);
    expect(screen.getAllByRole("switch").map((x) => [x.getAttribute("aria-label"), x.getAttribute("aria-checked")]))
      .toEqual([["Turn off “Inventory”", "true"], ["Turn on “Batches”", "false"]]);
    expect(screen.getAllByText("Part of Mizan")).toHaveLength(1);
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

  it("gives a stopped part of Mizan its switch, and none to one that is on", async () => {
    const core = (id: string, name: string, on: boolean) => module(id, name, id, { is_core: true, is_installed: on });
    useModulesStore.setState({ presets: [], families: [], catalog: [
      { ...core("purchases", "المشتريات", false), dependencies: ["finance", "inventory"] }, core("finance", "المالية", true), core("inventory", "المخزون", false)] as never });
    h.get.mockImplementation(() => new Promise(() => {}));
    mount();
    expect(screen.getAllByRole("switch").map((x) => x.getAttribute("aria-label"))).toEqual(["شغّل «المشتريات»", "شغّل «المخزون»"]);
    expect(screen.getAllByText("واقفة")).toHaveLength(2);
    expect(screen.getByText("بتحتاج: المخزون")).toBeTruthy(); // the one that is on isn't said
    expect(screen.getByText("من ضمن ميزان")).toBeTruthy();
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
    await within(dialog).findAllByText(/محفوظ|kept/);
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
    expect(await screen.findByText("الوحدات وقفت، وبياناتها محفوظة.")).toBeTruthy();
    cleanup();
    useI18nStore.setState({ locale: "en" });
    const box = within(await open("inventory")).getByRole("textbox"), word = box.closest("label")!.querySelector("strong")!.textContent;
    fireEvent.change(box, { target: { value: word } });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Remove the modules" }).disabled, `it asks for “${word}”`).toBe(false);
  });
});
