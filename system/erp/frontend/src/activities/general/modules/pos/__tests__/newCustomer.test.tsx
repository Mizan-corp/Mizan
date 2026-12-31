// @vitest-environment jsdom
// A customer added while choosing whose account it is: who may, what is asked of the shop first, and that he is chosen at once.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const world = vi.hoisted(() => ({ reachable: true, may: true, list: [] as { id: string; name: string; phone?: string | null; balance: string }[] }));
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
const kept = vi.hoisted(() => new Map<string, unknown>());
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => world.may }) }));
vi.mock("@app/lib/deviceStore", () => ({ kvGet: async (k: string) => kept.get(k), kvSet: async (k: string, v: unknown) => void kept.set(k, v) }));
vi.mock("@app/lib/connection", () => ({
  REMEMBERED: {}, useConnection: (pick: (s: { reachable: boolean }) => unknown) => pick({ reachable: world.reachable }), isReachable: () => world.reachable, deviceKey: (k: string) => k,
  remembered: async () => world.list,
}));

import { ApiError } from "@/lib/api";
import { CustomerPick } from "../components/CustomerPick";
import { useCustomers } from "../customers";

const onPick = vi.fn();
let seen: string[] = [];
function Till() {
  const customers = useCustomers();
  seen = customers.data?.map((c) => c.id) ?? [];
  return <CustomerPick customers={customers.data} onRetry={() => {}} picked={null} onPick={onPick} />;
}
const show = async () => { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Till /></QueryClientProvider>); await screen.findByLabelText("اسم العميل أو رقمه"); await waitFor(() => expect(seen).toHaveLength(world.list.length)); };
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = async (name: string | RegExp) => { const el = await screen.findByRole("button", { name }); await act(async () => { fireEvent.click(el); }); };
const NEW = { id: "new", name: "عم محمد", phone: "01005550177", balance: "0", credit_limit: null };

beforeEach(() => {
  Object.assign(world, { reachable: true, may: true, list: [] }); kept.clear();
  api.get.mockImplementation(async (path: string) => (path === "/customers/known" ? { phone: "01005550177", wrong: null, customers: [] } : []));
  api.post.mockResolvedValue(NEW);
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("a shop with no customers: the name typed is added with a phone, and chosen at once", async () => {
  await show();
  expect(screen.getByText("مفيش عملاء متسجّلين لسه.")).toBeTruthy();
  type("اسم العميل أو رقمه", "عم محمد");
  await press(/^ضيف عميل جديد/);
  expect((screen.getByLabelText("الاسم") as HTMLInputElement).value).toBe("عم محمد");
  type("رقم التليفون (لو معاك)", "٠١٠٠ 555 0177");
  await press("ضيفه واختاره");
  expect(api.get).toHaveBeenCalledWith("/customers/known", { phone: "0100 555 0177" }, expect.anything());
  expect(api.post).toHaveBeenCalledWith("/customers", { name: "عم محمد", phone: "01005550177" }, expect.anything());
  await waitFor(() => expect(onPick).toHaveBeenCalledWith(NEW));
  expect(seen).toContain("new"); // the sale finds him in the list, though it was read before he was there
});

it("a number typed to find him goes in its own box, and one the shop has is offered, not made twice", async () => {
  const ali = { id: "a", name: "أحمد علي", phone: "+20 100 555 0177", balance: "50.00", credit_limit: null, is_active: true };
  api.get.mockImplementation(async (path: string) => (path === "/customers/known" ? { phone: "01005550177", wrong: null, customers: [ali] } : []));
  await show();
  type("اسم العميل أو رقمه", "01005550177");
  await press(/^ضيف عميل جديد/);
  await press("ضيفه واختاره");
  expect(screen.getByText("اكتب اسم العميل.")).toBeTruthy();
  type("الاسم", "أحمد");
  await press("ضيفه واختاره");
  expect(await screen.findByText("الرقم ده متسجّل عندك. اختاره:")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /ضيفه/ })).toBeNull();
  await press(/أحمد علي/);
  expect(api.post).not.toHaveBeenCalled();
  await waitFor(() => expect(onPick).toHaveBeenCalledWith(ali));
});

it("with no number, one of the same name is asked about first; a stopped one can't be chosen", async () => {
  const one = { id: "a", name: "محمد", phone: null, balance: "0", credit_limit: null, is_active: false };
  api.get.mockImplementation(async (path: string) => (path === "/customers/known" ? { phone: null, wrong: null, customers: [one] } : []));
  await show();
  await press("ضيف عميل جديد");
  type("الاسم", "محمد");
  await press("ضيفه واختاره");
  expect((await screen.findByRole("button", { name: /محمد.*حسابه موقوف/ }) as HTMLButtonElement).disabled).toBe(true);
  await press("ده عميل تاني، ضيفه");
  expect(api.post).toHaveBeenCalledWith("/customers", { name: "محمد", phone: null }, expect.anything());
});

it("a number nobody could call is said under its box, and no answer loses nothing that was typed", async () => {
  api.get.mockImplementation(async (path: string) => (path === "/customers/known" ? { phone: null, wrong: { ar: "الرقم ناقص", en: "Too short" }, customers: [] } : []));
  await show();
  await press("ضيف عميل جديد");
  type("الاسم", "محمد"); type("رقم التليفون (لو معاك)", "0100");
  await press("ضيفه واختاره");
  expect(await screen.findByText("الرقم ناقص")).toBeTruthy();
  api.get.mockRejectedValue(new ApiError(0, "x"));
  type("رقم التليفون (لو معاك)", "01005550177");
  await press("ضيفه واختاره");
  expect(await screen.findByText(/^مفيش رد/)).toBeTruthy();
  expect((screen.getByLabelText("الاسم") as HTMLInputElement).value).toBe("محمد");
  expect(api.post).not.toHaveBeenCalled();
});

it("without a connection it says it needs one, and who may not add customers isn't offered it", async () => {
  world.reachable = false;
  await show();
  expect(screen.getByText("عشان تضيف عميل جديد محتاج نت.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /ضيف عميل/ })).toBeNull();
  cleanup(); world.reachable = true; world.may = false;
  await show();
  expect(screen.queryByText(/ضيف عميل/)).toBeNull();
});
