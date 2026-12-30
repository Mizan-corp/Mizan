// @vitest-environment jsdom
// The page beside the printer: chosen once, it prints one paper at a time and says which; a late paper is told over any screen.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { useAuth } from "@/stores/auth";
import { ApiError } from "@/lib/api";
import type { Late, Place, Turn } from "./api";

const srv = vi.hoisted(() => ({
  places: vi.fn(), turn: vi.fn(), leave: vi.fn(), test: vi.fn(), works: vi.fn(), old: vi.fn(), last: vi.fn(), again: vi.fn(), late: vi.fn(), known: vi.fn(),
}));
const paper = vi.hoisted(() => ({ print: vi.fn() }));
vi.mock("./api", async (real) => ({ ...(await real<typeof import("./api")>()), printApi: srv }));
vi.mock("./printPaper", () => ({ printPaper: paper.print }));

import StationPage from "./screens/StationPage";
import { LatePapers } from "./components/LatePapers";
import { keepChoice } from "./station";

const place = (id: string, name: string, more: Partial<Place> = {}): Place => ({ branch_id: "b1", branch: "فرع المعادي", id, name, on: false, device: null, works: false, ...more });
const quiet: Turn = { paper: null, waiting: 0, old: 0, old_since: null, elsewhere: [] };
const ticket = (id: string, times = 1): Turn => ({ ...quiet, waiting: 1, paper: { id, times, title: `ترابيزة ${id}`, place: "المطبخ", test: false, html: `<p>${id}</p>` } });
const KITCHEN = { branch_id: "b1", places: ["k"], width: "80mm" as const };
let at = "";
const Where = () => { at = useLocation().pathname; return null; };
const show = (what: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/c/shop/print"]}><Where />{what}</MemoryRouter></QueryClientProvider>);

beforeEach(() => {
  localStorage.clear();
  useAuth.setState({ token: "t", tenant: { slug: "shop", name: "مطعم" } } as never);
  for (const f of Object.values(srv)) f.mockReset().mockResolvedValue(undefined);
  srv.places.mockResolvedValue({ places: [place("k", "المطبخ"), place("b", "البار", { on: true, device: "other" })], width: "80mm" });
  srv.turn.mockResolvedValue(quiet);
  srv.last.mockResolvedValue([]);
  paper.print.mockReset().mockResolvedValue(20);
});
afterEach(cleanup);

it("is chosen once, tried with a test paper, and remembered when it came out", async () => {
  show(<StationPage />);
  const test = await screen.findByRole("button", { name: "اطبع ورقة تجربة" });
  expect((test as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("جهاز تاني بيطبعله دلوقتي")).toBeTruthy();
  expect(screen.queryByText("الجهاز ده في أنهي فرع؟")).toBeNull(); // there is one
  fireEvent.click(screen.getByRole("checkbox", { name: "المطبخ" }));
  fireEvent.click(screen.getByRole("radio", { name: /58/ }));
  fireEvent.click(test);
  await screen.findByRole("heading", { name: "طلعت؟" });
  const mine = { ...KITCHEN, width: "58mm" };
  expect(srv.test).toHaveBeenCalledWith(mine, "ar");
  await waitFor(() => expect(srv.turn).toHaveBeenCalledWith(mine, expect.objectContaining({ start: true, take: true, printed: [] })));
  expect(localStorage.getItem("mizan.print.choice|shop")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "أيوه، طلعت" }));
  await screen.findByText("مفيش ورق مستني");
  expect(srv.works).toHaveBeenCalledWith(mine, true);
  expect(JSON.parse(localStorage.getItem("mizan.print.choice|shop")!)).toEqual(mine);
});

it("prints one paper at a time and says with the next question which one came out", async () => {
  keepChoice("shop", KITCHEN);
  srv.turn.mockResolvedValueOnce(ticket("4")).mockResolvedValueOnce(ticket("9", 2));
  show(<StationPage />);
  await screen.findByText("مفيش ورق مستني");
  expect(paper.print.mock.calls).toEqual([["<p>4</p>"], ["<p>9</p>"]]);
  expect(srv.turn.mock.calls.slice(0, 3).map(([, m]) => [m.start, m.take, m.printed])).toEqual([
    [true, false, []], [false, false, [{ id: "4", times: 1 }]], [false, false, [{ id: "9", times: 2 }]],
  ]);
  expect(new Set(srv.turn.mock.calls.map(([, m]) => m.page)).size).toBe(1);
});

it("says again what it printed when the connection dropped before it was heard", async () => {
  keepChoice("shop", KITCHEN);
  srv.turn.mockResolvedValueOnce(ticket("4")).mockRejectedValueOnce(new ApiError(0, "no connection"));
  show(<StationPage />);
  await screen.findByText("مفيش اتصال. الورق هيطلع أول ما يرجع.");
  await screen.findByText("مفيش ورق مستني", undefined, { timeout: 5000 });
  expect(srv.turn.mock.calls[2][1].printed).toEqual([{ id: "4", times: 1 }]);
  expect(paper.print).toHaveBeenCalledTimes(1);
}, 10_000);

it("offers the steps against the window only when one held the paper", async () => {
  keepChoice("shop", KITCHEN);
  srv.turn.mockResolvedValueOnce(ticket("4"));
  paper.print.mockResolvedValueOnce(4000);
  show(<StationPage />);
  fireEvent.click(await screen.findByRole("button", { name: "شيل الشباك" }));
  expect(screen.getByText(/لسه ما جرّبناش الخطوات دي على طابعة حقيقية/)).toBeTruthy();
  expect(screen.getByText(/--kiosk-printing.*\/print$/)).toBeTruthy();
});

it("asks about what waited while it was off, and lets another device have the place or takes it", async () => {
  keepChoice("shop", KITCHEN);
  srv.turn.mockResolvedValue({ ...quiet, old: 6, old_since: "2026-01-05T07:10:00Z", elsewhere: ["k"] });
  show(<StationPage />);
  expect(await screen.findByText(/^6 ورقات مستنيين من/)).toBeTruthy();
  expect(screen.queryByText("مفيش ورق مستني")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "مش محتاجينهم" }));
  await waitFor(() => expect(srv.old).toHaveBeenCalledWith(KITCHEN, false));
  expect(screen.getByText("المطبخ بيتطبعله من جهاز تاني دلوقتي")).toBeTruthy();
  expect(srv.turn.mock.calls.every(([, m]) => !m.take)).toBe(true);
  await waitFor(() => { fireEvent.click(screen.getByRole("button", { name: "اطبع من هنا" })); expect(srv.turn.mock.calls.some(([, m]) => m.take)).toBe(true); });
});

const late = (more: Partial<Late> = {}): Late => ({ papers: [], coming: false, watch: false, ...more });
const missed = (id: string, title: string, place: string, station: "off" | "none" = "off") => ({ id, title, place, station, sent_at: new Date(Date.now() - 130_000).toISOString() });

it("tells of the papers that didn't come out, place by place, until somebody says they told them", async () => {
  srv.late.mockResolvedValueOnce(late({ papers: [missed("1", "ترابيزة 4", "المطبخ"), missed("2", "تيك أواي 18", "البار", "none"), missed("3", "ترابيزة 9", "البار", "none")] })).mockResolvedValue(late());
  show(<LatePapers />);
  const kitchen = (await screen.findByText("ورقة ترابيزة 4 ما طلعتش في المطبخ")).closest<HTMLElement>("[role=status]")!;
  expect(kitchen.textContent).toContain("من دقيقتين. قولهم بنفسك، والورقة هتطلع أول ما الطابعة ترجع.");
  const bar = screen.getByText("ورق تيك أواي 18، ترابيزة 9 ما طلعش في البار").closest<HTMLElement>("[role=status]")!;
  expect(bar.textContent).toContain("مفيش جهاز بيطبع هناك لسه");
  fireEvent.click(within(bar).getByRole("button", { name: "قلتلهم" }));
  await waitFor(() => expect(srv.known).toHaveBeenCalledWith(["2", "3"], expect.anything()));
  await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
});

it("shows nothing in a shop that prints nothing this way", async () => {
  srv.late.mockResolvedValue(late());
  const { container } = show(<LatePapers />);
  await waitFor(() => expect(srv.late).toHaveBeenCalledTimes(1));
  expect(container.textContent).toBe("");
});

it("keeps the keyboard out of the app behind the page, and gives it back on leaving", async () => {
  const app = document.body.appendChild(Object.assign(document.createElement("div"), { id: "root" }));
  const { unmount } = show(<StationPage />);
  await screen.findByRole("heading", { level: 1 });
  expect(app.hasAttribute("inert")).toBe(true);
  expect(app.contains(screen.getByRole("heading", { level: 1 }))).toBe(false);
  unmount();
  expect(app.hasAttribute("inert")).toBe(false);
  app.remove();
});

it("leads home at once from a device that prints nothing, and from the page with nothing to print", async () => {
  const { unmount } = show(<StationPage />);
  await screen.findByRole("button", { name: "اطبع ورقة تجربة" });
  fireEvent.click(screen.getByRole("link", { name: /مطعم/ }));
  expect(at).toBe("/c/shop");
  unmount();
  srv.places.mockResolvedValue({ places: [], width: "80mm" });
  show(<StationPage />);
  fireEvent.click(await screen.findByRole("link", { name: "ارجع للبرنامج" }));
  expect(at).toBe("/c/shop");
});

it("asks before leaving a device that prints, because its papers stop", async () => {
  keepChoice("shop", KITCHEN);
  show(<StationPage />);
  await screen.findByText("مفيش ورق مستني");
  fireEvent.click(screen.getByRole("link", { name: /مطعم/ }));
  expect(screen.getByText("لو خرجت، الورق هيستنى لحد ما ترجع.")).toBeTruthy();
  expect(at).toBe("/c/shop/print");
  fireEvent.click(screen.getByRole("button", { name: "خليك هنا" }));
  await waitFor(() => expect(screen.queryByText("لو خرجت، الورق هيستنى لحد ما ترجع.")).toBeNull());
  expect(at).toBe("/c/shop/print");
  fireEvent.click(screen.getByRole("link", { name: /مطعم/ }));
  fireEvent.click(await screen.findByRole("button", { name: "اخرج" }));
  expect(at).toBe("/c/shop");
});
