// @vitest-environment jsdom
// A button or a tab that is part of a module's feature asks whether it is on (ADR-024 D5).
import { renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { useFeature } from "./nav";

function asked(features: Record<string, true | string[]> | undefined, name: string, branch?: string | null) {
  const client = new QueryClient();
  client.setQueryData(["role-screens", "none"], { home: "/", menu: [], dashboard: [], screens: [], custom: false, features });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return renderHook(() => useFeature(name, branch), { wrapper }).result.current;
}

describe("useFeature", () => {
  it("is on when the server lists it", () => {
    expect(asked({ "hr.attendance": true }, "hr.attendance")).toBe(true);
    expect(asked({ "hr.attendance": true }, "hr.attendance", "nasr")).toBe(true);
    expect(asked({}, "hr.attendance")).toBe(false);
  });
  it("is off before the server says, and on a server that doesn't know of features yet", () => {
    expect(asked(undefined, "hr.attendance")).toBe(false);
  });
  it("answers for the branch when it is on per branch", () => {
    expect(asked({ "hr.rota": ["nasr"] }, "hr.rota", "nasr")).toBe(true);
    expect(asked({ "hr.rota": ["nasr"] }, "hr.rota", "maadi")).toBe(false);
    expect(asked({ "hr.rota": ["nasr"] }, "hr.rota")).toBe(true);
  });
});
