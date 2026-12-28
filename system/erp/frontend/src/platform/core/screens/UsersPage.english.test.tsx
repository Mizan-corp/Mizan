// @vitest-environment jsdom
// Users › Permissions and Roles in English (E1-06b, sf7). In English mode the screen writes its own
// words in English and names permissions, roles and job titles by their name_en; a role the owner
// made with only an Arabic name shows it as written, marked lang="ar". The permissions dialog lists
// the installed modules' permissions; any the role already holds from a module that isn't
// installed stays listed, apart, so saving never drops it unseen (a retail shop saw food,
// manufacturing and pharma permissions, 24 of them blank).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { arabicShown } from "@app/testing/arabicShown";

const ADMIN = { id: "r1", code: "admin", name: "مدير عام", name_en: "General manager" };
const CASHIER = { id: "r2", code: "cashier", name: "كاشير", name_en: "Cashier" };
const DRIVER = { id: "r5", code: "ws-x-1a2b3c", name: "مندوب توصيل", name_en: null };
const MONAS = { id: "r9", code: "cashier-1a2b3c4d", name: "كاشير — Mona Ali", name_en: "Cashier — Mona Ali" };

const USERS = [
  { id: "u1", username: "ammar", full_name: "Ammar Mohamed", role: "admin", is_active: true, is_manager: true,
    roles: [ADMIN], acting_role_name: ADMIN.name, acting_role_name_en: ADMIN.name_en, owner_account_id: "o1",
    position_id: "p1", position_name: "مدير الفرع", position_name_en: "Branch manager",
    branches: [], all_branches: true, needs_branch: false },
  { id: "u2", username: "mona", full_name: "Mona Ali", role: "cashier", is_active: true, is_manager: false,
    roles: [MONAS], acting_role_name: MONAS.name, acting_role_name_en: MONAS.name_en, owner_account_id: null,
    position_id: null, position_name: null, position_name_en: null, branches: [], all_branches: false, needs_branch: true },
  { id: "u3", username: "sara", full_name: "Sara Hassan", role: "cashier", is_active: false, is_manager: false,
    roles: [DRIVER], acting_role_name: DRIVER.name, acting_role_name_en: null, owner_account_id: null,
    position_id: null, position_name: null, position_name_en: null },
];
const PERMISSIONS = [
  { id: "pos", name: "نقطة البيع", name_en: "Point of sale", module: "pos", installed: true },
  { id: "inventory", name: "المخزون والأصناف", name_en: "Inventory and products", module: "inventory", installed: true },
  { id: "users", name: "المستخدمون والأدوار", name_en: "Users and roles", module: "core", installed: true },
  { id: "repairs:view", name: "عرض تذاكر الصيانة", name_en: "View repair tickets", module: "repairs", installed: false },
  { id: "clinic", name: "العيادة كاملة", name_en: "Whole clinic", module: "healthcare_clinic", installed: false },
];
const ROLES = [
  { ...ADMIN, grants: ["inventory", "pos", "supervise", "users"], standard: true },
  { ...CASHIER, grants: ["pos"], standard: true },
  { ...DRIVER, grants: ["pos"], standard: false },
];
const POSITIONS = [
  { id: "p1", code: "branch_manager", name: "مدير الفرع", name_en: "Branch manager", activity: "general", standard: true, suggested_role_ids: ["r1"] },
  { id: "p2", code: "technician", name: "فني صيانة", name_en: "Repair technician", activity: "retail", standard: true, suggested_role_ids: [] },
];

const api = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {} }));

import UsersPage from "./UsersPage";
import { useI18nStore } from "@/i18n";

let branches = [{ id: "w1", name: "Main shop" }, { id: "w2", name: "Maadi" }];

function serve() {
  api.get.mockImplementation(async (path: string) => {
    if (path === "/users") return USERS;
    if (path === "/stock/warehouses") return branches;
    if (path === "/authz/access/permissions") return PERMISSIONS;
    if (path === "/authz/access/roles") return ROLES;
    if (path === "/authz/access/positions") return POSITIONS;
    // Mona's acting role holds the clinic permission, from a module this shop doesn't have.
    if (path === "/permissions/u2") return { permissions: ["clinic", "pos"], is_manager: false };
    if (path === "/authz/access/users/u2/roles") return { roles: [{ ...CASHIER, grants: ["pos"], standard: true }], active_role_id: "r2" };
    throw new Error(`unexpected ${path}`);
  });
  api.put.mockResolvedValue({});
}

async function mount(locale: "ar" | "en") {
  useI18nStore.getState().setLocale(locale);
  serve();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><UsersPage /></QueryClientProvider>);
  await screen.findByText("Mona Ali");
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}

function rowOf(name: string): HTMLElement {
  return screen.getByText(name).closest("tr") as HTMLElement;
}

afterEach(() => {
  cleanup();
  useI18nStore.getState().setLocale("ar");
  localStorage.clear();
  vi.clearAllMocks();
});

describe("Users in English", () => {
  it("lists users with their roles and job titles in English", async () => {
    await mount("en");
    expect(screen.getByRole("heading", { name: "Users and permissions" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Current role" })).toBeTruthy();
    const ammar = rowOf("Ammar Mohamed");
    expect(within(ammar).getAllByText("General manager").length).toBe(2);
    expect(within(ammar).getByText("Branch manager")).toBeTruthy();
    expect(within(rowOf("Mona Ali")).getAllByText("Cashier — Mona Ali").length).toBe(2);
    expect(within(rowOf("Mona Ali")).getByText("Active")).toBeTruthy();
    // The owner's own name for a role, as they wrote it.
    const sara = rowOf("Sara Hassan");
    expect(within(sara).getAllByText("مندوب توصيل")[0].closest('[lang="ar"]')).toBeTruthy();
    expect(within(sara).getByText("Suspended")).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });

  it("names permissions in English and lists the installed modules' ones, plus any the role holds", async () => {
    await mount("en");
    fireEvent.click(within(rowOf("Mona Ali")).getByRole("button", { name: "Permissions" }));
    const dialog = await screen.findByRole("dialog", { name: "Permissions — Mona Ali" });
    await within(dialog).findByLabelText("Point of sale");
    expect((within(dialog).getByLabelText("Point of sale") as HTMLInputElement).checked).toBe(true);
    expect((within(dialog).getByLabelText("Inventory and products") as HTMLInputElement).checked).toBe(false);
    expect(within(dialog).getByLabelText("Users and roles")).toBeTruthy();
    // Not installed and not held: left out.
    expect(within(dialog).queryByLabelText("View repair tickets")).toBeNull();
    // Not installed but held: listed apart, still ticked.
    const apart = within(dialog).getByRole("group", { name: "Held from modules that aren't installed" });
    expect((within(apart).getByLabelText("Whole clinic") as HTMLInputElement).checked).toBe(true);
    expect(arabicShown()).toEqual([]);

    // Saving keeps it: nothing is dropped unseen.
    fireEvent.click(within(dialog).getByLabelText("Inventory and products"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save permissions" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/permissions/u2",
      { permissions: ["clinic", "pos", "inventory"], is_manager: false }));
  });

  it("writes the roles dialog in English, with job titles by their English names", async () => {
    await mount("en");
    fireEvent.click(within(rowOf("Mona Ali")).getByRole("button", { name: "Roles" }));
    const dialog = await screen.findByRole("dialog", { name: "Roles — Mona Ali" });
    await within(dialog).findByLabelText(/^General manager/);
    expect((within(dialog).getByLabelText(/^Cashier/) as HTMLInputElement).checked).toBe(true);
    expect(within(dialog).getByText("Workspace's own")).toBeTruthy();
    expect(within(dialog).getAllByText("4 permissions").length).toBe(1);
    expect(within(dialog).getAllByText("1 permission").length).toBe(2);
    const title = within(dialog).getByLabelText("Job title") as HTMLSelectElement;
    expect([...title.options].map((o) => o.textContent)).toEqual(["— No job title —", "Repair technician", "Branch manager"]);
    expect([...title.querySelectorAll("optgroup")].map((g) => g.label)).toEqual(["For the workspace's activity", "General"]);
    expect(within(dialog).getAllByText("مندوب توصيل")[0].closest('[lang="ar"]')).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });

  it("writes the new-user and password dialogs in English", async () => {
    await mount("en");
    fireEvent.click(screen.getByRole("button", { name: "New user" }));
    const create = await screen.findByRole("dialog", { name: "New user" });
    const role = within(create).getByLabelText("Role") as HTMLSelectElement;
    expect([...role.options].map((o) => o.textContent)).toEqual(["General manager", "Cashier"]);
    expect(arabicShown()).toEqual([]);
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    fireEvent.click(within(rowOf("Mona Ali")).getByRole("button", { name: "New password" }));
    await screen.findByRole("dialog", { name: "New password — mona" });
    expect(screen.getByRole("button", { name: "Set the password" })).toBeTruthy();
    expect(within(rowOf("Ammar Mohamed")).getByLabelText("The owner's password is changed in the owner panel")).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });
});

describe("Users' branches (#171)", () => {
  const typeNewUser = async () => {
    fireEvent.click(screen.getByRole("button", { name: "New user" }));
    const form = await screen.findByRole("dialog", { name: "New user" });
    for (const [label, value] of [["Username *", "hana"], ["Full name *", "Hana Aly"], ["Password *", "Pass12345!"]]) {
      fireEvent.change(within(form).getByLabelText(label), { target: { value } });
    }
    return form;
  };
  const CREATE = { name: "Create the user" };

  it("says who has no branch, and saves the ones the owner picks", async () => {
    await mount("en");
    expect(screen.getByRole("status").textContent).toContain("Mona Ali");
    expect(within(rowOf("Mona Ali")).getByText("No branch")).toBeTruthy();
    expect(within(rowOf("Ammar Mohamed")).getByText("All branches")).toBeTruthy();
    fireEvent.click(within(rowOf("Mona Ali")).getByRole("button", { name: "Branches" }));
    const dialog = await screen.findByRole("dialog", { name: "Branches — Mona Ali" });
    fireEvent.click(await within(dialog).findByLabelText("Maadi"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save branches" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/users/u2/warehouses", { warehouse_ids: ["w2"] }));
    expect(arabicShown()).toEqual([]);
  });

  it("asks a new cashier's branch when there are several, and not a supervisor's", async () => {
    await mount("en");
    const form = await typeNewUser();
    const create = within(form).getByRole("button", CREATE) as HTMLButtonElement;
    expect(create.disabled).toBe(true);
    fireEvent.change(within(form).getByLabelText("Role"), { target: { value: "admin" } });
    expect(within(form).queryByLabelText("Main shop")).toBeNull();
    expect(create.disabled).toBe(false);
    fireEvent.change(within(form).getByLabelText("Role"), { target: { value: "cashier" } });
    fireEvent.click(within(form).getByLabelText("Main shop"));
    fireEvent.click(create);
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users",
      { username: "hana", full_name: "Hana Aly", password: "Pass12345!", role: "cashier", warehouse_ids: ["w1"] }));
  });

  it("leaves a one-branch shop to the server: nothing to pick", async () => {
    branches = [{ id: "w1", name: "Main shop" }];
    await mount("en");
    const form = await typeNewUser();
    expect(within(form).getByText("Works in “Main shop”, the workspace’s only branch.")).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", CREATE));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/users",
      { username: "hana", full_name: "Hana Aly", password: "Pass12345!", role: "cashier" }));
  });
});

describe("Users in Arabic", () => {
  it("keeps its Arabic names and lists the same permissions", async () => {
    await mount("ar");
    expect(screen.getByRole("heading", { name: "المستخدمون والصلاحيات" })).toBeTruthy();
    expect(within(rowOf("Ammar Mohamed")).getAllByText("مدير عام").length).toBe(2);
    expect(within(rowOf("Ammar Mohamed")).getByText("مدير الفرع")).toBeTruthy();
    fireEvent.click(within(rowOf("Mona Ali")).getByRole("button", { name: "الصلاحيات" }));
    const dialog = await screen.findByRole("dialog", { name: "صلاحيات — Mona Ali" });
    await within(dialog).findByLabelText("نقطة البيع");
    expect(within(dialog).queryByLabelText("عرض التصنيع")).toBeNull();
    const apart = within(dialog).getByRole("group", { name: "مُسندة من وحدات غير مثبتة" });
    expect((within(apart).getByLabelText("العيادة كاملة") as HTMLInputElement).checked).toBe(true);
  });
});
