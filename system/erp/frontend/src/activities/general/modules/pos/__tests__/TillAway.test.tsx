// @vitest-environment jsdom
// Closing a shift from another device said nothing of the sales its till couldn't send.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const { keptCatalogue } = vi.hoisted(() => ({ keptCatalogue: vi.fn() }));
vi.mock("../offlineTill", () => ({ keptCatalogue }));

import { TillAway } from "../components/TillAway";

afterEach(cleanup);
const SINCE = "2026-12-28T16:05:00Z";
const show = (since: string | null) =>
  render(<QueryClientProvider client={new QueryClient()}><TillAway since={since} warehouseId="w" /></QueryClientProvider>);

it("warns on a device that isn't the till, or that synced before it did", async () => {
  for (const at of [undefined, "2026-12-28T09:00:00+00:00"]) {
    keptCatalogue.mockResolvedValueOnce(at && { at });
    show(SINCE);
    expect((await screen.findByRole("alert")).textContent).toContain("وقد تكون عليها فواتير لم تُرسل بعد");
    cleanup();
  }
});

it("says nothing on the till itself, nor while the till is heard from", async () => {
  keptCatalogue.mockClear().mockResolvedValueOnce({ at: "2026-12-28T16:05:00+00:00" });
  show(SINCE);
  await waitFor(() => expect(keptCatalogue).toHaveBeenCalledOnce());
  await new Promise((r) => setTimeout(r, 20));
  expect(screen.queryByRole("alert")).toBeNull();
  cleanup();
  show(null);
  expect(screen.queryByRole("alert")).toBeNull();
});
