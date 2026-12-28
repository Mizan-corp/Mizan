// @vitest-environment jsdom
// An old bookmark of a removed module's screen (ADR-023) goes to the workspace's home. Without a
// workspace in the address (an on-site install) it opened a blank page: reserved, so nobody's
// workspace, and with no screen to answer it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";

vi.mock("@app/platform/core/screens/TenantScopeLayout", () => ({ default: () => <p>workspace</p> }));

import { useAuth } from "@/stores/auth";
import { REMOVED_SCREENS, parseTenantFromLocation } from "@app/lib/tenant";
import { moduleDefinitions } from "@app/framework/registry";
import App from "./App";

let at = "";
function Where() {
  at = useLocation().pathname;
  return null;
}
afterEach(cleanup);

describe("a removed module's screen", () => {
  it.each(["/wholesale", "/school/students", "/travel/"])("%s goes to the workspace's home", async (path) => {
    useAuth.setState({ token: "t", user: { id: "u1", permissions: ["*"] }, tenant: { id: "t1", name: "x", slug: "al-amir" } } as never);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[path]}><App /><Where /></MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(at).toBe("/c/al-amir"));
  });

  it("is no workspace's address and no screen of today's", () => {
    const today = new Set(moduleDefinitions.flatMap((m) => m.routes ?? []).map((r) => r.path.split("/")[0]));
    for (const path of REMOVED_SCREENS) {
      expect(parseTenantFromLocation(`/${path}`, "mizan.local").slug).toBeNull();
      expect(today.has(path), path).toBe(false);
    }
  });
});
