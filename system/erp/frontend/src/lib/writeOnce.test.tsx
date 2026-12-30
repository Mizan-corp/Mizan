// @vitest-environment jsdom
// A write sent once, however many times its button is pressed: the presses before React draws it disabled, the
// one right after a quick answer, and the one after the connection was cut (the same id goes again).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useWriteOnce } from "./writeOnce";

const send = vi.fn<(body: { amount: string }, id: string) => Promise<string>>();

function Pay({ amount }: { amount: string }) {
  const pay = useWriteOnce({ mutationFn: (_: void, idFor) => { const body = { amount }; return send(body, idFor(body)); } });
  return <><button disabled={pay.isPending} onClick={() => pay.mutate()}>pay</button><button onClick={pay.reset}>open again</button></>;
}

const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
const at = (amount: string) => <QueryClientProvider client={client}><Pay amount={amount} /></QueryClientProvider>;
const press = (name = "pay", times = 1) => act(async () => { for (let i = 0; i < times; i++) screen.getByRole("button", { name }).click(); });
const ids = () => send.mock.calls.map(([, id]) => id);
const later = (ms: number) => vi.setSystemTime(Date.now() + ms);

beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); send.mockReset().mockResolvedValue("ok"); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

it("sends one of two clicks, whether the answer is slow or came between them", async () => {
  let answer = (_: string) => {};
  send.mockImplementationOnce(() => new Promise((resolve) => { answer = resolve; }));
  render(at("50"));
  await press("pay", 2);
  expect(send).toHaveBeenCalledTimes(1);
  await act(async () => answer("ok"));
  later(90);
  await press();
  expect(send).toHaveBeenCalledTimes(1);
  // The same amount again, meant this time.
  later(1000);
  await press();
  expect(send).toHaveBeenCalledTimes(2);
  expect(new Set(ids()).size).toBe(2);
});

it("sends the same id after an answer that didn't come, and another for another amount or another opening", async () => {
  send.mockRejectedValue(new Error("cut"));
  const { rerender } = render(at("50"));
  await press();
  await press();
  rerender(at("60"));
  await press();
  await press("open again");
  await press();
  const [first, again, other, opened] = ids();
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(again).toBe(first);
  expect(new Set([first, other, opened]).size).toBe(3);
});
