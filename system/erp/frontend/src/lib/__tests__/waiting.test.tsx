// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ api: { get } }));

import { useAuth } from "@/stores/auth";
import { WAITING, useWaiting } from "@app/lib/waiting";

const menu = (...paths: string[]) => [{ id: "g", label: "g", items: paths.map((path) => ({ id: path, path, label: path, icon: "" })) }] as never;
function Counts({ paths }: { paths: string[] }) {
  const waiting = useWaiting(menu(...paths));
  return <p>{["/website", "/helpdesk", "/customer-messages", "/pos"].map(waiting).join(" ")}</p>;
}
const client = new QueryClient();
const show = (paths: string[]) => render(<QueryClientProvider client={client}><Counts paths={paths} /></QueryClientProvider>);

beforeEach(() => useAuth.setState({ user: { id: "u1", permissions: ["site.orders", "helpdesk:view"] } } as never));
afterEach(() => {
  cleanup();
  get.mockReset();
  client.clear();
});

it("counts the site's orders and messages on the Website entry, its requests on Help Desk's, and again when one is dealt with", async () => {
  get.mockResolvedValueOnce({ orders: 3, messages: 1, requests: 2 }).mockResolvedValue({ orders: 2, messages: 1, requests: 2 });
  show(["/website", "/helpdesk", "/pos"]);
  await screen.findByText("4 2 0 0");
  await act(() => client.invalidateQueries({ queryKey: WAITING }));
  await screen.findByText("3 2 0 0");
});

it("counts the messages nobody sent yet on their entry, and again when an order moves", async () => {
  get.mockResolvedValueOnce({ n: 5 }).mockResolvedValue({ n: 4 });
  show(["/customer-messages", "/pos"]);
  await screen.findByText("0 0 5 0");
  await act(() => client.invalidateQueries({ queryKey: WAITING }));
  await screen.findByText("0 0 4 0");
  expect(new Set(get.mock.calls.map(([path]) => path))).toEqual(new Set(["/customer-messages/waiting/count"]));
});

it("asks for nothing when the role's menu has neither", async () => {
  show(["/pos"]);
  await waitFor(() => screen.getByText("0 0 0 0"));
  expect(get).not.toHaveBeenCalled();
});

it("doesn't ask what the server refuses: the entry is there for who only edits the site too", async () => {
  useAuth.setState({ user: { id: "u1", permissions: ["site.edit"] } } as never);
  show(["/website", "/pos"]);
  await waitFor(() => screen.getByText("0 0 0 0"));
  expect(get).not.toHaveBeenCalled();
});
