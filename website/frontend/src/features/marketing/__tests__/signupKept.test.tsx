// @vitest-environment jsdom
// Sign-up (28 Dec 2026): a taken username was found out at the last step, said below a phone's screen, and going back
// for it lost the shop's name and the choice of sample data.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api }));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), error: vi.fn(), success: vi.fn() } }));
vi.mock("@app/analytics", () => ({ track: vi.fn(), trackPageView: vi.fn(), trackContactClicks: vi.fn() }));
vi.mock("@app/analytics/consent", () => ({ useConsentBanner: () => ({ open: false, consent: null }), setConsent: vi.fn(), startAnalyticsConsent: vi.fn() }));

import { ApiError } from "@/lib/api";
import OnboardingWizard from "../OnboardingWizard";
import { asksForDevices, sectorMatches } from "../sectorCards";
import SignupPage from "../SignupPage";

configure({ asyncUtilTimeout: 15_000 }); // a busy machine draws slowly

const taken = new Set<string>();
beforeEach(() => {
  sessionStorage.clear();
  taken.clear();
  api.get.mockImplementation(async (path: string, q?: { username: string }) => (path.endsWith("/username") ? { free: !taken.has(q!.username) }
    : { themes: [], full: {}, activities: {}, families: [], family_files: {}, offered: ["retail", "pharmacy"] }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const open = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/signup"]}><Routes>
  <Route path="/signup" element={<SignupPage />} /><Route path="/onboarding" element={<OnboardingWizard />} /></Routes></MemoryRouter></QueryClientProvider>);
const box = (id: string) => document.querySelector<HTMLInputElement>(`#reg-${id}`)!;
const type = (id: string, value: string) => fireEvent.change(box(id), { target: { value } });
function fill() {
  for (const [id, v] of [["fullname", "أحمد"], ["username", "ahmed"], ["email", "a@example.com"], ["phone", "01001234567"], ["password", "Pass12345!"]]) type(id, v);
}
const next = () => fireEvent.click(screen.getByRole("button", { name: /متابعة/ }));
const button = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));

it("says a username is taken as soon as its box is left, and doesn't go on with it", async () => {
  taken.add("ahmed");
  open();
  fill();
  fireEvent.blur(box("username"));
  expect((await screen.findByRole("alert")).textContent).toBe("اسم المستخدم محجوز. اختر اسمًا آخر.");
  next();
  await waitFor(() => expect(document.activeElement).toBe(box("username")));
  type("username", "ahmed2");
  expect(screen.queryByRole("alert")).toBeNull();
  next();
  expect(await screen.findByText(/نوع وطبيعة نشاطك/)).toBeTruthy();
});

it("says what is wrong under its own box, and goes on when the check gets no answer", async () => {
  api.get.mockImplementationOnce(async () => { throw new Error("offline"); });
  open();
  fill();
  type("phone", "abc");
  next();
  expect((await screen.findByRole("alert")).id).toBe("reg-phone-wrong");
  expect(document.activeElement).toBe(box("phone"));
});

it.each([["username", true], ["email", false]] as const)("a %s taken meanwhile leads back to its box, and nothing typed is lost", async (which, name) => {
  api.post.mockRejectedValueOnce(new ApiError(409, "محجوز"));
  open();
  fill();
  next();
  fireEvent.click(await screen.findByRole("button", { name: /صيدليات/ }));
  button(/التالي/);
  fireEvent.change(screen.getByPlaceholderText(/مجمع الوادي/), { target: { value: "صيدلية النور" } });
  fireEvent.click(screen.getAllByRole("radio")[1]);
  button(/التالي/);
  button(/التالي/);
  if (name) taken.add("ahmed");
  button(/أنشئ مساحة عملي/);
  await waitFor(() => expect(document.activeElement).toBe(box(which)));
  expect(screen.getByRole("alert").id).toBe(`reg-${which}-wrong`);
  expect([box("fullname").value, box("email").value, box("password").value]).toEqual(["أحمد", "a@example.com", "Pass12345!"]);

  type(which, which === "email" ? "b@example.com" : "ahmed2");
  api.post.mockResolvedValueOnce(new Promise(() => {}));
  next();
  const create = await screen.findByRole<HTMLButtonElement>("button", { name: /أنشئ مساحة عملي/ });
  await waitFor(() => expect(create.disabled).toBe(false)); // it waits for the activities
  fireEvent.click(create);
  await waitFor(() => expect(api.post).toHaveBeenLastCalledWith("/platform/signup",
    expect.objectContaining({ company_name: "صيدلية النور", sector: "pharmacy", demo_data: true })));
});

it("finds the activity of a computer, mobile or repair shop", () => {
  for (const word of ["كمبيوتر", "موبايل", "صيانة", "تصليح موبايلات", "laptop"]) {
    expect(sectorMatches("retail", [], word), word).toBe(true);
    expect(asksForDevices(word), word).toBe(true);
  }
  expect(sectorMatches("pharmacy", [], "موبايل")).toBe(false);
  for (const word of ["", "صيدلية", "بقالة"]) expect(asksForDevices(word), word).toBe(false);
});
