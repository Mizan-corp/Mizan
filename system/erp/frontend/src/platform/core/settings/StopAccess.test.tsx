// @vitest-environment jsdom
// Someone's page › stopping their access: what the dialog says before the tap, and closing their shift after it.
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation, useParams } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {} }));
const auth = vi.hoisted(() => ({ user: { id: "u1", full_name: "Ammar", is_manager: false }, tenant: null, perms: ["users", "shifts", "supervise"] }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ ...auth, can: (p: string) => auth.perms.includes(p) });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});

import Staff from "./Staff";
import { useI18nStore } from "@/i18n";

configure({ asyncUtilTimeout: 5000 });
Element.prototype.scrollIntoView = () => {};
window.scrollTo = () => {};
const role = (code: string, grants: string[]) => ({ id: `r-${code}`, code, name: code, name_en: code, grants, standard: true, about: code, about_en: code, here: true, made_from: null });
const ROLES = [role("admin", ["users"]), role("cashier", ["pos"]), role("accountant", ["finance"])];
const user = (id: string, full_name: string, code: string, more = {}) => ({
  id, username: id, full_name, role: code, is_active: true, is_manager: false, roles: [ROLES.find((r) => r.code === code)], branches: [], ...more });
const SHIFT = { id: "s1", cashier_id: "u2", cashier_name: "Mona Ali", warehouse_id: "a", status: "open", started_at: "2026-12-28T09:00:00Z" };
const workOf = (path: string) => {
  const r = users.find((u) => path.includes(u.id))!.roles[0]!;
  return { seen: "s", locked: path.includes("u0"), role_id: r.id, role_code: r.code, permissions: r.grants, other_role_ids: [], is_manager: false, position_id: null, warehouse_ids: [] };
};
let users: ReturnType<typeof user>[];
let shifts: () => unknown;

const Where = () => <pre>{JSON.stringify(useLocation())}</pre>;
const View = () => <Staff path={useParams()["*"] ?? ""} values={{}} problems={{}} set={() => {}} onDirty={() => {}} onWork={() => {}} about={() => null} aboutHelp={() => null} />;
async function mount(locale: "ar" | "en" = "ar") {
  useI18nStore.getState().setLocale(locale);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/c/shop/settings/staff"]}>
        <Routes><Route path="/c/shop/settings/staff/*" element={<View />} /><Route path="*" element={<Where />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>);
  await screen.findByRole("link", { name: /Mona Ali/ });
}
/** Their page, beside the list. */
async function open(name: string) {
  fireEvent.click(screen.getByRole("link", { name: new RegExp(name) }));
  await screen.findByRole("heading", { name });
}
async function ask(name: string, label = "وقّف دخوله") {
  await open(name);
  fireEvent.click(await screen.findByRole("button", { name: label }));
  return within(await screen.findByRole("dialog"));
}

describe("stopping access", () => {
  beforeEach(() => {
    auth.perms = ["users", "shifts", "supervise"];
    users = [user("u1", "Ammar", "admin"), user("u0", "The owner", "admin", { owner_account_id: "o1" }), user("u2", "Mona Ali", "cashier"),
      user("u3", "Hany", "accountant"), user("u4", "Karim", "cashier", { is_active: false })];
    shifts = () => [];
    api.get.mockReset();
    api.get.mockImplementation(async (path: string) => (path === "/users" ? users : path === "/authz/access/roles" ? ROLES : path === "/shifts" ? shifts() : path.endsWith("/work") ? workOf(path) : []));
    api.put.mockReset();
    api.put.mockResolvedValue({});
  });
  afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

  it("is offered for anyone but yourself and the owner; one who is stopped is only let back in", async () => {
    await mount();
    expect(api.get).toHaveBeenCalledWith("/users", { include_stopped: "true" });
    await open("Ammar");
    await screen.findByRole("button", { name: "كلمة مرور جديدة" });
    expect(screen.queryByRole("button", { name: "وقّف دخوله" })).toBeNull();
    await open("The owner");
    await screen.findByText(/ده صاحب المحل/);
    expect(screen.queryByRole("button", { name: "وقّف دخوله" })).toBeNull();
    await open("Karim");
    expect(await screen.findByText(/دخوله متوقف/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "وقّف دخوله" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "رجّع دخوله" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/users/u4/access", { active: true }));
  });

  it("warns about unsent sales for who sells, and closes by itself when nothing is left to do", async () => {
    await mount();
    const dialog = await ask("Mona Ali");
    expect(dialog.getByText(/وصّل الجهاز بالنت الأول/)).toBeTruthy();
    await waitFor(() => expect((dialog.getByRole("button", { name: "وقّف دخوله" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(dialog.getByRole("button", { name: "وقّف دخوله" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.put).toHaveBeenCalledWith("/users/u2/access", { active: false });
    expect((await ask("Hany")).queryByText(/وصّل الجهاز بالنت الأول/)).toBeNull();
  });

  it("shows their open shift, and leads to closing it once they are stopped", async () => {
    shifts = () => [SHIFT];
    await mount();
    const dialog = await ask("Mona Ali");
    await dialog.findByText(/عنده وردية مفتوحة من/);
    expect(dialog.queryByText(/آخر مرة جهازه اتصل/)).toBeNull(); // no till has sold on it
    expect(api.get).toHaveBeenCalledWith("/shifts", { cashier_id: "u2", open_only: "true" });
    fireEvent.click(dialog.getByRole("button", { name: "وقّف دخوله" }));
    await screen.findByRole("dialog", { name: /اتوقف/ });
    fireEvent.click(screen.getByRole("button", { name: "عدّ الدرج واقفل الوردية" }));
    const at = JSON.parse((await screen.findByText(/pathname/)).textContent!);
    expect([at.pathname, at.state]).toEqual(["/c/shop/shifts", { closeShift: SHIFT }]);
  });

  it("says when their till was last connected, for the sales it may still hold", async () => {
    shifts = () => [{ ...SHIFT, till_seen_at: "2026-12-28T11:20:00Z" }];
    await mount("en");
    await (await ask("Mona Ali", "Stop access")).findByText(/Their till last connected 28\/12\/2026|Their till last connected /);
    expect(arabicShown()).toEqual([]);
  });

  it("says a shift may be open to who can't see shifts, and stays open on a refusal", async () => {
    auth.perms = ["users"];
    api.put.mockRejectedValue(new Error("ده آخر مدير عام في المحل"));
    await mount();
    const dialog = await ask("Mona Ali");
    expect(dialog.getByText(/لو عنده وردية مفتوحة/)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "وقّف دخوله" }));
    expect(await dialog.findByText("ده آخر مدير عام في المحل")).toBeTruthy();
  });

  it("is all in English for an English reader", async () => {
    shifts = () => [SHIFT];
    await mount("en");
    const dialog = await ask("Mona Ali", "Stop access");
    await dialog.findByText(/They have a shift open since/);
    expect(arabicShown()).toEqual([]);
  });
});
