// @vitest-environment jsdom
// The sample-data bar and its dialog: what they say is what the server counted, only people who manage
// the settings get the button, and an answer that has gone stale is never confirmed.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import type { SampleData, SamplePlan } from "@app/lib/samples";
import { SampleDataBar } from "./SampleData";
import { SampleTag } from "./SampleTag";
import { sampleCount, sampleList } from "./sampleCounts";

const get = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: { get, post } }));
vi.mock("@/stores/auth", () => {
  const auth = { user: { id: "u1" }, tenant: { id: "t1" } };
  return { useAuth: Object.assign((sel?: (s: typeof auth) => unknown) => (sel ? sel(auth) : auth), { getState: () => auth }) };
});
vi.mock("@app/lib/connection", () => ({ REMEMBERED: {}, remembered: (path: string) => get(path) }));

const DATA: SampleData = { any: true, counts: { products: 60, customers: 12, sales: 105 }, records: {}, can_remove: true };
const PLAN: SamplePlan = {
  remove: { sales: 105, products: 59, customers: 12, suppliers: 6 }, keep: { products: 1 }, token: "first",
  notes: { finance: { cash: "120.00" }, sales: { sales: 1, products: 1 } }, empty: false, blocked: null, blocked_en: null,
};
let data: SampleData;
let plans: SamplePlan[];

beforeEach(() => {
  data = DATA;
  plans = [PLAN];
  get.mockImplementation(async (path: string) => (path.endsWith("/plan") ? (plans.length > 1 ? plans.shift() : plans[0]) : data));
  post.mockResolvedValue({ removed: {}, kept: {} });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.getState().setLocale("ar"); });

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><SampleDataBar /></ToastProvider></QueryClientProvider>);
}
async function open(button = "امسح البيانات التجريبية") {
  fireEvent.click(await screen.findByRole("button", { name: button }));
  const dialog = await screen.findByRole("alertdialog");
  const confirm = () => within(dialog).getByRole("button", { name: button }) as HTMLButtonElement;
  await waitFor(() => expect(confirm().disabled).toBe(false));
  return { dialog, confirm };
}

describe("the sample-data bar", () => {
  it("says how much is not real, with the button for whoever manages the settings", async () => {
    show();
    const bar = await screen.findByRole("region", { name: "بتتفرج على بيانات تجريبية." });
    expect(bar.textContent).toContain("105 فواتير و60 صنف و12 عميل هنا مش حقيقيين.");
    expect(within(bar).getByRole("button", { name: "امسح البيانات التجريبية" })).toBeTruthy();
  });

  it("shows without the button to everyone else", async () => {
    data = { ...DATA, can_remove: false };
    show();
    expect((await screen.findByRole("region")).textContent).toContain("105 فواتير");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("tags only what says it is a sample", () => {
    render(<><SampleTag show={undefined} /><SampleTag show={false} /></>);
    expect(screen.queryByText("تجريبي")).toBeNull();
    render(<SampleTag show />);
    expect(screen.getByText("تجريبي")).toBeTruthy();
  });

  it("is not there once there is no sample data", async () => {
    data = { ...DATA, any: false, counts: {} };
    show();
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByRole("region")).toBeNull();
  });
});

describe("removing it", () => {
  it("says what goes, what stays and what the safe will hold, and confirms exactly that", async () => {
    show();
    const { dialog, confirm } = await open();
    expect(dialog.textContent).toContain("هيتمسح: 105 فواتير و59 صنف و12 عميل و6 موردين.");
    expect(dialog.textContent).toContain("عندك هنا: فاتورة واحدة بتاعتك، وفيها صنف واحد من الأصناف التجريبية.");
    expect(dialog.textContent).toContain("هيفضل من التجريبي: صنف واحد.");
    expect(dialog.textContent).toMatch(/رصيد الخزنة بعد المسح: .*120/);
    fireEvent.click(confirm());
    await waitFor(() => expect(post).toHaveBeenCalledWith("/platform/wipe-demo", { token: "first" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.getByRole("status").textContent).toContain("اتمسحت البيانات التجريبية");
  });

  it("puts the focus on Cancel, so Enter never removes anything", async () => {
    show();
    const { dialog } = await open();
    await waitFor(() => expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "إلغاء" })));
  });

  it("shows the new numbers when something changed meanwhile, and asks again", async () => {
    plans = [PLAN, { ...PLAN, remove: { ...PLAN.remove, sales: 104 }, token: "second" }];
    post.mockRejectedValueOnce(new ApiError(409, "changed"));
    show();
    const { dialog, confirm } = await open();
    fireEvent.click(confirm());
    await waitFor(() => expect(dialog.textContent).toContain("104 فواتير"));
    expect(within(dialog).getByRole("alert").textContent).toContain("البيانات اتغيرت");
    await waitFor(() => expect(confirm().disabled).toBe(false));
    fireEvent.click(confirm());
    await waitFor(() => expect(post).toHaveBeenLastCalledWith("/platform/wipe-demo", { token: "second" }));
  });

  it("never says nothing changed when the answer was lost: it looks, and tries again or finds it done", async () => {
    plans = [PLAN, PLAN, { ...PLAN, remove: {}, keep: {}, notes: {}, empty: true, token: "none" }];
    post.mockRejectedValue(new ApiError(0, "no connection"));
    show();
    const { dialog, confirm } = await open();
    fireEvent.click(confirm());
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toContain("الاتصال اتقطع"));
    expect(dialog.textContent).not.toContain("مفيش حاجة اتغيرت");
    await waitFor(() => expect(confirm().disabled).toBe(false));
    fireEvent.click(confirm());
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.getByRole("status").textContent).toContain("اتمسحت البيانات التجريبية");
  });

  it("says nothing changed only when the server answered that it failed", async () => {
    post.mockRejectedValueOnce(new ApiError(500, "failed"));
    show();
    const { dialog, confirm } = await open();
    fireEvent.click(confirm());
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toContain("مفيش حاجة اتغيرت"));
  });

  it("gives the reason, and no button, when it can't be done now", async () => {
    plans = [{ ...PLAN, blocked: "الشهر الحالي مقفول", blocked_en: "This month is closed" }];
    show();
    fireEvent.click(await screen.findByRole("button", { name: "امسح البيانات التجريبية" }));
    const dialog = await screen.findByRole("alertdialog");
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe("الشهر الحالي مقفول"));
    expect(within(dialog).queryByRole("button", { name: "امسح البيانات التجريبية" })).toBeNull();
  });

  it("reads in English with no Arabic left", async () => {
    useI18nStore.getState().setLocale("en");
    show();
    const { dialog } = await open("Remove the sample data");
    expect(screen.getByRole("region", { hidden: true }).textContent).toContain("105 sales, 60 products and 12 customers here aren't real.");
    expect(dialog.textContent).toContain("Removed: 105 sales, 59 products, 12 customers and 6 suppliers.");
    expect(dialog.textContent).not.toMatch(/[\u0600-\u06FF]/);
  });
});

describe("the counts", () => {
  it("counts in Arabic the way it is said", () => {
    expect([1, 2, 3, 10, 11, 103, 111].map((n) => sampleCount("ar", "sales", n)))
      .toEqual(["فاتورة واحدة", "فاتورتين", "3 فواتير", "10 فواتير", "11 فاتورة", "103 فواتير", "111 فاتورة"]);
    expect(sampleList("ar", { products: 0, warehouses: 1 })).toBe("فرع واحد");
    expect(sampleList("en", {})).toBe("");
  });
});
