// @vitest-environment jsdom
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuth } from "@/stores/auth";
import { useConnection } from "@app/lib/connection";
import type { Line, Phone, Review } from "../api";

configure({ asyncUtilTimeout: 5000 }); // a busy machine needs longer than 1 s
const net = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: net }));
import CountPage from "../CountPage";
import { phoneId, phoneKind } from "../phone";
import { type Pending, useQueue } from "../queue";
import ReviewPage from "../ReviewPage";

const NOW = new Date().toISOString();
const phone = (more: Partial<Phone> = {}): Phone => ({ user_id: "mona", full_name: "منى", device_id: "d2", kind: "android", opened_at: NOW, last_seen_at: NOW, last_entry_at: null, waiting: 0, ...more });
const line = (more: Partial<Line> = {}): Line => ({
  product_id: "p1", name: "ماوس", name_en: null, unit: "عدد", shelf_number: null, status: "first", ask: null, first: true, counted: "10", expected: null, difference: null, to_opening: "0", on_hand: "10",
  unit_cost: "50", value: "500", needs_price: false, needs_cost: false, sold_soon_after: false, by_person: { ahmed: "10" }, parts: [], coming: [], last_at: NOW, ...more,
});
const review = (more: Partial<Review> = {}): Review => ({
  id: "s1", number: 1, status: "open", version: "v", first_time: true, people: [], not_counted: 0, late: 0, left: [], lines: [line()], phones_known: true, phones: [], late_lines: [], closed_by_name: null, closed_at: null,
  totals: { first: { products: 1, value: "500" }, short: { products: 0, value: "0" }, over: { products: 0, value: "0" }, same: 0, left_out: 0 }, ...more,
});
const stocktake = { id: "s1", number: 1, warehouse_id: "w", warehouse_name: "الفرع", scope: "all", shelf: null, category_id: null, category_name: null, category_name_en: null, show_recorded: false, status: "open", started_at: NOW, closed_at: null, closed_by_name: null, counted_by: [], products: 0, net: null, late: 0, people: [] };
const product = { id: "p1", name: "ماوس", name_en: null, code: null, barcode: null, barcodes: [], unit: "عدد", shelf_number: null, round: 0, planned: true, counted: { ahmed: "10" }, elsewhere: { ahmed: "10" }, last_at: NOW, recorded: null };
const held = (more: Partial<Pending> = {}): Pending => ({ id: "e1", stocktake_id: "s1", user_id: "mona", user_name: "منى", product_id: "p1", op: "add", qty: "7", round: 0, counted_at: NOW, ...more });

function show(page: React.ReactNode, { r = review(), phones = [] as Phone[] } = {}) {
  net.get.mockImplementation(async (path: string) => (path.endsWith("/review") ? r : path.endsWith("/products") ? { shows_recorded: false, products: [product] } : { ...stocktake, phones }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/s/s1"]}><Routes><Route path="/s/:id" element={page} /></Routes></MemoryRouter></QueryClientProvider>);
}
const sent = (part: string) => net.post.mock.calls.filter(([path]) => String(path).endsWith(part)).map(([, body]) => body);

beforeEach(() => {
  useAuth.setState({ user: { id: "ahmed", full_name: "أحمد" } as never });
  useQueue.setState({ entries: [], loaded: true, error: null });
  net.post.mockReset().mockImplementation(async (path: string) => (path.endsWith("/approve") ? review({ status: "approved" }) : { saved: [], refused: [], products: [], late: false }));
  window.scrollTo = vi.fn();
  net.put.mockReset().mockResolvedValue(review());
});
afterEach(cleanup);

describe("while a phone hasn't finished", () => {
  it("the review names it, and approving without it takes a tick", async () => {
    show(<ReviewPage />, { r: review({ phones: [phone({ waiting: 3 }), phone({ user_id: "ahmed", full_name: "أحمد", device_id: "d3", kind: "iphone" })] }) });
    expect(await screen.findByText("أجهزة لسه ما خلّصتش عد")).toBeTruthy();
    expect(screen.getByText(/منى.* \(موبايل أندرويد\)/)).toBeTruthy();
    expect(screen.getByText(/أحمد.* \(آيفون\)/)).toBeTruthy(); // his own second phone too
    expect(document.body.textContent).toContain("عليه 3 ما اتبعتش");
    fireEvent.click(screen.getAllByRole("button", { name: /ده اللي عندي/ })[0]);
    const yes = await screen.findByRole("button", { name: "أيوه، اعتمد" });
    expect((yes as HTMLButtonElement).disabled).toBe(true);
    const box = within(screen.getByRole("dialog"));
    expect(box.getByText(/^.?منى.? \(موبايل أندرويد\)$/)).toBeTruthy(); // one to a line
    expect(box.getByText(/^.?أحمد.? \(آيفون\)$/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /هوافق من غير اللي عليهم/ }));
    fireEvent.click(yes);
    await waitFor(() => expect(sent("/approve")).toEqual([{ version: "v", device_id: phoneId(), without_phones: true }]));
  });

  it("«none left» goes to zero only for the product he says it of again", async () => {
    show(<ReviewPage />, { r: review({ phones: [phone()], lines: [line(), line({ product_id: "p2", name: "كيبورد", status: "look", ask: "none_left_phones_out", first: false, counted: "0", expected: "7", difference: "-7", by_person: {} })] }) });
    expect(await screen.findByText("قلت مفيش منهم، وفيه جهاز لسه ما خلّصش")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "فعلاً مفيش" }));
    await waitFor(() => expect(net.put.mock.calls[0][1]).toEqual({ items: [{ product_id: "p2", decision: "gone" }] }));
  });

  it("one from before phones were known says it can't tell, and takes a tick too", async () => {
    show(<ReviewPage />, { r: review({ phones_known: false }) });
    expect(await screen.findByText("مش معروف لو فيه جهاز لسه ما خلّصش")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /ده اللي عندي/ })[0]);
    const yes = await screen.findByRole("button", { name: "أيوه، اعتمد" });
    expect((yes as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /هوافق من غير أي عدّ لسه ما وصلش/ }));
    fireEvent.click(yes);
    await waitFor(() => expect(sent("/approve")).toMatchObject([{ without_phones: true }]));
  });

  it("the confirm box has no line of zero", async () => {
    show(<ReviewPage />, { r: review({ first_time: false, left: [{ product_id: "p3", name: "شاشة", name_en: null, unit: "عدد", shelf_number: null, recorded: "4", none_left: false }] }) });
    fireEvent.click((await screen.findAllByRole("button", { name: /اعتمد الجرد/ }))[0]);
    const said = (await screen.findByRole("dialog")).textContent;
    expect(said).toContain("رصيد أول المدة");
    expect(said).not.toContain("رصيد 0");
  });

  it("nothing is asked when every phone is in", async () => {
    show(<ReviewPage />);
    fireEvent.click((await screen.findAllByRole("button", { name: /ده اللي عندي/ }))[0]);
    expect((await screen.findByRole("button", { name: "أيوه، اعتمد" }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});

it("the record names what came after the approval, and the phones it was approved without", async () => {
  show(<ReviewPage />, { r: review({ status: "approved", people: [{ user_id: "mona", full_name: "منى", last_entry_at: NOW, done_at: null }], phones: [phone()], late: 1,
    late_lines: [{ product_id: "p1", name: "ماوس", name_en: null, unit: "عدد", shelf_number: null, approved: "10", counted: "15", by_person: { mona: "5" }, last_at: NOW,
      entries: 1, balance: "10", would_be: "15", blocked: null, decision: null, decided_by: null, decided_at: null, difference: null }] }) });
  expect(await screen.findByText("وصل بعد ما الجرد اتقفل")).toBeTruthy();
  expect(document.body.textContent).toMatch(/كان معدود 10 · .*منى.* عدّ 5/);
  expect(screen.getByText("اتعتمد من غير اللي على")).toBeTruthy();
});

describe("the counting screen", () => {
  it("says whose counts a shared phone still holds, and never «saved»", async () => {
    useQueue.setState({ entries: [held(), held({ id: "e2" })] });
    show(<CountPage />);
    expect(await screen.findByText(/على الجهاز ده عدّ لسه ما اتبعتش: .*منى.* \(2\)/)).toBeTruthy();
    expect(screen.queryByText("محفوظ")).toBeNull();
    expect(screen.getByText("2 على الجهاز")).toBeTruthy();
    expect(sent("/entries")).toEqual([]);
    await waitFor(() => expect(sent("/here")[0]).toMatchObject({ device_id: phoneId(), opened: true, waiting: 0, others: [{ user_id: "mona", waiting: 2 }] }));
  });

  it("says when the same account counts on another phone, and not for this one", async () => {
    show(<CountPage />, { phones: [phone({ user_id: "ahmed", device_id: "d9", kind: "iphone" }), phone({ user_id: "ahmed", device_id: phoneId() }), phone()] });
    expect(await screen.findByText(/الحساب ده مفتوح على جهاز تاني في نفس الجرد: آيفون\./)).toBeTruthy();
  });

  it("sends a typed number with what the other phones showed", async () => {
    show(<CountPage />);
    const box = await screen.findByLabelText("امسح أو اكتب الباركود أو الاسم");
    fireEvent.change(box, { target: { value: "ماوس" } }); fireEvent.submit(box.closest("form")!);
    fireEvent.click((await screen.findAllByRole("button", { name: /^ماوس/ })).at(-1)!);
    fireEvent.click(await screen.findByRole("button", { name: /اكتب العدد/ }));
    fireEvent.change(await screen.findByLabelText(/كل اللي عدّيته منه/), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "تمام" }));
    await waitFor(() => expect(sent("/entries")[0]).toMatchObject({ device_id: phoneId(), waiting: 0, entries: [{ op: "set", qty: "12", elsewhere: "10" }] }));
  });
});

it("knows a phone from an iPad that says it is a Mac, and from a computer", () => {
  expect(phoneKind("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5)).toBe("iphone");
  expect(phoneKind("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5)).toBe("ipad");
  expect(phoneKind("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0)).toBe("computer");
  expect(phoneKind("Mozilla/5.0 (Linux; Android 10; K) Chrome/143.0 Mobile Safari/537.36", 5)).toBe("android");
  expect(phoneKind("Mozilla/5.0 (Linux; Android 10; K) Chrome/143.0 Safari/537.36", 5)).toBe("android_tablet");
});

describe("a phone that was away", () => {
  beforeEach(() => useQueue.setState({ entries: [], late: [], loaded: true, error: null }));

  it("says what it sent after the count was closed, by name", async () => {
    useAuth.setState({ user: { id: "mona", full_name: "منى" } as never });
    show(<CountPage />);
    net.get.mockImplementation(async (path: string) => (path.endsWith("/products") ? { shows_recorded: false, products: [product] } : { ...stocktake, status: "approved", phones: [] }));
    net.post.mockImplementation(async (path: string) => (path.endsWith("/entries") ? { saved: ["e1", "e2"], refused: [], products: [], late: true } : undefined));
    useQueue.setState({ entries: [held(), held({ id: "e2", qty: "2" })] });
    expect(await screen.findByText(/الجرد ده اتقفل/)).toBeTruthy();
    expect((await screen.findByText("ماوس")).closest("li")!.textContent).toBe("ماوس+9");
  });

  it("reads what the others counted meanwhile as soon as it is back", async () => {
    useAuth.setState({ user: { id: "mona", full_name: "منى" } as never });
    show(<CountPage />);
    await screen.findByText("ماوس");
    const reads = () => net.get.mock.calls.filter(([path]) => String(path).endsWith("/products")).length, before = reads();
    act(() => useConnection.setState({ reachable: false }));
    act(() => useConnection.setState({ reachable: true }));
    await waitFor(() => expect(reads()).toBe(before + 1));
  });
});

it("the record counts the products it changed, as the approval did: not the one that matched", async () => {
  const off = (id: string, name: string) => line({ product_id: id, name, first: false, status: "difference", expected: "12", difference: "-2" });
  const lines = [off("p1", "ماوس"), off("p2", "كيبورد"), line({ product_id: "p3", name: "شاحن", first: false, status: "same", expected: "10", difference: "0" })];
  const totals = { first: { products: 0, value: "0" }, short: { products: 2, value: "-200" }, over: { products: 0, value: "0" }, same: 1, left_out: 0 };
  show(<ReviewPage />, { r: review({ first_time: false, lines, totals }) });
  net.post.mockImplementation(async () => review({ status: "approved", first_time: false, lines, totals, closed_by_name: "أحمد", closed_at: NOW }));
  fireEvent.click((await screen.findAllByRole("button", { name: /اعتمد الجرد/ }))[0]);
  const box = within(await screen.findByRole("dialog"));
  expect(box.getByText("رصيد صنفين هيتعدّل.")).toBeTruthy();
  fireEvent.click(box.getByRole("button", { name: /اعتمد/ }));
  expect(await screen.findByText(/^رصيد صنفين اتظبط/)).toBeTruthy();
});
