// @vitest-environment jsdom
// Settings › Stages (ERP-GAPS G3): the activity's stages listed in order, renaming one (only the
// names that changed are sent), hiding one that isn't required, and a required one can't be hidden.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: state.get, put: state.put, del: state.del } }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import StagesSettings, { type Stage } from "./StagesSettings";

function stage(id: string, name: string, over: Partial<Stage> = {}): Stage {
  const base = { id, name, name_en: null, kind: "active" as const, public: 1, notify: false, required: false, hidden: false, changed: false };
  return { ...base, declared: { name, name_en: null, public: 1 }, ...over };
}

const ORDERS = {
  record: "website_order", label: "طلبات الموقع", label_en: "Website orders", steps: [{ name: "جديد", name_en: "New" }, { name: "مؤكد", name_en: null }],
  stages: [
    stage("pending", "جديد", { kind: "open", required: true, name_en: "New" }),
    stage("confirmed", "مؤكد", { required: true }),
    stage("preparing", "بيتحضّر", { public: null }),
    stage("cancelled", "ملغي", { kind: "cancelled", required: true }),
  ],
};
const TICKETS = { record: "repair_ticket", label: "تذاكر الصيانة", label_en: "Repair tickets", steps: [], stages: [stage("received", "اتسلّم", { required: true })] };

function show(records: object[], path = "") {
  state.get.mockResolvedValue({ records });
  state.put.mockResolvedValue({});
  state.del.mockResolvedValue(undefined);
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ToastProvider><StagesSettings path={path} /></ToastProvider></MemoryRouter>
    </QueryClientProvider>,
  );
}
const open = async (name: RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); return within(await screen.findByRole("dialog")); };

afterEach(() => { cleanup(); vi.resetAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("StagesSettings", () => {
  it("lists them in order with who sees each, and what customers read", async () => {
    show([ORDERS]);
    const rows = await screen.findAllByRole("button");
    expect(rows.map((r) => r.textContent)).toEqual(["1جديدالعميل بيشوفها", "2مؤكدالعميل بيشوفها", "3بيتحضّرللفريق بس", "×ملغيالعميل بيشوفها"]);
    expect(within(screen.getByRole("region", { name: "اللي العميل بيشوفه" })).getAllByRole("listitem").map((s) => s.textContent)).toEqual(["1جديد", "2مؤكد"]);
    expect(screen.queryByRole("navigation")).toBeNull(); // one kind of record needs no choosing
  });

  it("says what customers read when the activity words a stage for them, and that a new name is for them too", async () => {
    show([{ ...TICKETS, stages: [...TICKETS.stages, stage("quote_sent", "مستني موافقة العميل", { kind: "waiting", customer_name: "بانتظار موافقتك على التكلفة" })] }]);
    expect((await screen.findAllByRole("button")).map((r) => r.textContent)).toEqual(["1اتسلّمالعميل بيشوفها", "2مستني موافقة العميلالعميل بيقراها: «بانتظار موافقتك على التكلفة»"]);
    expect((await open(/مستني موافقة/)).getByText(/هيقرا الاسم الجديد/)).toBeTruthy();
  });

  it("opens the record its address names, each with an address of its own", async () => {
    show([TICKETS, ORDERS], "website_order");
    const tabs = await screen.findByRole("navigation", { name: "السجلات" });
    expect(within(tabs).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href"), a.getAttribute("aria-current")])).toEqual([
      ["تذاكر الصيانة", "/settings/stages/repair_ticket", null], ["طلبات الموقع", "/settings/stages/website_order", "page"]]);
    expect(screen.getByRole("button", { name: /مؤكد/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /اتسلّم/ })).toBeNull();
  });

  it("renames «مؤكد», which can't be hidden", async () => {
    show([ORDERS]);
    const form = await open(/مؤكد/);
    expect(form.queryByRole("button", { name: "اخفيها" })).toBeNull();
    expect(form.getByText("مرحلة أساسية، فماينفعش تتخفي.")).toBeTruthy();
    fireEvent.change(form.getByLabelText("اسمها"), { target: { value: " " } });
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect(form.getByRole("alert").textContent).toBe("اكتب اسم المرحلة.");
    expect(state.put).not.toHaveBeenCalled();
    fireEvent.change(form.getByLabelText("اسمها"), { target: { value: "اتأكد" } });
    fireEvent.change(form.getByLabelText("بالإنجليزي"), { target: { value: "Accepted" } });
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/stages/website_order/confirmed", { name: "اتأكد", name_en: "Accepted", hidden: false, customer_sees: null }));
  });

  it("hides one that isn't required, and shows it to customers", async () => {
    show([ORDERS]);
    fireEvent.click((await open(/بيتحضّر/)).getByRole("button", { name: "اخفيها" }));
    // `public: 1` is the activity's, `null` what the shop chose.
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/settings/stages/website_order/preparing", { name: "", name_en: "", hidden: true, customer_sees: false }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const form = await open(/بيتحضّر/);
    fireEvent.click(form.getByRole("checkbox", { name: /العميل يشوفها/ }));
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(state.put).toHaveBeenLastCalledWith("/settings/stages/website_order/preparing", { name: "", name_en: "", hidden: false, customer_sees: null }));
  });

  it("always shows a closed stage to customers: no way to keep «ملغي» from them", async () => {
    show([ORDERS]);
    const form = await open(/ملغي/), sees = form.getByRole("checkbox", { name: /العميل يشوفها/ }) as HTMLInputElement;
    expect([sees.checked, sees.disabled]).toEqual([true, true]);
    expect(form.getByText(/العميل بيشوفها دايمًا/)).toBeTruthy();
  });

  it("says what a changed one was called, and puts it back", async () => {
    show([{ ...ORDERS, stages: [stage("confirmed", "اتأكد", { required: true, changed: true, declared: { name: "مؤكد", name_en: null, public: 1 } })] }]);
    const form = await open(/اتأكد/);
    expect(form.getByText("اسمها الأصلي «مؤكد»")).toBeTruthy();
    fireEvent.click(form.getByRole("button", { name: "رجّعها زي ما كانت مع نشاطك" }));
    await waitFor(() => expect(state.del).toHaveBeenCalledWith("/settings/stages/website_order/confirmed"));
  });

  it("stays open and says why when it isn't saved", async () => {
    show([ORDERS]);
    state.put.mockRejectedValue(new Error("مرحلة غير معروفة"));
    const form = await open(/مؤكد/);
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect((await form.findByRole("alert")).textContent).toBe("مرحلة غير معروفة");
  });

  it("is in English, by each stage's English name when it has one", async () => {
    useI18nStore.setState({ locale: "en" });
    show([ORDERS]);
    expect((await screen.findByRole("button", { name: /New/ })).textContent).toBe("1NewCustomers see it");
    expect(screen.getByRole("button", { name: /بيتحضّر/ }).textContent).toContain("Team only");
  });

  it("says so when the activity has none", async () => {
    show([]);
    expect(await screen.findByText("مفيش مراحل في نشاطك.")).toBeTruthy();
  });
});
