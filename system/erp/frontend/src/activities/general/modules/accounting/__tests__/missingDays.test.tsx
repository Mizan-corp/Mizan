// @vitest-environment jsdom
// The days missing from the books: what each holds, each account's total before posting, and posting them one by one, the oldest first.
import { cleanup, configure, fireEvent, getDefaultNormalizer, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { ApiError } from "@/lib/api";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { AccountingHeader } from "../components/shared";
import { TurnedOn, TurningOff } from "../components/Switching";
import { addUp, type DayTotals, inTurns, type MissingDay } from "../missingDays";
import MissingDaysPage from "../screens/MissingDaysPage";

const { get, post, put, can } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), can: vi.fn() }));
const STATE = { user: { id: "u1" }, tenant: null, can };
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api: { get, post, put } }));
vi.mock("@/stores/auth", () => ({ useAuth: Object.assign((pick: (s: unknown) => unknown) => pick(STATE), { getState: () => STATE }) }));
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const day = (d: string, records: Record<string, number>, more: Partial<MissingDay> = {}): MissingDay => ({ day: d, records, waits_for: null, said_by: null, said_at: null, ...more });
const DAYS = [day("2026-11-30", { sale: 15 }, { waits_for: "2026-11-30" }), day("2026-12-01", { sale: 14, payroll: 1 }), day("2026-12-02", { sale: 1, expense: 2 }),
  day("2026-12-05", { sale: 3 }, { waits_for: "2026-11-30" })];
const side = (code: string, name: string, debit: string, credit: string) => ({ code, name, name_en: null, debit, credit });
const worth = (d: string, more: Partial<DayTotals> = {}): DayTotals => ({ day: d, problem: null, token: `t-${d}`, accounts: [side("121", "المخزون", "0", "0.10"), side("51", "التكلفة", "0.10", "0")], ...more });
let days: MissingDay[], stopped: string[], byHand: number, opened: boolean;

beforeEach(() => {
  [days, stopped, byHand, opened] = [DAYS, [], 0, true];
  useI18nStore.getState().setLocale("ar");
  can.mockReturnValue(true);
  get.mockImplementation(async (path: string) => {
    if (path === "/accounting/missing-days") return { days, entries_by_hand: byHand };
    if (path.startsWith("/accounting/missing-days/totals")) return [...path.matchAll(/day=([\d-]+)/g)].map(([, d]) => (
      stopped.includes(d) ? worth(d, { accounts: [], token: null, problem: { kind: "expense", why: "الحساب «النقل» موقوف", account: { name: "النقل", name_en: null } } }) : worth(d)));
    return { fiscal_year_start: 1, start_date: null, opening_entry: opened ? { id: "o" } : null, first_entry_date: null, year_end_closings: [] };
  });
  post.mockImplementation(async (path: string) => { days = days.filter((d) => !path.endsWith(d.day)); return { already: false }; });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const BARE = { normalizer: (s: string) => getDefaultNormalizer()(s).replace(/[\u2066-\u2069]/g, "") };  // a date keeps its own direction
const page = () => renderWithQuery(<MemoryRouter><ToastProvider><MissingDaysPage /></ToastProvider></MemoryRouter>);
const posted = () => post.mock.calls.map(([path, body]) => [path, body]);

it("shows what each day holds and what each account will move by, then posts the open days in order", async () => {
  page();
  expect(await screen.findByText("14 فاتورة بيع، حركة مرتبات")).toBeTruthy();
  expect(screen.getByText("فاتورة بيع، مصروفين")).toBeTruthy();
  expect(screen.getByText("يومين: 15 فاتورة بيع و3 حركات تانية")).toBeTruthy();
  const totals = within(await screen.findByRole("region", { name: "اللي هينزل على كل حساب في ديسمبر 2026" }));
  expect(totals.getAllByText("0.20")).toHaveLength(4);
  expect(screen.getByText(/حاجة بتكمّل حركة من 30 نوفمبر/, BARE)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "سجّلهم في الدفاتر" }));
  expect(await screen.findByText("يومين دخلوا الدفاتر")).toBeTruthy();
  expect(posted()).toEqual([["/accounting/missing-days/2026-12-01", { token: "t-2026-12-01" }], ["/accounting/missing-days/2026-12-02", { token: "t-2026-12-02" }]]);
  expect(screen.getAllByText("اتسجل")).toHaveLength(2);
});

it("leaves out a day whose account is stopped, and says which account", async () => {
  stopped = ["2026-12-01"];
  page();
  expect(await screen.findByText("اليوم ده مش هيتسجل: حساب «النقل» موقوف. شغّله، وارجع هنا سجّل اليوم.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "سجّلهم في الدفاتر" }));
  expect(await screen.findByText("يوم واحد اتسجلوا، ولسه يوم واحد")).toBeTruthy();
  expect(posted().map(([path]) => path)).toEqual(["/accounting/missing-days/2026-12-02"]);
  expect(screen.getByRole("link", { name: "افتح دليل الحسابات" }).getAttribute("href")).toContain("/accounting/accounts");
});

it("posts nothing more once a day changed since its figures were shown", async () => {
  post.mockRejectedValueOnce(new ApiError(409, "changed", {}));
  page();
  await screen.findByRole("region");
  fireEvent.click(screen.getByRole("button", { name: "سجّلهم في الدفاتر" }));
  expect(await screen.findByText(/اتغيّر بعد ما الأرقام اتعرضت/)).toBeTruthy();
  expect(posted()).toHaveLength(1);
  expect(await screen.findByRole("button", { name: "سجّلهم في الدفاتر" })).toBeTruthy();
});

it("takes the shop's word that it entered the days itself, asking first, and gives them back", async () => {
  byHand = 2;
  page();
  expect(await screen.findByText(/فيه قيدين يدويين اتكتبوا بعد ما المحاسبة وقفت/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "سجّلناهم بإيدينا" }));
  expect(put).not.toHaveBeenCalled();
  put.mockImplementation(async (path: string, body: { days: string[] }) => {
    const back = path.endsWith("/back");
    days = days.map((d) => (body.days.includes(d.day) ? { ...d, said_by: back ? null : "هاني", said_at: back ? null : "2026-12-10T10:00:00+02:00" } : d));
  });
  fireEvent.click(screen.getByRole("button", { name: "أيوه، سجّلناهم" }));
  expect(await screen.findByText("هاني قال يوم 10 ديسمبر إنكم سجّلتوا الأيام دي بإيديكم، فمش هنسجّلها.", BARE)).toBeTruthy();
  expect(put.mock.calls[0]).toEqual(["/accounting/missing-days", { days: ["2026-12-01", "2026-12-02"] }]);
  fireEvent.click(screen.getByRole("button", { name: "رجّعها للقايمة" }));
  await waitFor(() => expect(put.mock.calls[1]).toEqual(["/accounting/missing-days/back", { days: ["2026-12-01", "2026-12-02"] }]));
  expect(await screen.findByRole("button", { name: "سجّلهم في الدفاتر" })).toBeTruthy();
});

it("is read without its buttons by who may not post", async () => {
  can.mockImplementation((perm: string) => !perm.includes("settings"));
  page();
  await screen.findByRole("region");
  expect(screen.queryByRole("button", { name: "سجّلهم في الدفاتر" })).toBeNull();
});

it("is one line on the accounting screens, and only on the closing screen when nothing is left to post", async () => {
  const header = (path: string) => renderWithQuery(<MemoryRouter initialEntries={[path]}><AccountingHeader title="x" subtitle="y" /></MemoryRouter>);
  header("/accounting/journal");
  expect(await screen.findByText("فيه يومين من ديسمبر 2026 مش في الدفاتر، لأن المحاسبة كانت مقفولة.")).toBeTruthy();
  cleanup();
  days = DAYS.filter((d) => d.waits_for);
  header("/accounting/journal");
  await waitFor(() => expect(get).toHaveBeenCalledWith("/accounting/missing-days"));
  expect(screen.queryByText(/مش في الدفاتر/)).toBeNull();
  cleanup();
  header("/accounting/periods");
  expect(await screen.findByText("فيه أيام مش في الدفاتر: يومين مستنيين شهر مقفول يتفتح.")).toBeTruthy();
});

it("says what the books miss in the window that turns Accounting off, once there are books, and what waits when it is on again", async () => {
  const off = () => renderWithQuery(<MemoryRouter><TurningOff /></MemoryRouter>);
  off();
  expect(await screen.findByText(/لما تشغّلها تاني هنعرض عليك تسجّله بتاريخه/)).toBeTruthy();
  cleanup();
  opened = false;
  off();
  await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
  expect(screen.queryByText(/لما تشغّلها تاني/)).toBeNull();
  cleanup();

  renderWithQuery(<MemoryRouter><TurnedOn onClose={() => undefined} /></MemoryRouter>);
  expect(await screen.findByText("فيه 4 أيام بين 30 نوفمبر و5 ديسمبر مش في الدفاتر، لأن المحاسبة كانت مقفولة. اللي حصل فيهم متسجل عندك.", BARE)).toBeTruthy();
  expect(screen.getByRole("link", { name: "شوف الأيام وسجّلها" }).getAttribute("href")).toContain("/accounting/missing-days");
  cleanup();
  days = [];
  renderWithQuery(<MemoryRouter><TurnedOn onClose={() => undefined} /></MemoryRouter>);
  await waitFor(() => expect(get).toHaveBeenCalledTimes(4));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("asks for as many days at once as hold about 300 records, and adds up to the piastre", () => {
  expect(inTurns([day("a", { sale: 200 }), day("b", { sale: 90 }), day("c", { sale: 20 }), day("d", { sale: 900 })])).toEqual([["a", "b"], ["c"], ["d"]]);
  expect(inTurns(Array.from({ length: 40 }, (_, i) => day(`${i}`, { sale: 1 }))).map((x) => x.length)).toEqual([31, 9]);
  expect(addUp([worth("a"), worth("b"), worth("c")]).map((m) => [m.code, m.debit, m.credit])).toEqual([["121", 0, 0.3], ["51", 0.3, 0]]);
});
