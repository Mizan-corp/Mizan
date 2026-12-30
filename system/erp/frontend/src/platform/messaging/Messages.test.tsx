// @vitest-environment jsdom
import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Work } from "@app/framework/settings/types";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: state }));

import Messages from "./Messages";

const item = (id: string, record: string, on: boolean) => ({ id, record, on, group: `رسايل ${record}`, group_en: `${record} messages`, name: `اسم ${id}`, name_en: id, says: { ar: `أهلاً ${id}`, en: `Hello ${id}` } });
const ITEMS = [item("order.out", "orders", true), item("order.pickup", "orders", true), item("repair.received", "repairs", false)];
const nothing = () => undefined;
let work: Work | null = null, draw: () => void = nothing;
const onWork = (w: Work | null) => { work = w; draw(); }; // the same one at every drawing, as the frame's is
function Page() {
  const [, count] = useState(0);
  draw = () => count((n) => n + 1);
  return <Messages values={{}} set={nothing} problems={{}} path="" onDirty={nothing} onWork={onWork} about={nothing} aboutHelp={nothing} />;
}

beforeEach(() => { state.get.mockResolvedValue({ items: ITEMS }); });
afterEach(() => { cleanup(); vi.clearAllMocks(); work = null; });

describe("the ready messages", () => {
  it("are grouped by what they're about, each as a customer reads it, in either language", async () => {
    render(<QueryClientProvider client={new QueryClient()}><Page /></QueryClientProvider>);
    expect((await screen.findAllByRole("heading")).map((h) => h.textContent)).toEqual(["رسايل orders", "رسايل repairs"]);
    expect(screen.getByText("أهلاً order.out")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(screen.getByText("Hello order.out")).toBeTruthy();
  });

  it("are saved together by the page's bar, those that changed alone", async () => {
    state.put.mockImplementation((path: string, { on }: { on: boolean }) => Promise.resolve({ items: ITEMS.map((m) => (path.endsWith(m.id) ? { ...m, on } : m)) }));
    render(<QueryClientProvider client={new QueryClient()}><Page /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("switch", { name: "اسم order.pickup" }));
    fireEvent.click(screen.getByRole("switch", { name: "اسم repair.received" }));
    fireEvent.click(screen.getByRole("switch", { name: "اسم repair.received" }));
    expect(work?.count).toBe(1);
    await act(() => work!.save());
    expect(state.put.mock.calls).toEqual([["/customer-messages/switches/order.pickup", { on: false }]]);
    expect(work).toBeNull();
  });
});
