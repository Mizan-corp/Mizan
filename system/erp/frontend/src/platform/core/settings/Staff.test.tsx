// @vitest-environment jsdom
// Settings › Staff and permissions, inside the settings page itself: its one bar saves someone's work.
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";
import type { Person, Work } from "./work";
import { managerSays } from "./parts";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api }));
const auth = vi.hoisted(() => ({ user: { id: "u1", full_name: "Ammar", is_manager: false, all_branches: true }, tenant: null, perms: [] as string[] }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ ...auth, can: (p: string) => auth.perms.includes(p) });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});
vi.mock("@app/framework/registry", async () => ({ moduleDefinitions: [(await import("../index")).default] }));

import { ApiError } from "@/lib/api";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import SettingsFrame from "@app/framework/settings/SettingsFrame";

configure({ asyncUtilTimeout: 10_000 });
const EVERY = ["pos", "shifts", "sales", "sales:discount", "supervise", "users", "settings", "clinic"];
const role = (code: string, name: string, name_en: string, grants: string[], more = {}) => ({
  id: `r-${code}`, code, name, name_en, grants, standard: true, about: `شغل ${name}.`, about_en: `Work of ${name_en}.`, here: true, made_from: null, may_give: true, ...more });
const ROLES = [
  role("admin", "مدير عام", "General manager", EVERY), role("cashier", "كاشير", "Cashier", ["pos", "shifts", "sales:discount"]),
  role("keeper", "أمين مخازن", "Storekeeper", ["sales"]), role("doctor", "طبيب", "Doctor", ["clinic"], { here: false }),
  role("packer", "تغليف", "Packing", ["sales"], { standard: false, about: null, about_en: null }),
  role("cashier-0000000a", "كاشير — كريم", "Cashier — Karim", ["pos", "shifts", "sales:discount", "sales", "clinic"], { standard: false, about: null, about_en: null, made_from: "cashier" }),
];
const area = (id: string, name: string, name_en: string) => ({ id, name, name_en });
const SELLING = area("selling", "البيع", "Selling"), OFFICE = area("management", "الإدارة", "Management");
const PERMISSIONS = [
  { id: "pos", name: "يبيع", name_en: "Sell", installed: true, area: SELLING }, { id: "shifts", name: "يفتح ورديته", name_en: "Open their shift", installed: true, area: SELLING },
  { id: "sales", name: "يشوف الفواتير", name_en: "See sales", installed: true, area: SELLING }, { id: "sales:discount", name: "يدّي خصم", name_en: "Give discounts", installed: true, area: SELLING },
  { id: "supervise", name: "يشرف على الفروع", name_en: "Supervise branches", is_new: true, about: "بيتابع شغلهم.", about_en: "Follows their work.", installed: true, area: OFFICE }, { id: "users", name: "يدير الموظفين", name_en: "Manage staff", installed: true, area: OFFICE },
  { id: "settings", name: "يغيّر الإعدادات", name_en: "Change settings", installed: true, area: OFFICE, company: true },
  { id: "clinic", name: "يكشف على المرضى", name_en: "Examine patients", installed: false, area: area("module:clinic", "العيادة", "Clinic") },
].map((p) => ({ company: false, ...p, manages: ["supervise", "users", "settings"].includes(p.id), may_give: true }));
const TITLES = [{ id: "t1", name: "بائع", name_en: "Salesperson", activity: "general", standard: true, here: true, suggested_role_ids: ["r-cashier"] },
  { id: "t2", name: "أمين المخزن", name_en: "Stock clerk", activity: "general", standard: true, here: true, suggested_role_ids: ["r-keeper"] }];
const person = (id: string, full_name: string, code: string, more: Partial<Person> = {}): Person => {
  const { id: rid, name, name_en } = ROLES.find((r) => r.code === code)!;
  return { id, username: full_name.split(" ")[0].toLowerCase(), full_name, is_active: true, is_manager: false, roles: [{ id: rid, code, name, name_en }], branches: [], ...more };
};
const workOf = (code: string, more: Partial<Work> = {}): Work => {
  const own = ROLES.find((r) => r.code === code)!, base = ROLES.find((r) => r.code === own.made_from) ?? own;
  return { seen: "s1", locked: false, role_id: base.id, role_code: code, permissions: own.grants, other_role_ids: [], is_manager: false, position_id: null, warehouse_ids: [], all_branches: false, one_place: false, ...more };
};
const say = (ar: string, en: string, key: string) => ({ [key]: ar, [`${key}_en`]: en });
const PAGE = { id: "staff", group: "team", order: 1, icon: "Users", view: "core.staff", each: { role: "roles" }, ...say("الموظفين والصلاحيات", "Staff and permissions", "title"), ...say("مين بيدخل.", "Who signs in.", "intro") };
const LIMIT = { page: "staff", id: "discounts", order: 1, each: "role", settings: [{ name: "sales.discount_limits", key: "discount_limits", type: "number", order: 1, min: 0, max: 100, words: "",
  ...say("أقصى خصم", "Most off", "label"), ...say("نسبة من السعر.", "A share of the price.", "help"), ...say("%", "%", "unit"),
  grant: "sales:discount", ...say("الخصم مقفول عنده", "Discounts are off for them", "not_granted") }] };

let people: Person[], work: Record<string, Work>, branches: { id: string; name: string; mine?: boolean }[], sections: unknown[], shifts: unknown[], titles: unknown[], wide: boolean;

async function mount(at = "", locale: "ar" | "en" = "ar") {
  useI18nStore.getState().setLocale(locale);
  window.history.pushState({ idx: 0 }, "", `/settings/staff${at}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><BrowserRouter><ToastProvider>
    <Routes><Route path="/settings/*" element={<SettingsFrame />} /><Route path="*" element={<p>elsewhere</p>} /></Routes>
  </ToastProvider></BrowserRouter></QueryClientProvider>);
}
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const row = (name: string) => screen.findByRole("link", { name: new RegExp(name) });
const right = async (area: string, name: string) => {
  const opener = await button(new RegExp(`^${area}`));
  if (opener.getAttribute("aria-expanded") !== "true") fireEvent.click(opener);
  return screen.findByRole("switch", { name });
};
const saved = () => api.put.mock.calls.filter(([path]) => String(path).endsWith("/work"));

beforeEach(() => {
  wide = true;
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: wide, media: query, addEventListener: () => {}, removeEventListener: () => {} }));
  Element.prototype.scrollIntoView = () => {};
  window.scrollTo = () => {};
  auth.perms = EVERY;
  auth.user = { ...auth.user, id: "u1", all_branches: true };
  branches = [{ id: "w1", name: "Main shop" }, { id: "w2", name: "Maadi" }];
  people = [person("u1", "Ammar Mohamed", "admin", { all_branches: true }), person("u2", "Mona Ali", "cashier", { needs_branch: true }),
    person("u3", "Karim Saad", "cashier-0000000a", { branches: [branches[0]] }), person("u4", "Salma Hassan", "cashier", { is_active: false, branches: [branches[0]] })];
  work = { u1: workOf("admin", { all_branches: true }), u2: workOf("cashier"), u3: workOf("cashier-0000000a", { warehouse_ids: ["w1"] }), u4: workOf("cashier", { warehouse_ids: ["w1"] }) };
  sections = [LIMIT];
  titles = TITLES;
  shifts = [];
  api.get.mockReset();
  api.get.mockImplementation(async (path: string) => {
    if (path === "/settings/pages") return { groups: [{ id: "team", order: 1, ...say("الفريق", "Team", "title") }], pages: [PAGE], sections, checks: [], now: {},
      values: { "sales.discount_limits@admin": 100, "sales.discount_limits@cashier": 10, "sales.discount_limits@cashier-0000000a": 10 } };
    const one = path.match(/^\/users\/(.+)\/work$/);
    if (one) return work[one[1]];
    return { "/users": people, "/authz/access/roles": ROLES.map((r) => ({ ...r, may_give: r.grants.every((p) => auth.perms.includes(p)) })),
      "/authz/access/permissions": PERMISSIONS.map((p) => ({ ...p, may_give: auth.perms.includes(p.id) })), "/authz/access/positions": titles, "/stock/warehouses": branches, "/shifts": shifts }[path] ?? {};
  });
  api.put.mockReset();
  api.put.mockImplementation(async (path: string, body: Work) => {
    const one = path.match(/^\/users\/(.+)\/work$/);
    return one ? (work[one[1]] = { ...work[one[1]], ...body, seen: "s2" }) : { values: {} };
  });
  api.post.mockReset();
  api.post.mockImplementation(async () => { people = [...people, person("u9", "Hana Aly", "cashier")]; work.u9 = workOf("cashier"); return { id: "u9" }; });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); useI18nStore.getState().setLocale("ar"); });

describe("the list", () => {
  it("says each one's role and branch, and opens whoever can't work yet", async () => {
    await mount("", "en");
    expect((await row("Ammar Mohamed")).textContent).toContain("General manager · All branches");
    expect((await row("Mona Ali")).textContent).toContain("Cashier · No branch");
    // One with permissions of their own goes by the role it was made from.
    expect((await row("Karim Saad")).textContent).toContain("Cashier · Main shop");
    expect((await row("Salma Hassan")).textContent).toContain("Stopped");
    expect((await screen.findByRole("heading", { name: "Mona Ali" }))).toBeTruthy();
    expect(await screen.findByText(/Without a branch they can't sell/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Mona Ali/ }).getAttribute("aria-current")).toBe("true");
    expect(arabicShown()).toEqual([]);
  });

  it("is a page of its own on a phone, and so is each one in it", async () => {
    wide = false;
    await mount();
    await row("Mona Ali");
    expect(screen.queryByRole("heading", { name: "Mona Ali" })).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: /Mona Ali/ }));
    expect(await screen.findByRole("heading", { name: "Mona Ali" })).toBeTruthy();
    expect(window.location.pathname).toBe("/settings/staff/u2");
  });

  it("says so when it didn't load, and tries again", async () => {
    const answers = api.get.getMockImplementation()!;
    api.get.mockImplementation(async (path: string) => { if (path === "/users") throw new Error("no"); return answers(path); });
    await mount();
    expect(await screen.findByText("الموظفين ماتحمّلوش.")).toBeTruthy();
    api.get.mockImplementation(answers);
    fireEvent.click(screen.getByRole("button", { name: /تاني|إعادة/ }));
    await row("Mona Ali");
  });
});

describe("one person", () => {
  it("says what changes in their rights before it is saved, and saves all of it in one go", async () => {
    await mount("/u2", "en");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Maadi" }));
    fireEvent.click(await right("Selling", "See sales"));
    fireEvent.click(await right("Selling", "Give discounts"));
    expect(screen.getByText("Added to the role")).toBeTruthy();
    expect(screen.getByText("Taken off the role")).toBeTruthy();
    const says = screen.getByText(/What changes for/).parentElement!;
    expect(says.textContent).toContain("Gains: See sales");
    expect(says.textContent).toContain("Loses: Give discounts");
    expect(says.textContent).toContain("Branches: \u2068Maadi\u2069");
    expect(screen.getByText("3 unsaved changes")).toBeTruthy();
    expect(saved()).toEqual([]);
    expect(arabicShown()).toEqual([]);
    fireEvent.click(await button("Save"));
    await screen.findByText("Saved");
    expect(saved()).toEqual([["/users/u2/work", { seen: "s1", role_id: "r-cashier", permissions: ["pos", "shifts", "sales"], other_role_ids: [], is_manager: false, position_id: null, warehouse_ids: ["w2"], all_branches: false }]]);
    expect(screen.queryByText(/What changes for/)).toBeNull();
  });

  it("says whose file a module keeps, in the module's own words, and opens it for whoever may", async () => {
    const file = { title: "ملفه في المرتبات", title_en: "Payroll file", none: "مش مربوط بموظف.", none_en: "Not linked to an employee.", permission: "payroll" };
    work.u3 = { ...work.u3, file: { ...file, name: "كريم سعد", about: "فني صيانة", action: "افتح الملف", action_en: "Open it", to: "/hr?employee=e3" } };
    work.u4 = { ...work.u4, file: { ...file, name: null, about: null, action: "اربطه", action_en: "Link it", to: "/hr" } };
    await mount("/u3");
    expect((await screen.findByText("ملفه في المرتبات")).parentElement!.textContent).toBe("ملفه في المرتباتكريم سعد · فني صيانة");
    expect(screen.queryByRole("link", { name: "افتح الملف" })).toBeNull();
    fireEvent.click(await right("البيع", "يشوف الفواتير"));
    fireEvent.click(await button("احفظ"));
    await waitFor(() => expect(saved().length).toBe(1));
    expect(saved()[0][1]).not.toHaveProperty("file");
    cleanup();
    auth.perms = [...EVERY, "payroll"];
    await mount("/u4", "en");
    expect((await screen.findByText("Payroll file")).parentElement!.textContent).toBe("Payroll fileNot linked to an employee.");
    expect((await screen.findByRole("link", { name: "Link it" })).getAttribute("href")).toMatch(/\/hr$/);
  });

  it("their file and their branches are on one page: ticking all of them saves neither the file nor what the server alone knows", async () => {
    const file = { title: "ملفه في المرتبات", title_en: "Payroll file", name: "كريم سعد", about: null, none: "", none_en: "", action: "افتح الملف", action_en: "Open it", to: "/hr?employee=e3", permission: "payroll" };
    work.u2 = workOf("admin", { warehouse_ids: ["w1"], file });
    await mount("/u2", "en");
    // The salaries are the whole company's: whoever has no such right sees whose file it is, with no link.
    expect((await screen.findByText("Payroll file")).parentElement!.textContent).toBe("Payroll fileكريم سعد");
    expect(screen.queryByRole("link", { name: "Open it" })).toBeNull();
    fireEvent.click(await screen.findByRole("checkbox", { name: "All branches" }));
    fireEvent.click(await button("Save"));
    await screen.findByText("Saved");
    expect(Object.keys(saved()[0][1] as object).sort()).toEqual(["all_branches", "is_manager", "other_role_ids", "permissions", "position_id", "role_id", "seen", "warehouse_ids"]);
    expect(saved()[0][1]).toMatchObject({ all_branches: true });
  });

  it("another role brings its own permissions, as one change; putting it back is none", async () => {
    await mount("/u3", "en");
    expect(await screen.findByText("Differs from the role")).toBeTruthy();
    fireEvent.click(await button("Change"));
    expect(screen.queryByRole("radio", { name: /Doctor/ })).toBeNull(); // no clinic here
    fireEvent.click(screen.getByRole("radio", { name: /Storekeeper/ }));
    expect(screen.getByText("1 unsaved change")).toBeTruthy();
    const says = screen.getByText(/What changes for/).parentElement!;
    expect(says.textContent).toContain("Role: from Cashier to Storekeeper");
    expect(says.textContent).toContain("Loses: Sell, Open their shift, Give discounts");
    // Back to a cashier is the role as it is, without what this one had besides.
    fireEvent.click(screen.getByRole("radio", { name: /Cashier/ }));
    expect(says.textContent).toContain("Loses: See sales");
    fireEvent.click(await button("Discard"));
    await waitFor(() => expect(screen.queryByText(/unsaved/)).toBeNull());
    fireEvent.click(await right("Selling", "See sales"));
    fireEvent.click(await right("Selling", "See sales"));
    expect(screen.queryByText(/unsaved/)).toBeNull();
  });

  it("what they hold from a part that is off is apart, never hidden, and stays when something else changes", async () => {
    await mount("/u3", "en");
    const patients = await right("For parts that are off", "Examine patients");
    expect(patients.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Maadi" }));
    fireEvent.click(await button("Save"));
    await screen.findByText("Saved");
    expect(saved()[0][1]).toMatchObject({ permissions: ["pos", "shifts", "sales:discount", "sales", "clinic"], warehouse_ids: ["w1", "w2"] });
  });

  it("«كل الفروع» is asked of who manages something, and says what comes with it before it is saved, and what goes", async () => {
    await mount("/u3", "en");
    const says = () => screen.getByText(/What changes for/).parentElement!.textContent;
    await screen.findByRole("switch", { name: "Manager" });
    expect(screen.queryByRole("checkbox", { name: "All branches" })).toBeNull(); // a cashier of every branch is still a cashier
    fireEvent.click(screen.getByRole("switch", { name: "Manager" }));
    expect(says()).toContain("Gains: What a manager does");
    expect(says()).not.toContain("Branches:");
    fireEvent.click(await button("Change"));
    fireEvent.click(screen.getByRole("radio", { name: /General or branch manager/ }));
    expect(screen.getByRole("heading", { name: "Role: Branch manager" })).toBeTruthy();
    expect(screen.getByText("They manage only the branches you choose.")).toBeTruthy();
    expect(says()).not.toContain("Change settings");

    const every = () => screen.findByRole("checkbox", { name: "All branches" });
    expect(document.getElementById((await every()).getAttribute("aria-describedby")!)!.textContent).toBe("And any branch opened later. It comes with shop settings.");
    fireEvent.click(await every());
    expect(screen.getByRole("heading", { name: "Role: General manager" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Maadi" })).toBeNull();
    expect(says()).toContain("Role: from Cashier to General manager");
    expect(says()).toMatch(/Gains: .*Change settings/);
    expect(says()).toContain("Branches: all of them, and any opened later");
    expect(arabicShown()).toEqual([]);
    fireEvent.click(await button("Save"));
    await screen.findByText("Saved");
    expect(saved()[0][1]).toMatchObject({ role_id: "r-admin", all_branches: true, warehouse_ids: ["w1"] });

    fireEvent.click(await every());
    expect(screen.getByText("1 unsaved change")).toBeTruthy();
    expect(says()).toContain("Loses: Change settings");
    expect(says()).toContain("Branches: \u2068Main shop\u2069");
  });

  it("goes with what it widened: a manager of every branch made a cashier is one of their own", async () => {
    work.u2 = workOf("admin", { all_branches: true, warehouse_ids: ["w2"] });
    await mount("/u2", "en");
    fireEvent.click(await button("Change"));
    fireEvent.click(screen.getByRole("radio", { name: /Cashier/ }));
    expect(screen.queryByRole("checkbox", { name: "All branches" })).toBeNull();
    fireEvent.click(await button("Save"));
    await screen.findByText("Saved");
    expect(saved()[0][1]).toMatchObject({ role_id: "r-cashier", all_branches: false, warehouse_ids: ["w2"] });
  });

  it("holds for their other role that manages: opening the page changes nothing, and the page says when it does", async () => {
    work.u2 = workOf("cashier", { all_branches: true, other_role_ids: ["r-admin"], warehouse_ids: ["w1"] });
    await mount("/u2", "en");
    const every = await screen.findByRole("checkbox", { name: "All branches" });
    expect((every as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText(/holds when they work as a role that manages/)).toBeTruthy();
    expect(screen.queryByText(/unsaved change/)).toBeNull();
    fireEvent.click(await button(/^Advanced/));
    expect(await screen.findByRole("checkbox", { name: "General manager" })).toBeTruthy();
    fireEvent.click(every);
    expect(screen.getByText("1 unsaved change")).toBeTruthy();
    expect(screen.getByText("No “All branches”")).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Branch manager" })).toBeTruthy();
    fireEvent.click(await button("Save"));
    await screen.findByText("Saved");
    expect(saved()[0][1]).toMatchObject({ role_id: "r-cashier", other_role_ids: ["r-admin"], all_branches: false });
  });

  it("a right that waits for every branch is on and pale, and isn't counted among what they may do", async () => {
    work.u2 = workOf("admin", { warehouse_ids: ["w1"] });
    await mount("/u2", "en");
    const settings = await right("Management", "Change settings");
    expect([settings.getAttribute("aria-checked"), settings.className.includes("opacity-45")]).toEqual(["true", true]);
    expect(document.getElementById(settings.getAttribute("aria-describedby")!)!.textContent).toBe("Needs “All branches”");
    expect((await button(/^Management/)).textContent).toContain("2 of 3");
    fireEvent.click(await screen.findByRole("checkbox", { name: "All branches" }));
    expect((await right("Management", "Change settings")).className).not.toContain("opacity-45");
    expect((await button(/^Management/)).textContent).toContain("All");
  });

  it("a new right says so, and what it gives where its name doesn't", async () => {
    for (const [locale, area, name, says] of [["en", "Management", "Supervise branches", ["New", "Follows their work."]], ["ar", "الإدارة", "يشرف على الفروع", ["جديدة", "بيتابع شغلهم."]]] as const) {
      await mount("/u2", locale);
      const it = await right(area, name);
      expect(it.getAttribute("aria-describedby")!.split(" ").map((id) => document.getElementById(id)!.textContent)).toEqual(says);
      cleanup();
    }
  });

  it("a branch's manager puts people in their own branches, and is never offered them all", async () => {
    auth.user.all_branches = false;
    branches = [{ ...branches[0], mine: false }, { ...branches[1], mine: true }];
    work.u2 = workOf("admin", { warehouse_ids: ["w2"] });
    await mount("/u2", "en");
    expect(await screen.findByRole("checkbox", { name: "Maadi" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Main shop" })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "All branches" })).toBeNull();
  });

  it("a shop of one place never sees the question", async () => {
    branches = [branches[0]];
    work.u2 = workOf("admin", { warehouse_ids: ["w1"], one_place: true });
    await mount("/u2", "en");
    expect(await screen.findByRole("heading", { name: "Role: General manager" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "All branches" })).toBeNull();
    expect(screen.queryByText(/Needs/)).toBeNull();
  });

  it("a limit rests while what it limits isn't allowed", async () => {
    await mount("/u3", "en");
    const limit = await screen.findByRole("textbox", { name: "Most off: Karim Saad" }) as HTMLInputElement;
    expect([limit.value, limit.disabled]).toEqual(["10", false]);
    fireEvent.click(await right("Selling", "Give discounts"));
    expect(limit.disabled).toBe(true);
    expect(document.getElementById(limit.getAttribute("aria-describedby")!)!.textContent).toBe("Discounts are off for them");
    fireEvent.click(await right("Selling", "Give discounts"));
    expect(limit.disabled).toBe(false);
  });

  it("someone else's change meanwhile is shown before anything is saved over it", async () => {
    api.put.mockRejectedValueOnce(new ApiError(409, "حد تاني غيّر الموظف ده"));
    await mount("/u2");
    fireEvent.click(await screen.findByRole("checkbox", { name: "Maadi" }));
    work.u2 = workOf("keeper", { seen: "s9" });
    fireEvent.click(await button("احفظ"));
    expect(await screen.findByText("حد تاني غيّر الموظف ده")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "الدور: أمين مخازن" })).toBeTruthy();
    fireEvent.click(await button("احفظ"));
    await waitFor(() => expect(saved()).toHaveLength(2));
    expect(saved()[1][1]).toMatchObject({ seen: "s9", role_id: "r-keeper", warehouse_ids: ["w2"] });
  });

  it("nobody gives what their own role doesn't have, nor changes who can do more", async () => {
    auth.perms = ["users", "pos", "shifts", "sales:discount"];
    work.u1 = workOf("admin", { locked: true });
    await mount("/u2", "en");
    expect((await right("Selling", "See sales")).getAttribute("aria-disabled") ?? (await right("Selling", "See sales")).hasAttribute("data-disabled")).toBeTruthy();
    expect(screen.getByText("Your own role doesn't have it")).toBeTruthy();
    fireEvent.click(await button("Change"));
    expect((screen.getByRole("radio", { name: /General or branch manager/ }) as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(await row("Ammar Mohamed"));
    expect(await screen.findByText(/They can do more than you/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stop access" })).toBeNull();
  });

  it("the owner's card says where his details and password are", async () => {
    people[0].owner_account_id = "o1";
    await mount("/u1", "en");
    expect(await screen.findByText(/details and password are in the owner panel/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Set a new one" })).toBeNull();
  });

  it("a job title only suggests a role", async () => {
    await mount("/u2", "en");
    fireEvent.click(await button(/^Advanced/));
    fireEvent.change(screen.getByLabelText("Job title"), { target: { value: "t2" } });
    expect(screen.getByText(/Job title: Stock clerk/)).toBeTruthy();
    expect(screen.getByText("1 unsaved change")).toBeTruthy();
    fireEvent.click(await button(/The usual role is “Storekeeper”/));
    expect(screen.getByText("Role: from Cashier to Storekeeper")).toBeTruthy();
  });

  it("a job title of another activity shows on whoever has it, apart, and is offered to nobody else", async () => {
    titles = [...TITLES, { id: "t3", name: "صيدلي", name_en: "Pharmacist", activity: "pharmacy", standard: true, here: false, suggested_role_ids: [] }];
    work.u2 = workOf("cashier", { position_id: "t3" });
    await mount("/u2", "en");
    fireEvent.click(await button(/^Advanced.*Pharmacist/));
    expect(screen.getByLabelText<HTMLSelectElement>("Job title").selectedOptions[0].text).toBe("Pharmacist");
    expect(within(screen.getByRole("group", { name: "Not for your kind of shop" })).getAllByRole("option")).toHaveLength(1);
    cleanup();
    await mount("/u3", "en");
    fireEvent.click(await button(/^Advanced/));
    expect(screen.queryByRole("option", { name: "Pharmacist" })).toBeNull();
    expect(screen.getByRole("option", { name: "Salesperson" })).toBeTruthy();
  });
});

describe("roles", () => {
  it("say what each does, who has it and its limit, and only those with work here", async () => {
    await mount("/roles", "en");
    const cashier = (await screen.findByText("Cashier")).closest("li")!;
    expect(cashier.textContent).toContain("Work of Cashier.");
    expect(cashier.textContent).toContain("Mona Ali");
    expect(cashier.textContent).toContain("Karim Saad\u2069 (with permissions of their own)");
    expect(cashier.textContent).not.toContain("Salma"); // stopped
    expect(screen.queryByText("Doctor")).toBeNull();
    expect(screen.getByText("Packing").closest("li")!.textContent).toContain("A role your shop made, with 1 permission.");
    // Only a role that may give discounts has a limit.
    expect(within(screen.getByText("Storekeeper").closest("li")!).queryByRole("textbox")).toBeNull();
    fireEvent.change(within(cashier).getByRole("textbox", { name: "Most off: Cashier" }), { target: { value: "7,5" } });
    fireEvent.click(await button("Save"));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/settings/values", { values: { "sales.discount_limits@cashier": 7.5 } }));
    expect(arabicShown()).toEqual([]);
  });

  it("have no limit to set when nothing asks for one", async () => {
    sections = [];
    await mount("/roles");
    await screen.findByText("كاشير");
    expect(screen.queryByRole("textbox")).toBeNull();
  });
});

describe("someone new", () => {
  const fill = async (values: Record<string, string>) => {
    fireEvent.click(await button("Add someone"));
    const form = within(await screen.findByRole("dialog"));
    for (const [label, value] of Object.entries(values)) fireEvent.change(form.getByLabelText(label), { target: { value } });
    return form;
  };
  const HANA = { "Name": "Hana Aly", "Sign-in name": "hana", "A password to start with": "Pass12345!" };

  it("is asked for what is missing, by name, and opens on their page", async () => {
    await mount("", "en");
    const form = await fill({ "Sign-in name": "Mona", "A password to start with": "short" });
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    for (const why of ["Write their name.", "That name is taken. Choose another.", "At least 8 letters or digits.", /Choose at least one branch/]) expect(form.getByText(why)).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
    for (const [label, value] of Object.entries(HANA)) fireEvent.change(form.getByLabelText(label), { target: { value } });
    fireEvent.click(form.getByRole("checkbox", { name: "Main shop" }));
    expect(arabicShown()).toEqual([]);
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users", { full_name: "Hana Aly", username: "hana", password: "Pass12345!", role: "cashier", warehouse_ids: ["w1"] }));
    expect(await screen.findByRole("heading", { name: "Hana Aly" })).toBeTruthy();
    expect(window.location.pathname).toBe("/settings/staff/u9");
  });

  it("hears at the field why a password everyone uses is refused", async () => {
    api.post.mockRejectedValueOnce(new ApiError(400, "This is one of the most used passwords", { detail: "…", field: "password" }));
    await mount("", "en");
    const form = await fill({ ...HANA, "Sign-in name": "ab", "A password to start with": "12345678" });
    fireEvent.click(form.getByRole("checkbox", { name: "Main shop" }));
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    expect(form.getByText("At least 3 letters.")).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.change(form.getByLabelText("Sign-in name"), { target: { value: "abu" } });
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    const password = form.getByLabelText("A password to start with");
    await waitFor(() => expect(password.getAttribute("aria-invalid")).toBe("true"));
    expect(document.getElementById(password.getAttribute("aria-describedby")!)!.textContent).toBe("This is one of the most used passwords");
    expect(document.activeElement).toBe(password);
    fireEvent.change(password, { target: { value: "Pass12345!" } });
    expect(form.queryByText(/most used/)).toBeNull();
  });

  it("a manager starts in the branches chosen for them, or gets them all with one tick", async () => {
    await mount("", "en");
    const form = await fill(HANA), role = form.getByLabelText("Role") as HTMLSelectElement;
    expect(form.queryByRole("checkbox", { name: "All branches" })).toBeNull();
    fireEvent.change(role, { target: { value: "admin" } });
    expect(role.selectedOptions[0].text).toBe("Branch manager");
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    expect(form.getByText(/Choose at least one branch/)).toBeTruthy();
    fireEvent.click(form.getByRole("checkbox", { name: "All branches" }));
    expect(role.selectedOptions[0].text).toBe("General manager");
    expect(form.queryByRole("checkbox", { name: "Maadi" })).toBeNull();
    expect(arabicShown()).toEqual([]);
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users", { full_name: "Hana Aly", username: "hana", password: "Pass12345!", role: "admin", is_manager: true, all_branches: true }));
  });

  it.each([["as it starts", true], ["turned off by whoever adds them", false]])("the «مدير» switch is in sight for a manager only, %s", async (_, on) => {
    await mount("", "en");
    const form = await fill(HANA);
    expect(form.queryByRole("switch")).toBeNull();
    fireEvent.change(form.getByLabelText("Role"), { target: { value: "admin" } });
    const manager = form.getByRole("switch", { name: "Manager" });
    expect(manager.getAttribute("aria-checked")).toBe("true");
    expect(document.getElementById(manager.getAttribute("aria-describedby")!)!.textContent).toMatch(/^Approves returns/); // this shop has no finance
    expect(managerSays(["finance"])).toMatch(/^بيسحب من الخزنة/);
    if (!on) fireEvent.click(manager);
    fireEvent.click(form.getByRole("checkbox", { name: "Maadi" }));
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users", expect.objectContaining({ role: "admin", is_manager: on, warehouse_ids: ["w2"] })));
  });

  it("a branch's manager adds people to their own branch, chosen already when it is the only one", async () => {
    auth.user.all_branches = false;
    branches = [{ ...branches[0], mine: false }, { ...branches[1], mine: true }];
    await mount("", "en");
    const form = await fill(HANA);
    expect(form.getAllByRole("checkbox")).toHaveLength(1);
    fireEvent.click(form.getByRole("button", { name: "Add them" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users", { full_name: "Hana Aly", username: "hana", password: "Pass12345!", role: "cashier", warehouse_ids: ["w2"] }));
  });

  it("isn't asked for a branch when there is only one", async () => {
    branches = [branches[0]];
    await mount("", "en");
    const one = await fill(HANA);
    fireEvent.click(one.getByRole("button", { name: "Add them" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users", { full_name: "Hana Aly", username: "hana", password: "Pass12345!", role: "cashier" }));
  });
});
