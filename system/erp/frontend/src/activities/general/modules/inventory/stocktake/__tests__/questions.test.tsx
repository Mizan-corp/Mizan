// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useAuth } from "@/stores/auth";
import type { LateLine, Line, Overview, Review } from "../api";

configure({ asyncUtilTimeout: 5000 }); // a busy machine needs longer than 1 s
const net = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
const branch = vi.hoisted(() => ({ now: { branchId: "w" as string | null, noBranch: false, total: 1, warehouses: [] } }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: net }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => branch.now }));
import ReviewPage from "../ReviewPage";
import StocktakesPage from "../StocktakesPage";

const NOW = new Date().toISOString();
const people = [{ user_id: "mona", full_name: "منى", last_entry_at: NOW, done_at: NOW }, { user_id: "ahmed", full_name: "أحمد", last_entry_at: NOW, done_at: NOW }];
const line = (more: Partial<Line> = {}): Line => ({
  product_id: "p1", name: "ماوس", name_en: null, unit: "عدد", shelf_number: null, status: "difference", ask: "two_people", first: false, counted: "20", expected: "10", difference: "10", to_opening: "0", on_hand: "20",
  unit_cost: "50", value: "500", needs_price: false, needs_cost: false, sold_soon_after: false, by_person: { ahmed: "10", mona: "10" }, last_at: NOW, coming: [],
  parts: [{ user_id: "ahmed", kind: "android", qty: "10" }, { user_id: "mona", kind: "iphone", qty: "10" }], ...more,
});
const late = (more: Partial<LateLine> = {}): LateLine => ({
  product_id: "p1", name: "ماوس", name_en: null, unit: "عدد", shelf_number: null, approved: "10", counted: "15", by_person: { mona: "5" }, last_at: NOW, entries: 2,
  balance: "8", would_be: "13", blocked: null, decision: null, decided_by: null, decided_at: null, difference: null, ...more,
});
const review = (more: Partial<Review> = {}): Review => ({
  id: "s1", number: 1, status: "open", version: "v", first_time: false, people, not_counted: 0, late: 0, left: [], lines: [line()], phones_known: true, phones: [], late_lines: [], closed_by_name: null, closed_at: null,
  totals: { first: { products: 0, value: "0" }, short: { products: 0, value: "0" }, over: { products: 1, value: "500" }, same: 0, left_out: 0 }, ...more,
});
const stocktake = { id: "s1", number: 1, warehouse_id: "w", warehouse_name: "الفرع", scope: "all", shelf: null, category_id: null, category_name: null, category_name_en: null, show_recorded: false, status: "open", started_at: NOW, closed_at: null, closed_by_name: null, counted_by: [], products: 1, net: null, late: 0, people, phones: [] };
const text = () => document.body.textContent?.replace(/[\u2068\u2069]/g, "");

function show(page: React.ReactNode, answers: Record<string, unknown> = {}) {
  net.get.mockImplementation(async (path: string) => Object.entries(answers).find(([end]) => path.endsWith(end))?.[1] ?? stocktake);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/s/s1"]}><Routes><Route path="/s/:id" element={page} /></Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  branch.now = { branchId: "w", noBranch: false, total: 1, warehouses: [] };
  useAuth.setState({ user: { id: "ahmed", full_name: "أحمد" } as never, can: () => true });
  net.put.mockReset().mockResolvedValue(review({ lines: [line({ ask: null })] }));
  net.post.mockReset().mockResolvedValue(review({ status: "approved", late_lines: [late({ decision: "added", difference: "5", decided_by: "أحمد", decided_at: NOW })] }));
});
afterEach(cleanup);

it("asks about a product counted twice beside what was expected, and «two places» is about that number", async () => {
  show(<ReviewPage />, { "/review": review() });
  await screen.findByText("بصّ على دول الأول");
  expect(text()).toContain("أحمد عدّ 10 ومنى عدّ 10، والمفروض 10. لو من مكانين يبقوا 20");
  fireEvent.click(screen.getByRole("button", { name: "من مكانين" }));
  await waitFor(() => expect(net.put.mock.calls[0][1]).toEqual({ items: [{ product_id: "p1", decision: "keep", counted: "20" }] }));
});

it("names the phones when one person counted it on two", async () => {
  show(<ReviewPage />, { "/review": review({ lines: [line({ by_person: { mona: "20" }, parts: [{ user_id: "mona", kind: "android", qty: "10" }, { user_id: "mona", kind: "iphone", qty: "10" }] })] }) });
  await screen.findByText("بصّ على دول الأول");
  expect(text()).toContain("منى عدّ 10 على موبايل أندرويد ومنى عدّ 10 على آيفون");
});

it("he adds a late product to the stock knowing what it becomes, or leaves it", async () => {
  show(<ReviewPage />, { "/review": review({ status: "approved", lines: [], late: 2, late_lines: [late(), late({ product_id: "p2", name: "كيبورد", blocked: "counted_since" })] }) });
  const row = (await screen.findByText("ماوس", { selector: "b" })).closest("li")!, other = screen.getByText("كيبورد").closest("li")!;
  expect(row.textContent).toContain("رصيده دلوقتي 8. لو ضفته هيبقى 13.");
  expect(within(other).queryByRole("button", { name: "ضيفه للرصيد" })).toBeNull();
  expect(other.textContent).toContain("اتجرد تاني بعدها");
  fireEvent.click(within(row).getByRole("button", { name: "ضيفه للرصيد" }));
  await waitFor(() => expect(net.post).toHaveBeenCalledWith("/inventory/stocktakes/s1/late/p1", { decision: "added", entries: 2 }));
  expect(await screen.findByText("وصل متأخر وقررت فيه")).toBeTruthy();
});

it("late counts of a cancelled stocktake ask nothing", async () => {
  show(<ReviewPage />, { "/review": review({ status: "cancelled", late: 1, late_lines: [late()] }) });
  expect(await screen.findByText("محفوظ هنا، ومش هيغيّر الرصيد.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "ضيفه للرصيد" })).toBeNull();
});

const overview = (more: Partial<Overview> = {}): Overview => ({ products: 26, counted: 24, unfinished: 0, open: null, shelves: [], groups: [
  { category_id: "c1", name: "كابلات", name_en: null, shelf_number: null, products: 5, counted: 5, last_counted_at: null },
  { category_id: "c2", name: "شواحن", name_en: null, shelf_number: null, products: 2, counted: 0, last_counted_at: null }], ...more });

it("the first page never says «not counted» of what it shows as known", async () => {
  show(<StocktakesPage />, { "/overview": overview(), "/stocktakes": [] });
  const known = (await screen.findByText("كابلات")).closest("li")!, not = screen.getByText("شواحن").closest("li")!;
  expect(known.textContent).toContain("رصيده متسجل من غير جرد");
  expect(not.textContent).toContain("لسه ما اتجردش");
});

it("someone in no branch is told why the page is empty and whom to ask", async () => {
  branch.now = { branchId: null, noBranch: true, total: 2, warehouses: [] };
  useAuth.setState({ user: { id: "mona", full_name: "منى" } as never, can: ((p: string) => p.split("|").includes("inventory:count")) as never });
  show(<StocktakesPage />, { "/users/branch-setters": ["أحمد"] });
  expect(await screen.findByText("حسابك لسه مش على فرع")).toBeTruthy();
  await waitFor(() => expect(text()).toContain("اطلب من أحمد يفتح"));
});

it("says who approved from the approval's own answer, with nothing else read again", async () => {
  let approved = false;
  show(<ReviewPage />, { "/review": review({ lines: [line({ ask: null })] }) });
  const answer = net.get.getMockImplementation()!;
  net.get.mockImplementation((path: string) => (approved ? new Promise(() => undefined) : answer(path)));
  net.post.mockImplementation(async () => { approved = true; return review({ status: "approved", lines: [line({ ask: null })], closed_by_name: "أحمد النور", closed_at: NOW }); });
  fireEvent.click((await screen.findAllByRole("button", { name: /اعتمد الجرد/ }))[0]);
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /اعتمد/ }));
  await screen.findByText("الجرد اتعتمد");
  expect(screen.getByText("أحمد النور")).toBeTruthy();
  expect(text()).not.toContain("—");
});

it("an accountant reads a record, and has nothing to decide or to start", async () => {
  useAuth.setState({ can: ((p: string) => p.split("|").includes("reports:finance")) as never });
  show(<ReviewPage />, { "/review": review({ status: "approved", late: 1, late_lines: [late()], closed_by_name: "أحمد", closed_at: NOW }) });
  await screen.findByText("وصل بعد ما الجرد اتقفل");
  expect(text()).toContain("ولسه ما اتقررش");
  expect(screen.queryByRole("button", { name: "ضيفه للرصيد" })).toBeNull();
  expect(screen.queryByRole("button", { name: "سيبه" })).toBeNull();
  cleanup();
  branch.now = { branchId: null, noBranch: true, total: 2, warehouses: [] }; // he works in no branch, and reads both
  const past = [{ ...stocktake, status: "approved", closed_at: NOW, net: "-120", products: 1, counted_by: ["منى"], late: 1 }];
  show(<StocktakesPage />, { "/stock/warehouses": [{ id: "a", name: "المعادي", mine: false, seen: true }, { id: "b", name: "الدقي", mine: false, seen: true }], "/inventory/stocktakes": past });
  await screen.findByText("اللي فات");
  expect(text()).toContain("وصل متأخر: صنف واحد");
  expect(screen.getByRole("combobox", { name: "الفرع" })).toBeTruthy();
  expect(text()).not.toContain("ابدأ");
  expect(net.get.mock.calls.some(([path]) => String(path).endsWith("/overview"))).toBe(false);
});

it.each([[true, 1], [false, 0]])("an approved count leads a pharmacy (%s) to the medicines with no expiry date", async (batches_required, n) => {
  show(<ReviewPage />, { "/review": review({ status: "approved", lines: [], closed_by_name: "أحمد", closed_at: NOW }), "/settings/workspace-profile": { settings: { inventory: { batches_required } } },
    "/modules/batches/undated": { items: [], found: 12, page: 1, pages: 12, total: 12, pieces: "145" } });
  await screen.findByText("التفاصيل");
  await waitFor(() => expect(screen.queryAllByText("12 صنف في الفرع من غير تاريخ صلاحية")).toHaveLength(n));
  if (n) expect(screen.getByRole("link", { name: "اكتب التواريخ" }).getAttribute("href")).toMatch(/\/pharmacy\?tab=batches&show=undated&branch=.+/);
  else expect(net.get.mock.calls.some(([path]) => path === "/modules/batches/undated")).toBe(false);
});
