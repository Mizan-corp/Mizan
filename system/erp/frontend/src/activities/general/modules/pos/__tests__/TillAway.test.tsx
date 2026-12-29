// @vitest-environment jsdom
// Closing a shift from another device said nothing of the sales its till couldn't send.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const { syncedHere } = vi.hoisted(() => ({ syncedHere: vi.fn() }));
vi.mock("../offlineTill", () => ({ syncedHere }));

import { TillAway, useTillAway } from "../components/TillAway";

afterEach(cleanup);
const SINCE = "2026-12-28T16:05:00Z";
const Dialog = ({ since }: { since: string | null }) => <TillAway since={useTillAway(since, { warehouse_id: "w", cashier_id: "sayed" })} />;
const show = (since: string | null) => render(<QueryClientProvider client={new QueryClient()}><Dialog since={since} /></QueryClientProvider>);

it("warns on a device that isn't the till, or that was before it moved", async () => {
  for (const at of [null, "2026-12-28T09:00:00+00:00"]) {
    syncedHere.mockResolvedValueOnce(at);
    show(SINCE);
    expect((await screen.findByRole("alert")).textContent).toContain("وقد تكون عليها فواتير لم تُرسل بعد");
    cleanup();
  }
  expect(syncedHere).toHaveBeenCalledWith("w", "sayed");
});

it("says nothing on the till itself, nor while the till is heard from", async () => {
  syncedHere.mockClear().mockResolvedValueOnce("2026-12-28T16:05:00+00:00");
  show(SINCE);
  await waitFor(() => expect(syncedHere).toHaveBeenCalledOnce());
  await new Promise((r) => setTimeout(r, 20));
  expect(screen.queryByRole("alert")).toBeNull();
  cleanup();
  show(null);
  expect(screen.queryByRole("alert")).toBeNull();
});
