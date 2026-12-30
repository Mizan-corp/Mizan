// @vitest-environment jsdom
// The files of the ledger and of an account's statement hold every line of the dates chosen, not the page on
// show, from the opening balance to the totals the screen shows; one that can't hold them all asks first.
import { cleanup, configure, fireEvent, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { ApiError } from "@/lib/api";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import ReportsPage from "../screens/ReportsPage";

const { get, downloadCsv, openPrint } = vi.hoisted(() => ({ get: vi.fn(), downloadCsv: vi.fn(), openPrint: vi.fn() }));
const STATE = { user: { id: "u1", is_manager: true }, tenant: null, can: () => true };
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api: { get } }));
vi.mock("@/stores/auth", () => ({ useAuth: Object.assign((pick: (s: unknown) => unknown) => pick(STATE), { getState: () => STATE }) }));
vi.mock("../lib", async (real) => ({ ...(await real<object>()), downloadCsv, openPrint }));
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const account = { id: "a1", code: "1101", name: "الخزينة", name_en: "Cash", type: "asset", parent_id: null, is_group: false, role: null, active: true, money_kind: null, children: [] };
const line = (n: number) => ({ entry_id: `e${n}`, number: `JV-${n}`, date: "2026-12-20", source_type: "manual", source_id: "s", event: "post", memo: "Note", account_id: "a1",
  account_code: "1101", account_name: "الخزينة", account_name_en: "Cash", debit: 1, credit: 0, party_type: null, party_id: null, party_name: null, warehouse_id: null, balance: 5 + n });
const page = (from: number, to: number) => ({ account: { ...account }, normal_side: "debit", opening_balance: 5, closing_balance: 255, total_debit: 250, total_credit: 0, count: 250, page: 1,
  page_size: 100, lines: Array.from({ length: to - from + 1 }, (_, i) => line(from + i)) });
const SAID = "The newest 50,000 of 60,000 lines. Choose a shorter period to get the rest.";
let short = false;

beforeEach(() => {
  short = false;
  useI18nStore.getState().setLocale("en");
  vi.stubGlobal("open", vi.fn(() => ({ close: vi.fn() })));
  get.mockImplementation(async (path: string, params: Record<string, string> = {}) => {
    if (path === "/accounting/accounts") return [account];
    if (path === "/accounting/settings") return { fiscal_year_start: 1, start_date: null, opening_entry: null, first_entry_date: null, year_end_closings: [] };
    if (!path.startsWith("/accounting/general-ledger")) return [];
    if (!params.whole) return page(1, 100);
    if (!short) return page(1, 250);
    if (!params.cut) throw new ApiError(409, SAID, { detail_en: SAID, code: "file_too_long", rows: 50_000 });
    return { ...page(131, 250), opening_balance: 135, total_debit: 120, count: 120, left_out: { ar: "", en: "The newest lines, from 01/12/2026 to 20/12/2026." } };
  });
});
afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); vi.unstubAllGlobals(); vi.clearAllMocks(); });

async function ledger() {
  renderWithQuery(<MemoryRouter initialEntries={["/accounting/reports?tab=ledger"]}><ToastProvider><ReportsPage /></ToastProvider></MemoryRouter>);
  const pick = await screen.findByLabelText("Account (a group account covers what is under it)");
  await screen.findByRole("option", { name: /1101 — Cash/ });
  fireEvent.change(pick, { target: { value: "a1" } });
  await screen.findByText("Total for these dates (250 lines) — closing balance");
}

it("holds the whole range, with its balances and totals", async () => {
  await ledger();
  fireEvent.click(screen.getByRole("button", { name: "CSV" }));
  await waitFor(() => expect(downloadCsv).toHaveBeenCalledTimes(1));
  const [name, columns, rows] = downloadCsv.mock.calls[0] as [string, string[], unknown[][]];
  expect([name, columns.at(-1), rows.length]).toEqual(["general-ledger", "Balance", 252]);
  expect([rows[0].at(-1), rows[1][1], rows[250][1]]).toEqual([5, "JV-1", "JV-250"]);
  expect(rows[251].filter((v) => v !== "")).toEqual(["Total for these dates (250 lines) — closing balance", 250, 0, 255]);
  expect(rows.every((r) => r.length === columns.length)).toBe(true);
  await waitFor(() => expect((screen.getByRole("button", { name: "Print" }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Print" }));
  await waitFor(() => expect(openPrint).toHaveBeenCalledTimes(1));
  expect(openPrint.mock.calls[0][3]).toHaveLength(252);
});

it("says first that it can't hold every line, and again on the file", async () => {
  short = true;
  await ledger();
  fireEvent.click(screen.getByRole("button", { name: "CSV" }));
  expect((await screen.findByRole("dialog")).textContent).toContain(SAID);
  expect(downloadCsv).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Get 50,000 lines" }));
  await waitFor(() => expect(downloadCsv).toHaveBeenCalledTimes(1));
  const [, above, rows] = downloadCsv.mock.calls[0] as [string, string[], unknown[][]];
  expect(above).toEqual(["The newest lines, from 01/12/2026 to 20/12/2026."]);
  expect([rows[0].at(-1), rows[1].at(-1), rows.at(-1)!.at(-1)]).toEqual(["Balance", 135, 255]);
  expect(rows.at(-1)).toContain("Total of these lines — closing balance");
});
