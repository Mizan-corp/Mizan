// @vitest-environment jsdom
// A screen of a module opens when the workspace has the module (PLAN E1-08). On a first sign-in the
// list of modules is still on its way; the guard waits for it instead of saying the module is off.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const answer = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: answer.get, post: vi.fn(async () => ({})) },
}));

import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { Guard } from "./App";

const OFF = "الجزء ده مقفول";

beforeEach(() => {
  answer.get.mockReset().mockResolvedValue({ screens: [] });
  useAuth.setState({ token: "t", user: { id: "u1", permissions: ["*"] }, tenant: { id: "t1", name: "x", slug: "x", sector: "restaurant" } } as never);
  useModulesStore.setState({ activeModules: ["core", "pos"], isLoaded: false });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><Guard perm="" module="restaurant"><p>المطبخ</p></Guard></MemoryRouter>
    </QueryClientProvider>,
  );
});
afterEach(cleanup);

describe("a module's screen", () => {
  it("waits for the list, then opens", async () => {
    expect(screen.queryByText(OFF)).toBeNull();
    expect(screen.queryByText("المطبخ")).toBeNull();
    useModulesStore.setState({ activeModules: ["core", "restaurant"], isLoaded: true });
    expect(await screen.findByText("المطبخ")).toBeTruthy();
  });

  it("says the module is off once the list is here, whatever the sector", async () => {
    useModulesStore.setState({ isLoaded: true });
    expect(await screen.findByText(OFF)).toBeTruthy();
    expect(screen.queryByText("المطبخ")).toBeNull();
  });

  it("links to the modules only for whoever may turn one on", async () => {
    act(() => useAuth.setState({ user: { id: "u1", permissions: ["settings"] } } as never));
    useModulesStore.setState({ isLoaded: true });
    expect((await screen.findByRole("button", { name: "شكل الشغل" })).getAttribute("href")).toContain("/settings/work");
    act(() => useAuth.setState({ user: { id: "u2", permissions: ["pos"] } } as never));
    expect(screen.queryByRole("button", { name: "الوحدات" })).toBeNull();
    expect(screen.getByText("اطلب من صاحب المحل يشغّله.")).toBeTruthy();
  });

  it("goes by the last known list when the server doesn't answer", async () => {
    answer.get.mockRejectedValue(new Error("offline"));
    await useModulesStore.getState().fetchModules();
    expect(await screen.findByText(OFF)).toBeTruthy();
  });
});
