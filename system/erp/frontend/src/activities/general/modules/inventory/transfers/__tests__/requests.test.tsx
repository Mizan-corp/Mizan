// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import type { Ask, AskedLine, Branch, Request } from "../api";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: { get, post, put: vi.fn() } }));
import AskPage from "../AskPage";
import RequestPage from "../RequestPage";
import TransfersPage from "../TransfersPage";

const line = (more: Partial<AskedLine> = {}): AskedLine => ({ product_id: "p1", name: "ماوس", name_en: "Mouse", unit: "عدد", asked: "20.000", approved: null, available: "14.000", ...more });
const request = (more: Partial<Request> = {}): Request => ({
  id: "r1", number: "REQ-1", status: "pending", refused: false, from_place: { id: "a", name: "Main" }, to_place: { id: "b", name: "Maadi" }, asked_by: "هدى فتحي", asked_at: "2026-12-28T10:00:00Z", mine: false,
  note: null, answered_by: null, answered_at: null, reason: null, lines: [line()], may: { answer: true, cancel: false, prepare: false }, ...more,
});
const ask = (more: Partial<Ask> = {}, meta: Partial<Ask["metadata"]> = {}): Ask => ({ id: "r1", doc_number: "REQ-1", status: "pending", created_by: "me", created_at: "2026-12-28T10:00:00Z", metadata: { from: "المخزن", to: "المعادي", from_id: "a", to_id: "b", items: [{ product_id: "p1", name: "ماوس", qty: 20 }], ...meta }, ...more });

let places: Branch[], one: Request, asks: Ask[], enough: unknown[];
const work = (...mine: boolean[]) => { places = [{ id: "a", name: "المخزن" }, { id: "b", name: "المعادي" }].map((p, i) => ({ ...p, mine: mine[i], others_receive: true })); };
const grant = (...held: string[]) => useAuth.setState({ user: { id: "me", full_name: "هدى" } as never, can: (p: string) => p.split("|").some((x) => held.includes(x)) });
beforeEach(() => {
  useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar";
  useModulesStore.setState({ activeModules: ["inventory", "operations"] });
  work(false, true); one = request(); asks = []; enough = []; grant("operations");
  get.mockImplementation(async (path: string, params?: Record<string, unknown>) => {
    if (path === "/inventory/transfers/branches" || path === "/stock/warehouses") return places;
    if (path === "/inventory/transfers") return { items: [], total: 0, page: 1, pages: 1, value: null };
    if (path === "/operations/") return { items: asks.filter((a) => a.status === params?.status) };
    if (path === "/operations/stock-requests/r1") return one;
    throw new Error(path);
  });
  post.mockImplementation(async (path: string) => (path.endsWith("/enough") ? enough : {}));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function show(at: string) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter initialEntries={[at]}><Routes>
    <Route path="/inventory/transfers" element={<TransfersPage />} /><Route path="/inventory/transfers/ask" element={<AskPage />} /><Route path="/inventory/transfers/requests/:id" element={<RequestPage />} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
}
const sent = (path: string) => post.mock.calls.find(([p]) => p === path)?.[1];

it("offers no asking, and reads no requests, in a shop that turned requests off", async () => {
  useModulesStore.setState({ activeModules: ["inventory"] });
  show("/inventory/transfers");
  expect(await screen.findByRole("link", { name: "تحويل جديد" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "اطلب بضاعة" })).toBeNull();
  expect(get.mock.calls.some(([path]) => path === "/operations/")).toBe(false);
});

describe("answering a request", () => {
  it("approves less of it, and never more than was asked", async () => {
    show("/inventory/transfers/requests/r1");
    const box = await screen.findByLabelText(/هيتبعت من/), yes = screen.getByRole("button", { name: "وافق" }) as HTMLButtonElement;
    expect((screen.getByRole("button", { name: /^أكتر/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box, { target: { value: "21" } });
    expect(yes.disabled).toBe(true);
    fireEvent.change(box, { target: { value: "0" } });
    expect(yes.disabled).toBe(true); // nothing at all is a refusal
    fireEvent.change(box, { target: { value: "10" } });
    expect(screen.getByText("أقل من المطلوب بـ10")).toBeTruthy();
    fireEvent.click(yes);
    await waitFor(() => expect(sent("/operations/stock-requests/r1/approve")).toEqual({ items: [{ product_id: "p1", qty: "10" }] }));
  });
  it("asks which was meant by «1,500» of what is weighed, before approving it", async () => {
    one = request({ lines: [line({ unit: "كجم", asked: "2000.000", available: "3000.000" })] });
    show("/inventory/transfers/requests/r1");
    const box = await screen.findByLabelText(/هيتبعت من/), yes = screen.getByRole("button", { name: "وافق" }) as HTMLButtonElement;
    fireEvent.change(box, { target: { value: "1,500" } });
    expect(yes.disabled).toBe(true);
    expect((screen.getByRole("button", { name: /^أكتر/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /^1[.]5\D/ }));
    fireEvent.click(yes);
    await waitFor(() => expect(sent("/operations/stock-requests/r1/approve")).toEqual({ items: [{ product_id: "p1", qty: "1.5" }] }));
  });
  it("refuses only with a reason", async () => {
    show("/inventory/transfers/requests/r1");
    fireEvent.click(await screen.findByRole("button", { name: "ارفض" }));
    const no = screen.getByRole("button", { name: "ارفض الطلب" }) as HTMLButtonElement;
    expect(no.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("ليه؟"), { target: { value: "محجوزة" } });
    fireEvent.click(no);
    await waitFor(() => expect(sent("/operations/stock-requests/r1/cancel")).toEqual({ reason: "محجوزة" }));
  });
});

describe("whoever asked", () => {
  it("sees asked beside approved, or the reason and a way to ask again", async () => {
    one = request({ status: "approved", mine: true, answered_by: "أحمد", answered_at: "2026-12-28T11:00:00Z", lines: [line({ approved: "10.000", available: null })], may: { answer: false, cancel: true, prepare: false } });
    show("/inventory/transfers/requests/r1");
    expect(await screen.findByText("اتوافق على")).toBeTruthy();
    expect(document.querySelector("tbody")!.textContent).toMatch(/20.*10/);
    cleanup();
    one = { ...one, status: "cancelled", refused: true, reason: "محجوزة لحد يوم الحد", lines: [line({ available: null })], may: { answer: false, cancel: false, prepare: false } };
    show("/inventory/transfers/requests/r1");
    expect(await screen.findByText(/محجوزة لحد يوم الحد/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "اطلبها تاني" }).getAttribute("href")).toContain("/ask?again=r1");
  });
  it("is told whether there is enough only when the server says, and never a number", async () => {
    show("/inventory/transfers/ask?again=r1");
    await screen.findByLabelText(/^الكمية/);
    await waitFor(() => expect(sent("/operations/stock-requests/enough")).toEqual({ warehouse_id: "a", items: [{ product_id: "p1", qty: "20" }] }));
    expect(document.body.textContent).not.toMatch(/هناك|المتاح|14/);
    cleanup();
    enough = [{ product_id: "p1", enough: false }];
    show("/inventory/transfers/ask?again=r1");
    expect(await screen.findByText("الموجود هناك أقل من كده")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "ابعت الطلب" }));
    await waitFor(() => expect(sent("/operations/stock-request")).toMatchObject({ from_warehouse_id: "a", to_warehouse_id: "b", items: [{ product_id: "p1", qty: "20" }] }));
  });
});

describe("the list", () => {
  it("shows one's requests with a button to ask, and what waits for an approver", async () => {
    asks = [ask(), ask({ id: "r2", doc_number: "REQ-2", status: "cancelled" }, { refused: true, cancelled_at: new Date().toISOString() }), ask({ id: "r3", doc_number: "REQ-3", status: "cancelled" })];
    show("/inventory/transfers");
    expect(await screen.findByText("مستني الموافقة")).toBeTruthy();
    expect(screen.getByText("اترفض")).toBeTruthy();
    expect(screen.queryByText("REQ-3")).toBeNull(); // taken back by himself
    expect(screen.getByRole("link", { name: "اطلب بضاعة" })).toBeTruthy();
    expect(screen.queryByText("محتاج موافقتك")).toBeNull();
  });
  it("keeps asking in the page's menu for who works in every branch", async () => {
    work(true, true); grant("operations", "operations:approve"); asks = [ask({ created_by: "u9" })];
    show("/inventory/transfers");
    expect(await screen.findByText("محتاج موافقتك")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "اطلب بضاعة" })).toBeNull();
    expect(screen.getByRole("button", { name: "أوامر تانية" })).toBeTruthy();
  });
});
