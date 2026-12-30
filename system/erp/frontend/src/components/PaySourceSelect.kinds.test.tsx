// @vitest-environment jsdom
// A form that knows how it is paid offers the accounts of that kind alone.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";

const SAFES = [{ id: "m", name: "الخزنة", safe_type: "permanent" }, { id: "b", name: "بنك مصر", safe_type: "bank" }];
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()),
  api: { get: async (path: string) => (path === "/wallets" ? [{ id: "v", name: "فودافون كاش" }] : SAFES) } }));

import { PaySourceSelect, type SourceKind } from "./PaySourceSelect";

afterEach(cleanup);

it("offers every kind when none is named, and one alone when it is", async () => {
  const offered = async (kinds?: readonly SourceKind[]) => {
    render(<QueryClientProvider client={new QueryClient()}><PaySourceSelect value="" onChange={() => {}} kinds={kinds} /></QueryClientProvider>);
    await waitFor(() => expect(screen.getAllByRole("option").length).toBeGreaterThan(1));
    const values = screen.getAllByRole<HTMLOptionElement>("option").map((o) => o.value).filter(Boolean);
    cleanup();
    return values;
  };
  expect(await offered()).toEqual(["safe:m", "safe:b", "wallet:v"]);
  expect(await offered(["bank"])).toEqual(["safe:b"]);
  expect(await offered(["wallet"])).toEqual(["wallet:v"]);
});

it("lets go of a choice of the kind before, so what isn't seen is never sent", async () => {
  const sent = vi.fn();
  const client = new QueryClient();
  const form = (value: string, kinds?: readonly SourceKind[]) => <QueryClientProvider client={client}><PaySourceSelect value={value} onChange={sent} kinds={kinds} /></QueryClientProvider>;
  const page = render(form("safe:b", ["bank"]));
  await screen.findByRole("option", { name: "بنك مصر" });
  expect(sent).not.toHaveBeenCalled();
  page.rerender(form("safe:b", ["wallet"]));
  await waitFor(() => expect(sent).toHaveBeenCalledWith(""));
  sent.mockReset();
  page.rerender(form("wallet:v", ["bank"]));
  await waitFor(() => expect(sent).toHaveBeenCalledWith(""));
  sent.mockReset();
  page.rerender(form("wallet:v"));
  await new Promise((done) => setTimeout(done));
  expect(sent).not.toHaveBeenCalled();
});
