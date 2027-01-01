// @vitest-environment jsdom
// The shop's services at the till: in a list of their own, one that starts from its price asked for it each time.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
const shop = vi.hoisted(() => ({ services: [] as object[] }));
vi.mock("@/lib/sound", async (real) => ({ ...(await real<object>()), sound: new Proxy({}, { get: () => () => {} }) }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));

import { ToastProvider } from "@/components/ui";
import PosPage from "../PosPage";
import TillPage from "../screens/TillPage";

const service = (id: string, name: string, retail_price: string, price_from: boolean) =>
  ({ id, name, barcode: null, unit: "خدمة", kind: "service", retail_price, wholesale_price: "0", price_from, current_qty: null, extra: {} });
const SERVICES = [service("clean", "تنضيف لابتوب", "80.00", true), service("win", "تنزيل ويندوز", "150.00", false)];
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" }, "/pos/settings": { values: {} },
  "/wallets": [], "/customers": [], "/sales/receipt/blank": { page: "", units: {}, words: {} }, "/sales/discount-limit": { percent: "50" },
  "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} },
};

beforeEach(() => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  shop.services = SERVICES;
  api.get.mockImplementation(async (path: string, q?: { kind?: string }) =>
    path !== "/products" ? ANSWERS[path] ?? null : q?.kind === "service" ? { items: shop.services, total: shop.services.length } : { items: [], total: 0 });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

const TILLS = [["today's", PosPage, true], ["the new one at a counter", TillPage, true], ["the new one on a phone", TillPage, false]] as const;
const open = async (Page: typeof PosPage, wide: boolean) => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: wide && /1024|fine/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByLabelText(Page === PosPage ? /بحث أو باركود/ : "امسح أو ابحث");
};

it.each(TILLS)("%s: a fixed service goes in the sale as it is, one that starts from its price at what is typed", async (_, Page, wide) => {
  await open(Page, wide);
  fireEvent.click(await screen.findByRole("button", { name: "الخدمات" }));
  if (Page === TillPage) expect(screen.getByLabelText<HTMLInputElement>("امسح أو ابحث").placeholder).toBe(wide ? "امسح الباركود أو اكتب اسم الصنف" : "اكتب اسم الصنف");
  let list = await screen.findByRole("dialog", { name: "الخدمات" });
  expect(within(list).getByRole("button", { name: /تنضيف لابتوب/ }).textContent).toContain("تبدأ من");
  expect(within(list).getByRole("button", { name: /تنزيل ويندوز/ }).textContent).not.toContain("تبدأ من");
  fireEvent.click(within(list).getByRole("button", { name: /تنزيل ويندوز/ }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getAllByText("تنزيل ويندوز").length).toBeGreaterThan(0);

  fireEvent.click(screen.getByRole("button", { name: "الخدمات" }));
  list = await screen.findByRole("dialog", { name: "الخدمات" });
  fireEvent.click(within(list).getByRole("button", { name: /تنضيف لابتوب/ }));
  const price = await screen.findByRole<HTMLInputElement>("textbox", { name: "سعر «تنضيف لابتوب»" });
  expect(price.value).toBe("80");
  fireEvent.change(price, { target: { value: "120" } });
  fireEvent.click(screen.getByRole("button", { name: "ضيفه للفاتورة" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getAllByText("تنضيف لابتوب").length).toBeGreaterThan(0);
  expect(document.body.textContent).toContain("270"); // 150 and 120
}, 30_000);

const add = async (name: RegExp) => {
  fireEvent.click(await screen.findByRole("button", { name: "الخدمات" }));
  fireEvent.click(within(await screen.findByRole("dialog", { name: "الخدمات" })).getByRole("button", { name }));
};
const asked = () => screen.findByRole<HTMLInputElement>("textbox", { name: "سعر «تنضيف لابتوب»" });
const write = async (price: string, button = "ضيفه للفاتورة") => {
  fireEvent.change(await asked(), { target: { value: price } });
  fireEvent.click(screen.getByRole("button", { name: button }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
};

it.each(TILLS)("%s: the same service added again is asked about again, and says the price counts for each", async (_, Page, wide) => {
  await open(Page, wide);
  await add(/تنضيف لابتوب/);
  await write("120");
  const shown = () => [document.body.textContent, ...[...document.querySelectorAll("input")].map((i) => i.value)].join("|");
  const before = shown();
  expect(before).toContain("120");
  await add(/تنضيف لابتوب/);
  expect((await asked()).value).toBe("120");
  expect(screen.getByRole("dialog", { name: "سعر «تنضيف لابتوب»" }).textContent).toMatch(/موجودة في الفاتورة: 1 بسعر 120.*لكل واحدة فيهم/);
  expect(document.body.textContent).not.toContain("240"); // nothing added before the answer
  // Closed without one, the line stays exactly as it was.
  fireEvent.change(await asked(), { target: { value: "300" } });
  fireEvent.click(within(screen.getByRole("dialog", { name: "سعر «تنضيف لابتوب»" })).getByRole("button", { name: /إغلاق|Close/ }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(shown()).toBe(before);
  await add(/تنضيف لابتوب/);
  expect((await asked()).value).toBe("120");
  await write("200");
  expect(document.body.textContent).toContain("400");
  // One that is sold as it is goes in again without a question.
  for (const sum of ["550", "700"]) {
    await add(/تنزيل ويندوز/);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.body.textContent).toContain(sum);
  }
}, 30_000);

it.each(TILLS.filter(([, , wide]) => wide))("%s: its line's price is changed by anyone, from where it starts up", async (_, Page, wide) => {
  await open(Page, wide);
  await add(/تنضيف لابتوب/);
  await write("120");
  fireEvent.click(screen.getByRole("button", { name: /^(تعديل )?سعر (المنتج )?«?تنضيف لابتوب»?$/ }));
  fireEvent.change(await asked(), { target: { value: "70" } });
  fireEvent.click(screen.getByRole("button", { name: "خلّي السعر كده" }));
  expect(within(screen.getByRole("dialog")).getByRole("alert").textContent).toContain("محتاج صلاحية");
  await write("95", "خلّي السعر كده");
  expect(document.body.textContent).toContain("95");
  expect(document.body.textContent).not.toContain("120");
}, 30_000);

/** A code from a reader: its keys go to whatever has the focus. */
const read = (code: string) => {
  for (const key of [...code, "Enter"]) {
    const at = document.activeElement as HTMLInputElement, went = fireEvent.keyDown(at, { key });
    if (went && key !== "Enter") fireEvent.change(at, { target: { value: at.selectionStart !== at.selectionEnd ? key : at.value + key } });
  }
};
const left = (name: string) => screen.queryByText(`«${name}» ما اتضافش للفاتورة: كان مستني سعره.`);

it.each(TILLS)("%s: a scan over a service still waiting for its price says the service isn't in the sale", async (_, Page, wide) => {
  const answer = api.get.getMockImplementation()!;
  const other = { ...SERVICES[0], id: "files", name: "استرجاع ملفات", retail_price: "200.00" };
  api.get.mockImplementation(async (path: string, q?: { kind?: string }) =>
    path === "/pos/scan/6221031490019" ? { product: { ...SERVICES[1], id: "cable", name: "كابل", kind: "stocked", unit: "قطعة", retail_price: "35.00" }, qty: "1", available: null }
      : path === "/pos/scan/6221031490026" ? { product: other, qty: "1", available: null } : answer(path, q));
  await open(Page, wide);
  await add(/تنضيف لابتوب/);
  (await asked()).focus();
  read("6221031490019");
  await waitFor(() => expect(left("تنضيف لابتوب")).toBeTruthy());
  await waitFor(() => expect(document.body.textContent).toContain("كابل"));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  // Picked again, it is on its way in and nothing is said of it; closed by hand, neither.
  await add(/تنضيف لابتوب/);
  await asked();
  expect(left("تنضيف لابتوب")).toBeNull();
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(left("تنضيف لابتوب")).toBeNull();

  // Another that asks for its price takes the window.
  await add(/تنضيف لابتوب/);
  (await asked()).focus();
  read("6221031490026");
  await screen.findByRole("textbox", { name: "سعر «استرجاع ملفات»" });
  expect(left("تنضيف لابتوب")).toBeTruthy();
  expect(left("استرجاع ملفات")).toBeNull();
}, 30_000);

it.each(TILLS)("%s: of two scanned one after the other that ask for their price, the first isn't lost in silence", async (_, Page, wide) => {
  const answer = api.get.getMockImplementation()!;
  const scanned: Record<string, object> = { "/pos/scan/6221031490019": SERVICES[0], "/pos/scan/6221031490026": { ...SERVICES[0], id: "files", name: "استرجاع ملفات" } };
  api.get.mockImplementation(async (path: string, q?: { kind?: string }) => (scanned[path] ? { product: scanned[path], qty: "1", available: null } : answer(path, q)));
  await open(Page, wide);
  await screen.findByRole("button", { name: "الخدمات" });
  const box = screen.getByLabelText(Page === PosPage ? /بحث أو باركود/ : "امسح أو ابحث");
  for (const code of ["6221031490019", "6221031490026"]) {
    fireEvent.change(box, { target: { value: code } });
    fireEvent.keyDown(box, { key: "Enter" });
  }
  await screen.findByRole("textbox", { name: "سعر «استرجاع ملفات»" });
  expect(left("تنضيف لابتوب")).toBeTruthy();
  expect(left("استرجاع ملفات")).toBeNull();
}, 30_000);

it.each(TILLS.filter(([, , wide]) => wide))("%s: a scan over a line's new price leaves the line, and says nothing", async (_, Page, wide) => {
  const answer = api.get.getMockImplementation()!;
  api.get.mockImplementation(async (path: string, q?: { kind?: string }) =>
    path === "/pos/scan/6221031490019" ? { product: { ...SERVICES[1], id: "cable", name: "كابل", kind: "stocked", unit: "قطعة", retail_price: "35.00" }, qty: "1", available: null } : answer(path, q));
  await open(Page, wide);
  await add(/تنضيف لابتوب/);
  await write("120");
  fireEvent.click(screen.getByRole("button", { name: /^(تعديل )?سعر (المنتج )?«?تنضيف لابتوب»?$/ }));
  (await asked()).focus();
  read("6221031490019");
  await waitFor(() => expect(document.body.textContent).toContain("كابل"));
  expect(document.body.textContent).toContain("155"); // 120 and 35
  expect(left("تنضيف لابتوب")).toBeNull();
}, 30_000);

it("the shelf says a service once written in Products is a service, not a piece", async () => {
  const shelf = [{ ...SERVICES[1], unit: "قطعة" }, { ...SERVICES[1], id: "cable", name: "كابل", kind: "stocked", unit: "قطعة" }];
  const answer = api.get.getMockImplementation()!;
  api.get.mockImplementation(async (path: string, q?: { kind?: string }) => (path === "/products" && !q?.kind ? { items: shelf, total: 2 } : answer(path, q)));
  await open(PosPage, true);
  expect((await screen.findByRole("button", { name: /تنزيل ويندوز/ })).textContent).toMatch(/خدمة$/);
  expect(screen.getByRole("button", { name: /كابل/ }).textContent).toMatch(/قطعة$/);
}, 30_000);

it.each(TILLS)("%s: a shop with no service to sell has no button for them", async (_, Page, wide) => {
  shop.services = [service("none", "معاينة", "0", false)];
  await open(Page, wide);
  await waitFor(() => expect(api.get.mock.calls.some(([path, q]) => path === "/products" && q?.kind === "service")).toBe(true));
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.queryByRole("button", { name: "الخدمات" })).toBeNull();
}, 30_000);

it.each(TILLS)("%s: a shop with no services has no button for them", async (_, Page, wide) => {
  shop.services = [];
  await open(Page, wide);
  await waitFor(() => expect(api.get.mock.calls.some(([path, q]) => path === "/products" && q?.kind === "service")).toBe(true));
  expect(screen.queryByRole("button", { name: "الخدمات" })).toBeNull();
}, 30_000);
