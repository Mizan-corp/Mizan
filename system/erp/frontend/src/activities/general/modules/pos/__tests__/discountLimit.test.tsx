// @vitest-environment jsdom
// The most somebody may take off: asked by whoever may give a discount, a till or not, and never by who may not.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

const get = vi.hoisted(() => vi.fn(async (_: string) => ({ percent: "10" })));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api: { get } }));

import { type User, useAuth } from "@/stores/auth";
import { useDiscountLimit } from "../api";

const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
const limitOf = (...permissions: string[]) => {
  useAuth.setState({ user: { id: "u1", username: "m", full_name: "سارة", role: "r", permissions } as unknown as User });
  return renderHook(() => useDiscountLimit(), { wrapper }).result;
};
beforeEach(() => { get.mockClear(); });

it.each(["pos", "sales", "sales:discount"])("is read with %s", async (permission) => {
  const limit = limitOf("restaurant:serve", permission);
  await waitFor(() => expect(limit.current).toBe("10"));
});

it("isn't asked for a waiter who gives none", async () => {
  expect(limitOf("restaurant:serve").current).toBe("0");
  await new Promise((r) => setTimeout(r, 20));
  expect(get).not.toHaveBeenCalled();
});
