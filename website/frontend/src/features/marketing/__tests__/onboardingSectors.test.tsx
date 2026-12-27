// @vitest-environment jsdom
// Sign-up's first step (PLAN E1-08, sf9): a card for every activity on offer, and always one selected.
// A `?sector=` link opened on its activity's card, or on none: an activity with no card
// (?sector=paint) or an unknown id left the step with nothing selected, and still signed up on it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ locale: "ar" as "ar" | "en", answer: null as null | (() => void), fails: false }));
const OFFERED = ["retail", "pharmacy", "healthcare", "plumbing", "electrical", "tiles", "paint"];

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(() => new Promise((resolve, reject) => {
      state.answer = () => (state.fails ? reject(new Error("offline")) : resolve({ themes: [], full: {}, activities: {}, offered: OFFERED }));
    })),
    post: vi.fn(async () => ({})),
  },
}));
vi.mock("@/i18n", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/i18n")>()),
  useTranslation: () => ({ locale: state.locale, dir: state.locale === "ar" ? "rtl" : "ltr", t: (k: string) => k }),
}));

import { startingSector } from "../sectorCards";
import OnboardingWizard from "../OnboardingWizard";

beforeEach(() => {
  Object.assign(state, { locale: "ar", answer: null, fails: false });
  sessionStorage.setItem("mizan.owner", JSON.stringify({ full_name: "x", username: "x", password: "x", email: "x@example.com", phone: "0100" }));
});
afterEach(cleanup);

function open(query = "") {
  render(<MemoryRouter initialEntries={[`/onboarding${query}`]}><OnboardingWizard /></MemoryRouter>);
}
const answered = () => act(async () => { state.answer?.(); });
const chosen = () => screen.getAllByRole("button", { pressed: true }).map((b) => b.textContent ?? "");

describe("the activity a link starts on", () => {
  it("is the one it names when it is on offer, else retail", () => {
    expect(startingSector("paint", OFFERED)).toBe("paint");
    expect(startingSector("restaurant", OFFERED)).toBe("retail"); // not offered yet
    expect(startingSector("nonsense", OFFERED)).toBe("retail");
    expect(startingSector("", OFFERED)).toBe("retail");
    expect(startingSector(null, OFFERED)).toBe("retail");
    expect(startingSector("constructor", undefined)).toBe("retail");
    expect(startingSector("nonsense", undefined)).toBe("retail"); // before the server says what is offered
    expect(startingSector("retail", ["pharmacy"])).toBe("pharmacy");
    expect(startingSector("paint", ["some_new_one", "pharmacy"])).toBe("pharmacy"); // one with a card
  });
});

describe("the activity step", () => {
  it.each([
    ["?sector=paint", "دهانات"], ["?sector=tiles", "سيراميك وبلاط"], ["?sector=electrical", "أدوات كهربائية"],
    ["?sector=pharmacy", "صيدليات"], ["", "تجارة، تجزئة"], ["?sector=nonsense", "تجارة، تجزئة"], ["?sector=restaurant", "تجارة، تجزئة"],
  ])("%s opens with one card selected", async (query, name) => {
    open(query);
    await answered();
    expect(chosen()).toHaveLength(1);
    expect(chosen()[0]).toContain(name);
  });

  it("has one selected while the list is on its way, and when it never comes", async () => {
    state.fails = true;
    open("?sector=nonsense");
    expect(chosen()).toHaveLength(1);
    await answered();
    expect(chosen()).toHaveLength(1);
  });

  it("keeps a card picked before the list came", async () => {
    open("?sector=restaurant");
    fireEvent.click(screen.getByRole("button", { name: /صيدليات/ }));
    await answered();
    expect(chosen()[0]).toContain("صيدليات");
  });

  it("offers each building trade on its own, with no English in the Arabic step", async () => {
    open();
    await answered();
    for (const name of ["سباكة ومواد بناء", "أدوات كهربائية", "سيراميك وبلاط", "دهانات"]) {
      expect(screen.getByRole("button", { name: new RegExp(name) })).toBeTruthy();
    }
    const step = screen.getByRole("group");
    expect(step.textContent).not.toMatch(/[A-Za-z]/);
  });

  it("is in English on the English site", async () => {
    state.locale = "en";
    open("?sector=paint");
    await answered();
    expect(chosen()[0]).toContain("Paints");
    expect(screen.getByRole("group").textContent).not.toMatch(/[\u0600-\u06FF]/);
    expect(screen.getByRole("button", { name: /Next/ })).toBeTruthy();
  });
});
