// @vitest-environment jsdom
// The owner's page for one workspace: until when it's paid comes first, and the plans wait for his click until the
// end is near.
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { date } from "@app/lib/format";
import type { Workspace as W } from "@app/lib/data";

const state = vi.hoisted(() => ({ detail: {} as Record<string, unknown> }));

vi.mock("@app/lib/data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/lib/data")>()),
  useWorkspace: () => ({ data: state.detail, isPending: false, isError: false }),
  useMe: () => ({ data: { id: "o1", email_verified: true } }),
  useAction: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useActivityChange: () => ({ data: { change: null } }),
  useDeveloperActivities: () => ({ data: { items: [] } }),
  useWorkspaces: () => ({ data: { offered: ["restaurant"] } }),
  useActivityPreview: (_: string, to: string) => ({ isPending: false, isError: false, data: to ? {
    leaving: [{ id: "healthcare_clinic", name: "العيادة", name_en: "Clinic" }], joining: [], variants_changed: [], own_joining: [], own_leaving: [],
    data: [{ id: "healthcare_clinic", name: "العيادة", name_en: "Clinic", rows: 12, kept_always: false }], theme: null, package: null,
  } : undefined }),
  useStorage: () => ({ data: { used_bytes: 1024 ** 2, limit_bytes: 1024 ** 3, percent: 0, state: "ok", measured_at: "2026-12-20T09:00:00Z", by_module: [{ module: "sales", name: "المبيعات", bytes: 1024 ** 2, rows: 3, kept: false }] } }),
  usePlans: () => ({
    data: {
      online_payment: false, annual_months_charged: 10, all_activities: "كل الأنشطة",
      plans: [["starter", 449], ["pro", 899], ["enterprise", null]].map(([id, m]) => ({ id, price_monthly_egp: m, price_annual_egp: m && +m * 10, features: [], popular: id === "pro" })),
    },
  }),
}));
vi.mock("@app/lib/open", () => ({ useOpenWorkspace: () => ({ open: vi.fn(), opening: null }) }));

import Workspace from "./Workspace";

const inDays = (n: number) => new Date(Date.now() + n * 86_400_000 + 3_600_000).toISOString();
const TOGGLE = "غيّر باقتك أو جدّدها";

function show(w: Partial<W>, query = "", used: object = {}) {
  state.detail = {
    workspace: {
      id: "t1", name: "محل النور", slug: "alnour", sector: "clothing", status: "active", plan: "pro", monthly_price_egp: 899,
      trial_ends_at: null, trial_days_left: null, paid_until: inDays(40), paid_days_left: 41, users_count: 2, deployment_mode: "cloud_saas", licence: null, ...w,
    },
    quotas: { users: { used: 2, max: 10 }, branches: { used: 1, max: 3 }, monthly_sales: { used: 5, max: 5000, notice: null }, ...used },
    installations: [], invoices: [], is_read_only: false,
  };
  render(
    <MemoryRouter initialEntries={[`/workspaces/t1${query}`]}>
      <Routes><Route path="/workspaces/:id" element={<Workspace />} /></Routes>
    </MemoryRouter>,
  );
}

beforeAll(() => { Element.prototype.scrollIntoView = vi.fn(); });
afterEach(cleanup);

describe("the workspace's page", () => {
  it("says first until when it's paid, and keeps the plans behind one button", () => {
    const until = inDays(40);
    show({ paid_until: until });
    expect(screen.getAllByRole("heading", { level: 2 })[0].textContent).toBe(`مدفوع حتى ${date(until)}`);
    expect(screen.getByRole("button", { name: "افتح النظام" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "كيف تدفع" })).toBeNull();
    const toggle = screen.getByRole("button", { name: TOGGLE });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("heading", { name: "كيف تدفع" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "جدّد الاشتراك" }).getAttribute("href")).toContain("wa.me");
  });

  it.each([
    ["in the last week", { paid_until: inDays(3), paid_days_left: 4 }],
    ["after the end", { paid_until: inDays(-2), paid_days_left: -1 }],
    ["on a trial", { plan: "trial", paid_until: null, trial_days_left: 12, trial_ends_at: inDays(12) }],
  ])("shows how to pay by itself %s, before anything else", (_, w) => {
    show(w);
    expect(screen.queryByRole("button", { name: TOGGLE })).toBeNull();
    const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titles.indexOf("كيف تدفع")).toBe(2); // the state, the plans' title, how to pay
    expect(titles.indexOf("الاستخدام")).toBeGreaterThan(2);
  });

  it("opens the plans for a link that names one", () => {
    show({}, "?plan=pro");
    expect(screen.getByRole("heading", { name: "كيف تدفع" })).toBeTruthy();
    expect(screen.getByRole("button", { name: TOGGLE }).getAttribute("aria-expanded")).toBe("true");
  });

  it.each([
    ["all of the plan's branches", "الفروع", { branches: { used: 1, max: 1 } }, false],
    ["most of its users", "المستخدمون", { users: { used: 9, max: 10 } }, false],
    ["more branches than it has", "الفروع", { branches: { used: 2, max: 1 } }, true],
    ["sales near the month's limit", "فواتير البيع المؤكدة هذا الشهر", { monthly_sales: { used: 4100, max: 5000, notice: "near" } }, true],
  ])("a usage bar with %s", (_, name, used, warns) => {
    show({}, "", used);
    const bar = screen.getByRole("meter", { name }).firstElementChild!.className;
    expect([bar.includes("bg-warn"), bar.includes("bg-bad")]).toEqual([warns, false]);
  });

  it.each([[84, "near", "اقتربت من حد"], [100, "reached", "وصلت إلى حد"], [112, "reached", "تجاوزت حد"]])("says where %i of 100 sales stands", (used, notice, said) => {
    show({}, "", { monthly_sales: { used, max: 100, notice } });
    expect(screen.getByRole("status").textContent).toContain(`${said} فواتير الباقة هذا الشهر. البيع مستمر`);
  });

  it("says before the address is saved that a till with unsent sales is opened once at the old one", () => {
    show({});
    const address = screen.getByDisplayValue("alnour");
    expect(screen.queryByText(/افتحه على الرابط القديم/)).toBeNull();
    fireEvent.change(address, { target: { value: "alnour-new" } });
    expect(screen.getByText(/مبيعات تمت بدون إنترنت ولم تُرسل بعد، افتحه على الرابط القديم مرة واحدة/)).toBeTruthy();
  });

  it("keeps the settings and the storage's detail closed", () => {
    show({});
    const settings = screen.getByRole("heading", { name: "إعدادات مساحة العمل" }).closest("details")!;
    expect(settings.open).toBe(false);
    expect(settings.textContent).toContain("استوديو التخطيط");
    expect(screen.getByText("ما الذي يشغل المساحة").closest("details")!.open).toBe(false);
  });

  it("keeps what the old activity recorded unless the owner asks to delete it, and says no date", () => {
    show({});
    fireEvent.click(screen.getByRole("button", { name: "تغيير النشاط" }));
    fireEvent.change(screen.getByLabelText("النشاط الجديد"), { target: { value: "restaurant" } });
    const [keep, remove] = screen.getAllByRole<HTMLInputElement>("radio");
    expect([keep.closest("label")!.textContent, keep.checked]).toEqual(["خلّيها محفوظة ومخفية، وترجع لو رجّعت النشاط", true]);
    expect([remove.closest("label")!.textContent, remove.checked]).toEqual(["امسحها دلوقتي بعد ما ناخد نسخة", false]);
  });
});
