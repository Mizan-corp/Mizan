// @vitest-environment jsdom
// Choosing a customer or a supplier in a form: the server is asked, so one past the first page is found, and what is chosen
// is said back in the field.
import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get } }));

import { PartyPicker, type Party } from "./PartyPicker";

const MANY: Party[] = Array.from({ length: 3002 }, (_, i) => ({ id: `c${i}`, name: `عميل ${String(i).padStart(4, "0")}`, phone: i === 3001 ? "01005550177" : null }));
const submitted = vi.fn(), newOne = vi.fn();
function Form({ start, kind }: { start: Party | null; kind: "customer" | "supplier" }) {
  const [party, setParty] = useState<{ id: string; name: string } | null>(start);
  return (
    <form onSubmit={(e) => { e.preventDefault(); submitted(); }}>
      <label htmlFor="who">مين</label>
      <PartyPicker id="who" kind={kind} picked={party} onPick={setParty} nobody="من غير حد" add={kind === "supplier" ? { words: "مورد جديد", run: newOne } : undefined} />
      <output>{party?.id ?? "nobody"}</output>
    </form>
  );
}
function show(kind: "customer" | "supplier" = "customer", start: Party | null = null) {
  get.mockImplementation(async (url: string, { search, limit, page_size }: { search: string; limit?: number; page_size?: number }) => {
    const rows = MANY.filter((c) => c.name.includes(search) || c.phone?.includes(search)).slice(0, limit ?? page_size);
    return url === "/suppliers" ? { items: rows } : rows;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Form kind={kind} start={start} /></QueryClientProvider>);
  return screen.getByLabelText("مين") as HTMLInputElement;
}
const options = () => screen.queryAllByRole("option").map((o) => o.textContent);
const chosen = () => document.querySelector("output")!.textContent;
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("asks nothing until it is opened, then shows the first ones and says there are more", async () => {
  const field = show();
  expect(field.placeholder).toBe("من غير حد");
  expect(get).not.toHaveBeenCalled();
  fireEvent.click(field);
  await waitFor(() => expect(options()).toHaveLength(8));
  expect(screen.getByText("فيه غيرهم. اكتب الاسم أو الرقم.")).toBeTruthy();
});

it.each(["customer", "supplier"] as const)("finds the last %s of three thousand by name or number", async (kind) => {
  const field = show(kind);
  for (const typed of ["عميل 3001", "5550177"]) {
    fireEvent.change(field, { target: { value: typed } });
    fireEvent.click(await screen.findByRole("option", { name: /عميل 3001/ }));
    expect([chosen(), field.value]).toEqual(["c3001", "عميل 3001"]);
    expect(options()).toEqual([]);
  }
});

it("by the keyboard: arrows and Enter, or Enter alone when only one is found, and the form isn't sent", async () => {
  const field = show();
  fireEvent.keyDown(field, { key: "ArrowDown" });
  await waitFor(() => expect(options()).toHaveLength(8));
  fireEvent.keyDown(field, { key: "Enter" });
  expect(chosen(), "nothing was typed or marked").toBe("nobody");
  fireEvent.keyDown(field, { key: "ArrowDown" });
  fireEvent.keyDown(field, { key: "ArrowDown" });
  fireEvent.keyDown(field, { key: "Enter" });
  expect(chosen()).toBe("c1");
  fireEvent.change(field, { target: { value: "عميل 2999" } });
  fireEvent.keyDown(field, { key: "Enter" });
  expect(chosen(), "still being looked for").toBe("c1");
  await screen.findByRole("option", { name: "عميل 2999" });
  fireEvent.keyDown(field, { key: "Enter" });
  expect(chosen()).toBe("c2999");
  expect(submitted).not.toHaveBeenCalled();
});

it("can be left without anybody, and what was typed and not chosen changes nothing", async () => {
  const field = show("customer", MANY[5]);
  expect(field.value).toBe("عميل 0005");
  fireEvent.change(field, { target: { value: "كلام" } });
  expect(await screen.findByText("محدش بالاسم أو الرقم ده.")).toBeTruthy();
  fireEvent.blur(field);
  expect([chosen(), field.value]).toEqual(["c5", "عميل 0005"]);
  fireEvent.click(field);
  fireEvent.click(await screen.findByRole("option", { name: "من غير حد" }));
  expect([chosen(), field.value]).toEqual(["nobody", ""]);
});

it("gives what was typed to who adds a new one, and says why when nobody could be asked", async () => {
  const field = show("supplier");
  fireEvent.change(field, { target: { value: "الأمانة" } });
  await screen.findByText("محدش بالاسم أو الرقم ده.");
  fireEvent.click(screen.getByRole("option", { name: "مورد جديد" }));
  expect(newOne).toHaveBeenCalledWith("الأمانة");
  get.mockRejectedValue(new Error("لا اتصال"));
  fireEvent.change(field, { target: { value: "النور" } });
  expect(await screen.findByText("لا اتصال")).toBeTruthy();
});
