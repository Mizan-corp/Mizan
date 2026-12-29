// @vitest-environment jsdom
// The shop's sign-in page: its three looks, and the names of who signed in on this device.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, post: state.post } }));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() } }));

import { useI18nStore } from "@/i18n";
import { ApiError } from "@/lib/api";
import { useAuth, type TenantInfo } from "@/stores/auth";
import { coloursOf, contrast } from "../components/signin/looks";
import { COLOURS, MOST, peopleHere, rememberPerson } from "../components/signin/people";
import LoginPage from "./LoginPage";

const staff = (username: string, name = username) => ({
  id: username, username, full_name: name, role: "cashier", permissions: [], is_manager: false, default_warehouse_id: null,
  acting_role: { id: "r", code: "cashier", name: "كاشير", name_en: "Cashier" },
}) as Parameters<typeof rememberPerson>[1];
const done = vi.fn();
function open(look?: string, more: { login_config?: object; handed?: object } = {}) {
  const tenant = { id: "t1", slug: "nile", name: "متجر النيل", login_config: { look, ...more.login_config } } as unknown as TenantInfo;
  return render(
    <MemoryRouter initialEntries={[{ pathname: "/c/nile/login", state: more.handed }]}>
      <QueryClientProvider client={new QueryClient()}><LoginPage tenant={tenant} tenantSlug="nile" onSuccess={done} /></QueryClientProvider>
    </MemoryRouter>);
}
const box = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const enter = () => fireEvent.submit(document.querySelector("form")!);

beforeEach(() => {
  state.post.mockResolvedValue({ access_token: "x" });
  state.get.mockResolvedValue(staff("sara", "سارة أحمد"));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear(); useAuth.getState().logout(); useI18nStore.setState({ locale: "ar" }); });

describe("choose your name", () => {
  it("asks a new device for the username, then remembers who signed in, without their password", async () => {
    open();
    fireEvent.change(box("اسم المستخدم أو الإيميل"), { target: { value: "sara" } });
    fireEvent.change(box("كلمة السر"), { target: { value: "s3cret!" } });
    enter();
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(state.post).toHaveBeenCalledWith("/auth/login", { username: "sara", password: "s3cret!", tenant_slug: "nile" });
    expect(peopleHere("t1").map((p) => [p.username, p.name, p.role])).toEqual([["sara", "سارة أحمد", "كاشير"]]);
    expect(localStorage.getItem("mizan.signin.people.t1")).not.toMatch(/s3cret|"x"|token/);
    expect(peopleHere("t2")).toEqual([]); // another shop at this address sees none of them
  });

  it("asks a known person for the password only, and lets a password manager see whose it is", async () => {
    rememberPerson("t1", staff("sara", "سارة أحمد"));
    open();
    press(/سارة أحمد/);
    expect(screen.queryByLabelText("اسم المستخدم أو الإيميل")).toBeNull();
    const hidden = document.querySelector<HTMLInputElement>("input[autocomplete=username]")!;
    expect([hidden.value, hidden.readOnly]).toEqual(["sara", true]);
    expect(document.activeElement).toBe(box("كلمة السر"));
    fireEvent.change(box("كلمة السر"), { target: { value: "p" } });
    enter();
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/auth/login", { username: "sara", password: "p", tenant_slug: "nile" }));
  });

  it("goes back to the names, on to someone else, and takes a name off the device", () => {
    rememberPerson("t1", staff("sara", "سارة"));
    rememberPerson("t1", staff("ali", "علي"));
    open();
    press(/سارة/);
    press("مش أنا");
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "اختار اسمك" }));
    press(/حد تاني/);
    expect(box("اسم المستخدم أو الإيميل").value).toBe("");
    press("ارجع للأسماء");
    press(/سارة/);
    press("شيل اسمي من الجهاز ده");
    expect(screen.getByRole("status").textContent).toBe("سارة اتشال من الجهاز ده.");
    expect(peopleHere("t1").map((p) => p.username)).toEqual(["ali"]);
    press(/علي/);
    press("شيل اسمي من الجهاز ده");
    expect(box("اسم المستخدم أو الإيميل")).toBeTruthy(); // nobody left: straight to the username
  });

  it("drops a stopped person and says why; a wrong password keeps them", async () => {
    rememberPerson("t1", staff("sara", "سارة"));
    open();
    press(/سارة/);
    fireEvent.change(box("كلمة السر"), { target: { value: "p" } });
    state.post.mockRejectedValueOnce(new ApiError(401, "اسم المستخدم أو كلمة المرور غير صحيحة"));
    enter();
    expect((await screen.findByRole("alert")).textContent).toBe("كلمة السر غلط. جرّب تاني.");
    expect(peopleHere("t1").length).toBe(1);
    state.post.mockRejectedValueOnce(new ApiError(403, "دخولك متوقّف. كلّم صاحب المحل."));
    enter();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("دخولك متوقّف. كلّم صاحب المحل."));
    expect(peopleHere("t1")).toEqual([]);
    expect(box("اسم المستخدم أو الإيميل")).toBeTruthy();
  });

  it("keeps the last eight, the latest first, and survives a list it can't read", () => {
    for (let i = 0; i < MOST + 2; i++) rememberPerson("t1", staff(`u${i}`));
    rememberPerson("t1", staff("u5"));
    expect(peopleHere("t1").map((p) => p.username)).toEqual(["u5", "u9", "u8", "u7", "u6", "u4", "u3", "u2"]);
    for (const bad of ["{", "null", '[{"username":"a"},7]']) {
      localStorage.setItem("mizan.signin.people.t1", bad);
      expect(peopleHere("t1")).toEqual([]);
    }
  });

  it("opens on the username it was handed", () => {
    rememberPerson("t1", staff("sara", "سارة"));
    open(undefined, { handed: { username: "mona", notice: "كلمة السر اتغيّرت." } });
    expect(box("اسم المستخدم أو الإيميل").value).toBe("mona");
    expect(screen.getByRole("status").textContent).toBe("كلمة السر اتغيّرت.");
  });
});

describe("the other looks", () => {
  it.each(["big_name", "card"])("%s asks for the username and keeps no names", async (look) => {
    open(look, { login_config: { login_title: "أهلًا بيكم", support_contact: "كلّم أحمد", show_powered_by: false } });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("متجر النيل");
    expect([screen.queryByText("أهلًا بيكم"), screen.queryByText("كلّم أحمد"), screen.queryByText("يعمل على ميزان")].map(Boolean)).toEqual([true, true, false]);
    fireEvent.change(box("اسم المستخدم أو الإيميل"), { target: { value: "sara" } });
    fireEvent.change(box("كلمة السر"), { target: { value: "p" } });
    enter();
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(peopleHere("t1")).toEqual([]);
  });
});

describe("what it says", () => {
  it.each([
    [0, "تعذر الاتصال بالخادم", "مفيش اتصال. شيّك على النت وجرّب تاني.", "No connection. Check the internet and try again."],
    [429, "محاولات كثيرة جداً. حاول بعد 40 ثانية", "محاولات كتير. استنى 40 ثانية وجرّب تاني.", "Too many tries. Wait 40 seconds and try again."],
    [403, "تم إيقاف مساحة العمل هذه مؤقتًا من إدارة منصة ميزان. تواصل مع الدعم لإعادة تفعيلها.", "المحل متوقّف على ميزان دلوقتي. كلّم صاحب المحل.", "This shop is stopped on Mizan for now. Talk to the shop's owner."],
    [502, "فشل الطلب (502)", "حصلت مشكلة عندنا. جرّب تاني بعد شوية.", "Something went wrong on our side. Try again in a moment."],
  ])("a refusal (%i) in both languages", async (status, message, ar, en) => {
    open("card");
    state.post.mockRejectedValue(new ApiError(status, message));
    enter();
    expect((await screen.findByRole("alert")).textContent).toBe(ar);
    press("English");
    expect(screen.getByRole("alert").textContent).toBe(en);
  });

  it("takes a stopped person's name off on an English page too, where the message is in English", async () => {
    useI18nStore.setState({ locale: "en" });
    rememberPerson("t1", staff("sara", "Sara"));
    open("people");
    press(/Sara/);
    fireEvent.change(box("Password"), { target: { value: "p" } });
    const stopped = "دخولك متوقّف. كلّم صاحب المحل.";
    state.post.mockRejectedValueOnce(new ApiError(403, "Your access was stopped. Talk to the shop's owner.", { detail: stopped }, stopped));
    enter();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Your access was stopped. Talk to the shop's owner."));
    expect(peopleHere("t1")).toEqual([]);
  });

  it.each(["people", "big_name", "card"])("%s is in English on an English page", (look) => {
    useI18nStore.setState({ locale: "en" });
    rememberPerson("t1", staff("sara", "Sara"));
    open(look, { login_config: { company_name_en: "Nile Store" } });
    expect(arabicShown().filter((said) => said !== "العربية")).toEqual([]);
  });
});

describe("the colours", () => {
  it("can always be read, whatever colour the shop chose", () => {
    for (const chosen of [undefined, "red", "#651E2C", "#00A8E8", "#FFFFFF", "#FFE94D", "#777777", "#000000"]) {
      const c = coloursOf(chosen);
      expect(contrast(c.button, c.onButton), `${chosen} button`).toBeGreaterThanOrEqual(4.4);
      expect(contrast(c.link, "#FFFFFF"), `${chosen} link`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c.behind, "#FFFFFF"), `${chosen} behind`).toBeGreaterThanOrEqual(3);
    }
    expect(coloursOf("#FFE94D").behind).toBe("#651E2C");
    for (const c of COLOURS) expect(contrast(c, "#FFFFFF")).toBeGreaterThanOrEqual(4.5);
  });
});
