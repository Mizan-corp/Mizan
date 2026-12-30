// @vitest-environment jsdom
// Sign-up's first step (PLAN E1-08, sf9): a card for every activity on offer, and always one selected.
// A `?sector=` link opened on its activity's card, or on none: an activity with no card
// (?sector=paint) or an unknown id left the step with nothing selected, and still signed up on it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ locale: "ar" as "ar" | "en", answer: null as null | (() => void), fails: false, offered: undefined as string[] | undefined, sizes: {} as Record<string, { id: string; name: string; name_en: string }[]> }));
const OFFERED = ["retail", "pharmacy", "plumbing", "electrical", "tiles", "paint"];

const { BRANDING, sent } = vi.hoisted(() => ({
  sent: vi.fn(async () => { throw new Error("offline"); }),
  BRANDING: {
    themes: [
      { id: "mizan", name: "ميزان", name_en: "Mizan", description: "أزرق فيروزي على أبيض بارد", swatches: ["#0af", "#fff"], fonts: { body: "Cairo", display: "Cairo" } },
      { id: "ruby", name: "ياقوتي", name_en: "Ruby", description: "أحمر ياقوتي دافئ", swatches: ["#a00", "#fff"], fonts: { body: "Cairo", display: "Tajawal" } },
    ],
    full: Object.fromEntries(["mizan", "ruby"].map((id) => [id, { id, name: id, radius: "8px", fonts: { body: "Cairo", display: "Cairo" },
      colors: { light: { primary: "#0af", background: "#fff", foreground: "#111", accent: "#eee", "primary-foreground": "#fff", card: "#fff", border: "#ddd", muted: "#eee", "muted-foreground": "#555" }, dark: {} } }])),
    activities: { retail: { themes: ["ruby"], palettes: ["ruby"] }, pharmacy: { themes: ["ruby"], palettes: ["ruby"], note: "ثقة صحية واضحة" } },
    palettes: [{ id: "ruby", colors: { light: {}, dark: {} }, swatches: ["#a00"] }, { id: "ocean", colors: { light: {}, dark: {} }, swatches: ["#06a"] }],
    families: ["Cairo", "Tajawal"], family_files: {},
  },
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(() => new Promise((resolve, reject) => {
      state.answer = () => (state.fails ? reject(new Error("offline")) : resolve({ ...BRANDING, offered: state.offered, sizes: state.sizes }));
    })),
    post: sent,
  },
}));
vi.mock("@/i18n", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/i18n")>()),
  useTranslation: () => ({ locale: state.locale, dir: state.locale === "ar" ? "rtl" : "ltr", t: (k: string) => k }),
}));

import { startingSector } from "../sectorCards";
import OnboardingWizard from "../OnboardingWizard";

beforeEach(() => {
  Object.assign(state, { locale: "ar", answer: null, fails: false, offered: OFFERED, sizes: {} });
  sessionStorage.clear();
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
    expect(startingSector("retail", [])).toBe(""); // nothing on offer: no card, never a built-in one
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

  const cards = () => screen.queryAllByRole("button", { name: /تجارة، تجزئة|صيدليات|مطاعم|عيادات|عيادة أسنان|محل ملابس/ });
  const next = () => screen.getByRole("button", { name: /التالي/ }) as HTMLButtonElement;

  it.each(["", "?sector=restaurant", "?sector=dental", "?sector=pharmacy"])("%s shows no activity until the server says which are on offer", async (query) => {
    open(query);
    expect(cards()).toEqual([]);
    expect(screen.queryAllByRole("button", { pressed: true })).toEqual([]);
    expect(next().disabled).toBe(true);
    await answered();
    expect(cards().map((c) => c.textContent).join()).not.toMatch(/مطاعم|عيادات|أسنان|ملابس/);
    expect(chosen()).toHaveLength(1);
    expect(next().disabled).toBe(false);
  });

  it.each([["no answer", null], ["an answer without the list", undefined], ["an empty list", []]])("%s: says so, and trying again brings the list", async (_, offered) => {
    if (offered === null) state.fails = true;
    else state.offered = offered;
    open("?sector=paint");
    await answered();
    expect(screen.getByRole("alert").textContent).toContain("ما اتحملتش");
    expect(cards()).toEqual([]);
    expect(next().disabled).toBe(true);
    Object.assign(state, { fails: false, offered: OFFERED });
    fireEvent.click(screen.getByRole("button", { name: "جرّب تاني" }));
    expect(screen.queryByRole("alert")).toBeNull();
    await answered();
    expect(chosen()[0]).toContain("دهانات"); // the link's own activity
    expect(next().disabled).toBe(false);
  });

  it.each([
    ["ar", "صيدلية", "صيدليات"], ["ar", "سوبرماركت", "تجارة، تجزئة"], ["ar", "مواد بناء", "سباكة"], ["ar", "ادوات كهربائيه", "أدوات كهربائية"],
    ["en", "supermarket", "Retail"], ["en", "pharmacy", "Pharmacy"], ["en", "paint", "Paints"],
  ] as const)("finds what it gives as an example (%s: %s)", async (locale, search, name) => {
    state.locale = locale;
    open();
    await answered();
    fireEvent.change(screen.getByPlaceholderText(locale === "ar" ? /ابحث عن نشاطك/ : /^Search/), { target: { value: search } });
    expect(screen.getByRole("button", { name: new RegExp(name) })).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(locale === "ar" ? /ابحث عن نشاطك/ : /^Search/), { target: { value: "xyz" } });
    expect(screen.queryByRole("button", { name: new RegExp(name) })).toBeNull();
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

  it("is in English all the way, from the English sign-up", async () => {
    state.locale = "en";
    open("?sector=pharmacy");
    await answered();
    const arabic = (): string[] => [...(document.body.textContent!.match(/[^\n]{0,20}[\u0600-\u06FF]+[^\n]{0,20}/g) ?? []),
      ...[...document.querySelectorAll("[placeholder],[aria-label],[title],[alt]")].flatMap((el) =>
        ["placeholder", "aria-label", "title", "alt"].map((a) => el.getAttribute(a) ?? "").filter((v) => /[\u0600-\u06FF]/.test(v)))];
    const next = () => fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(arabic()).toEqual([]);
    next();
    fireEvent.change(screen.getByPlaceholderText(/^For example/), { target: { value: "Nour Pharmacy" } });
    expect(arabic()).toEqual([]);
    next();
    expect(arabic()).toEqual([]);
    expect(screen.getAllByRole("button", { name: "Ruby" }).length).toBe(2); // the look, and the palette named like it
    fireEvent.click(screen.getByRole("button", { name: /All looks/ }));
    expect(arabic()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    next();
    expect(arabic()).toEqual([]);
    const step = screen.getByRole("group");
    expect(step.textContent).toContain("nearest expiry");
    expect(step.querySelectorAll("button")).toHaveLength(0); // a list, not switches that do nothing
    fireEvent.click(screen.getByRole("button", { name: /Create my workspace/ }));
    expect(await screen.findByText(/Could not set up the workspace/)).toBeTruthy();
    expect(arabic()).toEqual([]);
  });

  it("says in Arabic what the workspace starts with", async () => {
    open("?sector=paint");
    await answered();
    for (let i = 0; i < 3; i++) {
      if (i === 1) fireEvent.change(screen.getByPlaceholderText(/^مثال/), { target: { value: "دهانات النور" } });
      fireEvent.click(screen.getByRole("button", { name: /التالي/ }));
    }
    const step = screen.getByRole("group");
    for (const item of ["الكاشير", "المخزون", "المشتريات والموردون", "الخزائن والمصروفات"]) expect(step.textContent).toContain(item);
    expect(step.textContent).not.toMatch(/[A-Za-z]|فعّل أو عطّل/);
  });
});

describe("how a new shop starts", () => {
  const toLastStep = (choose?: RegExp) => {
    for (let i = 0; i < 3; i++) {
      if (i === 1) {
        fireEvent.change(screen.getByPlaceholderText(/^مثال/), { target: { value: "مكتبة النور" } });
        expect((screen.getByRole("radio", { name: /ابدأ فاضي/ }) as HTMLInputElement).checked).toBe(true);
        expect(document.body.textContent).toContain("هتبدأ بفرع واحد");
        if (choose) fireEvent.click(screen.getByRole("radio", { name: choose }));
      }
      fireEvent.click(screen.getByRole("button", { name: /التالي/ }));
    }
    fireEvent.click(screen.getByRole("button", { name: /أنشئ مساحة عملي/ }));
  };

  it("empty, unless the owner asks for sample data", async () => {
    sent.mockClear();
    open();
    await answered();
    toLastStep();
    await vi.waitFor(() => expect(sent).toHaveBeenCalledWith("/platform/signup", expect.objectContaining({ demo_data: false })));
  });

  it("with sample data when they pick it", async () => {
    sent.mockClear();
    open();
    await answered();
    toLastStep(/جرّب ببيانات تجريبية/);
    await vi.waitFor(() => expect(sent).toHaveBeenCalledWith("/platform/signup", expect.objectContaining({ demo_data: true })));
  });

  it("in Mizan's own look, whichever activity is clicked", async () => {
    sent.mockClear();
    open();
    await answered();
    fireEvent.click(screen.getByRole("button", { name: /صيدليات/ }));
    fireEvent.click(screen.getByRole("button", { name: /تجارة، تجزئة/ }));
    toLastStep();
    await vi.waitFor(() => expect(sent).toHaveBeenCalledWith("/platform/signup", expect.objectContaining({ sector: "retail", palette: "mizan", colors: undefined })));
  });

  it("in the look they pick, even if they change the activity after", async () => {
    sent.mockClear();
    open();
    await answered();
    const next = () => fireEvent.click(screen.getByRole("button", { name: /التالي/ }));
    next();
    fireEvent.change(screen.getByPlaceholderText(/^مثال/), { target: { value: "مكتبة النور" } });
    next();
    fireEvent.click(screen.getAllByRole("button", { name: /ياقوتي/ })[0]);
    for (let i = 0; i < 2; i++) fireEvent.click(screen.getByRole("button", { name: /السابق|رجوع/ }));
    fireEvent.click(screen.getByRole("button", { name: /صيدليات/ }));
    toLastStep();
    await vi.waitFor(() => expect(sent).toHaveBeenCalledWith("/platform/signup", expect.objectContaining({ sector: "pharmacy", palette: "ruby" })));
  });

  it("asks how they work only where the activity has more than one way, with the first one picked", async () => {
    state.sizes = { pharmacy: [{ id: "one", name: "صيدلية واحدة", name_en: "One pharmacy" }, { id: "chain", name: "سلسلة", name_en: "A chain" }] };
    sent.mockClear();
    open();
    await answered();
    fireEvent.click(screen.getByRole("button", { name: /التالي/ }));
    expect(screen.queryByRole("group", { name: "شغلك شكله إيه؟" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /السابق|رجوع/ }));
    fireEvent.click(screen.getByRole("button", { name: /صيدليات/ }));
    fireEvent.click(screen.getByRole("button", { name: /التالي/ }));
    expect((screen.getByRole("radio", { name: "صيدلية واحدة" }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "سلسلة" }));
    fireEvent.click(screen.getByRole("button", { name: /السابق|رجوع/ }));
    toLastStep();
    await vi.waitFor(() => expect(sent).toHaveBeenCalledWith("/platform/signup", expect.objectContaining({ sector: "pharmacy", size: "chain" })));
  });
});
