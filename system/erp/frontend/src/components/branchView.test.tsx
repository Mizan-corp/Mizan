// @vitest-environment jsdom
// «كل فروعي»: what the home and the sales list show, and that the till always works in one branch and says which.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post: vi.fn(), put: vi.fn() } }));
vi.mock("@/lib/sound", async (original) => ({ ...(await original<typeof import("@/lib/sound")>()), sound: new Proxy({}, { get: () => () => {} }) }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { useBranch } from "./AppShell";
import { BranchMenu } from "./BranchMenu";
import { useBranchView } from "./branchView";
import { SellingIn } from "./SellingIn";

const NAMES = ["مدينة نصر", "المعادي", "الدقي", "مدينتي", "طنطا", "الهرم", "إمبابة", "العبور", "الشروق"];
const branches = (n: number) => NAMES.slice(0, n).map((name, i) => ({ id: `w${i + 1}`, name, mine: true }));
let client: QueryClient, go: (path: string) => void;

function Seen() {
  go = useNavigate();
  const { asked, name } = useBranchView();
  return <p>asks {asked.ready ? asked.branch ?? "every branch" : "nothing yet"}, says {name}, sells in {useBranch().branchId}</p>;
}
const says = () => screen.getByText(/^asks/).textContent;
function open(list: object[], at = "/c/nour") {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  get.mockImplementation(async (url: string) => { if (url === "/stock/warehouses") return list; throw new Error("not in this test: " + url); });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[at]}><BranchMenu /><Seen /><SellingIn /></MemoryRouter></QueryClientProvider>);
}
const menu = async () => { fireEvent.click(document.querySelector("[data-slot=dropdown-menu-trigger]")!); return (await screen.findAllByRole("menuitemradio")).map((i) => i.textContent); };
const pick = (name: string | RegExp) => fireEvent.click(screen.getByRole("menuitemradio", { name }));

beforeEach(() => useAuth.setState({ token: "t", user: { id: "u1", permissions: ["pos", "sales"] }, tenant: { id: "t1", name: "Nour", slug: "nour" } } as never));
afterEach(() => { cleanup(); get.mockReset(); localStorage.clear(); useI18nStore.setState({ locale: "ar" }); });

it("starts on every branch until one is chosen, also on a device that has one stored, and follows the choice", async () => {
  localStorage.setItem("mizan.branch", "w2");
  open(branches(3));
  await waitFor(() => expect(says()).toBe("asks every branch, says كل فروعي, sells in w2"));
  expect(await menu()).toEqual(["كل فروعي 3 فروع", "مدينة نصر", "المعادي", "الدقي"]);
  pick("الدقي");
  await waitFor(() => expect(says()).toBe("asks w3, says الدقي, sells in w3"));
  await menu();
  pick(/^كل فروعي/);
  await waitFor(() => expect(says()).toBe("asks every branch, says كل فروعي, sells in w3"));
});

it("offers one branch where the work is in one, and has «كل فروعي» again back on the home", async () => {
  localStorage.setItem("mizan.sells-in.u1", "1");
  open(branches(2), "/c/nour/pos");
  await waitFor(() => expect(document.querySelector("[data-slot=dropdown-menu-trigger]")?.textContent).toBe("مدينة نصر"));
  expect(await menu()).toEqual(["مدينة نصر", "المعادي"]);
  pick("المعادي");
  await waitFor(() => expect(says()).toBe("asks every branch, says كل فروعي, sells in w2"));
  act(() => go("/c/nour/"));
  await waitFor(() => expect(document.querySelector("[data-slot=dropdown-menu-trigger]")?.textContent).toBe("كل فروعي"));
});

it("shows a branch that was opened later without being asked again", async () => {
  open(branches(2));
  await waitFor(() => expect(says()).toMatch(/^asks every branch/));
  act(() => { client.setQueryData(["warehouses"], branches(3)); });
  await waitFor(async () => expect(says()).toMatch(/^asks every branch/));
  expect(await menu()).toEqual(["كل فروعي 3 فروع", "مدينة نصر", "المعادي", "الدقي"]);
});

it("falls back to every branch when the chosen one isn't theirs any more, not to an empty page nor another branch", async () => {
  localStorage.setItem("mizan.branches", "one");
  localStorage.setItem("mizan.branch", "gone");
  open(branches(3));
  await waitFor(() => expect(says()).toMatch(/^asks every branch, says كل فروعي/));
});

it("asks nothing of who works in one branch", async () => {
  open(branches(1));
  await waitFor(() => expect(says()).toBe("asks every branch, says مدينة نصر, sells in w1"));
  expect(document.querySelector("[data-slot=dropdown-menu-trigger]")).toBeNull();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("has a search from nine branches up, however the letters are typed", async () => {
  open(branches(8));
  await waitFor(() => expect(says()).toMatch(/^asks every branch/));
  await menu();
  expect(screen.queryByRole("searchbox")).toBeNull();
  cleanup();
  open(branches(9));
  await waitFor(() => expect(says()).toMatch(/^asks every branch/));
  expect(await menu()).toHaveLength(10);
  const box = screen.getByRole("searchbox", { name: "دوّر على فرع" });
  fireEvent.change(box, { target: { value: "مد" } });
  expect(screen.getAllByRole("menuitemradio").map((i) => i.textContent)).toEqual(["مدينة نصر", "مدينتي"]);
  fireEvent.change(box, { target: { value: "امبابه" } });
  expect(screen.getAllByRole("menuitemradio").map((i) => i.textContent)).toEqual(["إمبابة"]);
  fireEvent.change(box, { target: { value: "أسوان" } });
  expect(screen.getByText("مفيش فرع بالاسم ده")).toBeTruthy();
  fireEvent.change(box, { target: { value: "الهرم" } });
  fireEvent.keyDown(box, { key: "Enter" });
  await waitFor(() => expect(says()).toBe("asks w6, says الهرم, sells in w6"));
});

it("says which branch is sold in the first time somebody comes to the till from «كل فروعي», and once", async () => {
  open(branches(3), "/c/nour/pos");
  expect(await screen.findByText("هتبيع في فرع مدينة نصر")).toBeTruthy();
  fireEvent.change(screen.getByRole("combobox", { name: "الفرع" }), { target: { value: "w2" } });
  expect(await screen.findByText("هتبيع في فرع المعادي")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "ابدأ البيع" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(says()).toBe("asks every branch, says كل فروعي, sells in w2");
  cleanup();
  open(branches(3), "/c/nour/pos");
  await waitFor(() => expect(says()).toMatch(/sells in w2$/));
  expect(screen.queryByRole("dialog")).toBeNull();
});
