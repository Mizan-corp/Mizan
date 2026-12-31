// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import type { Dish, Menu, Station } from "../setupApi";

const srv = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), postForm: vi.fn() }));
const on = vi.hoisted(() => ({ features: {} as Record<string, string[]>, branches: [{ id: "b1", name: "فرع المعادي" }] }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: srv }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", branchName: "فرع المعادي", warehouses: on.branches, noBranch: false }) }));
vi.mock("@app/lib/nav", () => ({ useRoleScreens: () => ({ isPending: false }), useFeature: (name: string, b: string) => !!on.features[name]?.includes(b) }));
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import "@activities/general/modules/inventory/inventoryStrings";
import SetupPage from "./SetupPage";

const dish = (id: string, name: string, more: Partial<Dish> = {}): Dish => ({ id, name, name_en: null, section_id: "s1", price: "45.00", made_here: true, sizes: [], groups: [], sold_out: false, station_id: null, image_url: null, is_demo: false, ...more });
let menu: Menu;
let stations: Station[];
let halls: { id: string; name: string; tables: { id: string; name: string; seats: number }[] }[];

afterEach(() => { cleanup(); useAuth.setState({ tenant: null }); });
beforeEach(() => {
  vi.clearAllMocks();
  on.features = {};
  on.branches = [{ id: "b1", name: "فرع المعادي" }];
  menu = { sections: [{ id: "s1", name: "أطباق", name_en: null }], dishes: [dish("d1", "كشري")], groups: [], top: [] };
  stations = [{ id: "k", name: "المطبخ", how: "both", main: true, sections: [] }];
  halls = [];
  srv.get.mockImplementation(async (path: string) => (path.startsWith("/restaurant/menu") ? menu : path.startsWith("/restaurant/halls") ? { halls } : { stations }));
  srv.put.mockResolvedValue(undefined);
});

const open = (part = "menu") => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter initialEntries={[`/restaurant/setup/${part}`]}><Routes><Route path="/restaurant/setup/:part?" element={<SetupPage />} /></Routes></MemoryRouter></ToastProvider>
  </QueryClientProvider>);

it("writes the menu line by line, and asks before a second dish of one name", async () => {
  srv.post.mockRejectedValueOnce(new ApiError(409, "«كشري» مكتوب في المنيو قبل كده.")).mockResolvedValue({ id: "d2" });
  open();
  const name = await screen.findByLabelText("الصنف");
  fireEvent.change(name, { target: { value: "كشري" } });
  fireEvent.change(screen.getByLabelText("السعر"), { target: { value: "٥٠,٥" } });
  fireEvent.submit(name.closest("form")!);
  fireEvent.click(await screen.findByRole("button", { name: "ضيفه تاني" }));
  await waitFor(() => expect(srv.post).toHaveBeenLastCalledWith("/restaurant/menu/dishes", { name: "كشري", price: "50.50", section: null, again: true }));
  await waitFor(() => expect((name as HTMLInputElement).value).toBe(""));
});

it("never drops what was written in a dish without asking", async () => {
  menu.dishes.push(dish("d2", "مكرونة"));
  open();
  fireEvent.click(await screen.findByRole("button", { name: /كشري/ }));
  const panel = screen.getByRole("form", { name: "كشري" });
  fireEvent.change(within(panel).getByLabelText("السعر"), { target: { value: "55" } });
  fireEvent.click(screen.getByRole("button", { name: /مكرونة/ }));
  expect(await screen.findByText("تسيب التعديلات؟")).toBeTruthy();
  expect((within(screen.getByRole("form", { name: "كشري" })).getByLabelText("السعر") as HTMLInputElement).value).toBe("55");
  fireEvent.click(screen.getByRole("button", { name: "سيبها" }));
  expect(await screen.findByRole("form", { name: "مكرونة" })).toBeTruthy();
});

it("shows the English name beside a changed Arabic one, and never clears it by itself", async () => {
  menu.dishes = [dish("d1", "كشري", { name_en: "Koshary", sizes: [{ id: "s1", name: "صغير", name_en: "Small", price: "45.00" }], groups: ["g1"] })];
  menu.groups = [{ id: "g1", name: "إضافات", name_en: "Extras", pick: "any", dishes: ["d1"], choices: [{ id: "c1", name: "دقة", price: "0.00" }] }];
  open();
  fireEvent.click(await screen.findByRole("button", { name: /كشري/ }));
  const panel = within(screen.getByRole("form", { name: "كشري" }));
  fireEvent.change(panel.getByLabelText("الاسم"), { target: { value: "كشري اسكندراني" } });
  expect((panel.getByLabelText("الاسم بالإنجليزي (اختياري)") as HTMLInputElement).value).toBe("Koshary");
  expect(panel.getAllByText("راجع الاسم بالإنجليزي، العربي اتغيّر")).toHaveLength(1);
  fireEvent.change(panel.getByLabelText("إضافات: الاسم بالإنجليزي"), { target: { value: "Add-ons" } });
  fireEvent.change(panel.getByLabelText("صغير: الاسم بالإنجليزي"), { target: { value: "Regular" } });
  fireEvent.click(panel.getByRole("button", { name: "احفظ" }));
  await waitFor(() => expect(srv.put).toHaveBeenCalledWith("/restaurant/menu/dishes/d1", expect.objectContaining({ name: "كشري اسكندراني", name_en: "Koshary", sizes: [{ id: "s1", name: "صغير", name_en: "Regular", price: "45.00" }],
    groups: [expect.objectContaining({ name: "إضافات", name_en: "Add-ons", choices: [expect.objectContaining({ name_en: null })] })] })));
});

it("keeps the English boxes behind one press for a dish that has none", async () => {
  menu.dishes = [dish("d1", "كشري", { sizes: [{ id: "s1", name: "صغير", price: "45.00" }], groups: ["g1"] })];
  menu.groups = [{ id: "g1", name: "إضافات", pick: "any", dishes: ["d1"], choices: [{ id: "c1", name: "دقة", price: "0.00" }] }];
  open();
  fireEvent.click(await screen.findByRole("button", { name: /كشري/ }));
  const panel = within(screen.getByRole("form", { name: "كشري" }));
  const boxes = () => panel.queryAllByLabelText(/الاسم بالإنجليزي/);
  expect(boxes()).toHaveLength(0);
  fireEvent.click(panel.getByRole("button", { name: "ضيف الأسماء بالإنجليزي" }));
  expect(boxes()).toHaveLength(4); // the dish, its size, its group and the option in it
  expect(panel.queryByRole("button", { name: "ضيف الأسماء بالإنجليزي" })).toBeNull();
});

it("says which branch ran out only when there is more than one", async () => {
  open();
  fireEvent.click(await screen.findByRole("button", { name: /كشري/ }));
  expect(screen.queryByText(/فرع المعادي/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "خلص" }));
  await waitFor(() => expect(srv.put).toHaveBeenCalledWith("/restaurant/menu/dishes/d1/sold-out", { branch_id: "b1", sold_out: true }));
});

it("names the branch when there are two", async () => {
  on.branches.push({ id: "b2", name: "فرع الدقي" });
  open();
  expect((await screen.findAllByText("«خلص» وأماكن التجهيز هنا بتخص فرع المعادي بس.")).length).toBe(1);
});

it("has tables only where they are on", async () => {
  open("tables");
  expect(await screen.findByRole("button", { name: "المنيو" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "الترابيزات" })).toBeNull();
  expect(srv.get.mock.calls.some(([p]) => p.startsWith("/restaurant/halls"))).toBe(false);
});

it("asks how many tables there are and makes them in one press", async () => {
  on.features = { "restaurant.tables": ["b1"] };
  srv.post.mockResolvedValue({ halls: [{ id: "h1", name: "الصالة", tables: [{ id: "t1", name: "1", seats: 4 }] }] });
  open("tables");
  expect((await screen.findByRole("button", { name: /اللي بعده/ }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByRole("textbox", { name: "عدد الترابيزات" }), { target: { value: "٣" } });
  fireEvent.click(screen.getByRole("button", { name: "اعمل 3 ترابيزات" }));
  await waitFor(() => expect(srv.post).toHaveBeenCalledWith("/restaurant/tables", { branch_id: "b1", hall_id: null, count: 3, hall_name: "الصالة" }));
  expect(await screen.findByRole("button", { name: "ترابيزة 1، 4 كراسي" })).toBeTruthy();
});

it("says why a table can't go, in the server's words", async () => {
  on.features = { "restaurant.tables": ["b1"] };
  halls = [{ id: "h1", name: "الصالة", tables: [{ id: "t1", name: "7", seats: 4 }] }];
  srv.del.mockRejectedValue(new ApiError(409, "ترابيزة 7 عليها طلب مفتوح."));
  open("tables");
  fireEvent.click(await screen.findByRole("button", { name: "ترابيزة 7، 4 كراسي" }));
  fireEvent.click(screen.getByRole("button", { name: "شيل الترابيزة" }));
  expect((await screen.findByRole("alert")).textContent).toContain("ترابيزة 7 عليها طلب مفتوح.");
});

it("never guesses how orders reach the kitchen", async () => {
  stations = [];
  open("stations");
  fireEvent.click(await screen.findByRole("button", { name: /المطبخ/ }));
  const panel = screen.getByRole("form", { name: "المطبخ" });
  expect(within(panel).getAllByRole("radio").every((r) => !(r as HTMLInputElement).checked)).toBe(true);
  expect(screen.queryByRole("button", { name: "ضيف مكان" })).toBeNull(); // more places are a feature of their own
  srv.put.mockResolvedValue({ stations: [{ id: "k", name: "المطبخ", how: "none", main: true, sections: [] }] });
  fireEvent.click(within(panel).getByRole("radio", { name: /مش محتاج/ }));
  fireEvent.click(within(panel).getByRole("button", { name: "احفظ" }));
  await waitFor(() => expect(srv.put).toHaveBeenCalledWith("/restaurant/stations/main", { branch_id: "b1", name: "المطبخ", how: "none" }));
});

it("opens the only place by itself, and leaves two to be picked", async () => {
  open("stations");
  const panel = await screen.findByRole("form", { name: "المطبخ" });
  const save = () => within(screen.getByRole("form", { name: "المطبخ" })).getByRole("button", { name: "احفظ" }) as HTMLButtonElement;
  expect(save().disabled).toBe(true);
  srv.put.mockResolvedValue({ stations: [{ ...stations[0], how: "paper" }] });
  fireEvent.click(within(panel).getByRole("radio", { name: /ورقة من الطابعة/ }));
  fireEvent.click(save());
  await waitFor(() => expect(srv.put).toHaveBeenCalled());
  await waitFor(() => expect(save().disabled).toBe(true)); // saved: nothing left to save
  cleanup();
  stations.push({ id: "bar", name: "البار", how: "screen", main: false, sections: ["s1"] });
  open("stations");
  await screen.findByRole("button", { name: /البار/ });
  expect(screen.queryByRole("form")).toBeNull();
});

it("gives the kitchen screen's address where orders reach a screen, with the shop's own part of it", async () => {
  useAuth.setState({ tenant: { id: "t1", name: "x", slug: "nour", sector: "restaurant" } } as never);
  open("stations");
  fireEvent.click(await screen.findByRole("button", { name: /المطبخ/ }));
  const panel = screen.getByRole("form", { name: "المطبخ" });
  expect(panel.textContent).toContain("/c/nour/restaurant/kitchen");
  fireEvent.click(within(panel).getByRole("radio", { name: /ورقة من الطابعة/ }));
  expect(panel.textContent).not.toContain("/restaurant/kitchen");
});

it("gives the printing page's address where orders come out on paper", async () => {
  stations = [{ ...stations[0], how: "screen" }];
  open("stations");
  fireEvent.click(await screen.findByRole("button", { name: /المطبخ/ }));
  const panel = () => screen.getByRole("form", { name: "المطبخ" });
  fireEvent.click(within(panel()).getByRole("radio", { name: /ورقة من الطابعة/ }));
  expect(panel().textContent).not.toContain("/print"); // not before it is saved
  srv.put.mockResolvedValue({ stations: [{ ...stations[0], how: "paper" }] });
  fireEvent.click(within(panel()).getByRole("button", { name: "احفظ" }));
  await waitFor(() => expect(panel().textContent).toContain("/print"));
});

it("says dish in English, though the shop's screens loaded their word for it first", async () => {
  menu.dishes = [dish("d1", "كشري", { name_en: "Koshary" })];
  useI18nStore.setState({ locale: "en" });
  try {
    open();
    expect(await screen.findByLabelText("Dish")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /Koshary/ }));
    expect(await screen.findByRole("form", { name: "Koshary" })).toBeTruthy();
    expect(screen.queryByText(/product/i)).toBeNull();
  } finally { useI18nStore.setState({ locale: "ar" }); }
});
