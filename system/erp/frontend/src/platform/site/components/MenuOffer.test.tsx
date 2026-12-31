// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
const auth = vi.hoisted(() => ({ perms: ["site.design"] }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: http }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (p: string) => auth.perms.includes(p) }) }));

import { ApiError } from "@/lib/api";
import MenuOffer from "./MenuOffer";

const mount = () => render(
  <QueryClientProvider client={new QueryClient()}><MenuOffer address="notes" name="الملاحظات" /></QueryClientProvider>);
const yes = () => screen.findByRole("button", { name: "ضيفها للقائمة" });

describe("a module's pages offered for the site's menu", () => {
  const seen = vi.fn();
  beforeEach(() => { Element.prototype.scrollIntoView = seen; http.get.mockResolvedValue({ offered: true }); auth.perms = ["site.design"]; });
  afterEach(() => { cleanup(); vi.resetAllMocks(); });

  it.each([
    ["header", "«الملاحظات» بقت في قائمة موقعك."],
    ["footer", "القائمة مليانة، فـ«الملاحظات» بقت في آخر الصفحة."],
  ])("adds them with one press and says where (%s)", async (where, says) => {
    http.post.mockResolvedValue({ where });
    mount();
    fireEvent.click(await yes());
    expect((await screen.findByRole("status")).textContent).toBe(says);
    expect(http.post.mock.calls).toEqual([["/site/module-menu/notes", { add: true }]]);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("comes into view by itself, once", async () => {
    mount();
    await yes();
    expect(seen.mock.calls).toEqual([[{ block: "nearest" }]]);
  });

  it("takes a no, and says where the menu is", async () => {
    http.post.mockResolvedValue({ where: null });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "لأ، شكراً" }));
    expect((await screen.findByRole("status")).textContent).toContain("القائمة وآخر الصفحة");
    expect(http.post).toHaveBeenCalledWith("/site/module-menu/notes", { add: false });
  });

  it("stays to be pressed again when it fails, and says why when there is nothing left to add", async () => {
    http.post.mockRejectedValueOnce(new ApiError(0, "x")).mockRejectedValueOnce(new ApiError(409, "في قائمة موقعك خلاص"));
    mount();
    fireEvent.click(await yes());
    expect((await screen.findByRole("alert")).textContent).toBe("ما اتضافتش. جرّب تاني.");
    fireEvent.click(await yes());
    expect((await screen.findByRole("status")).textContent).toBe("في قائمة موقعك خلاص");
  });

  it("isn't there when there is nothing to ask, or for someone who can't change the site", async () => {
    http.get.mockResolvedValue({ offered: false });
    mount();
    await waitFor(() => expect(http.get).toHaveBeenCalledWith("/site/module-menu/notes"));
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    http.get.mockClear();
    auth.perms = [];
    mount();
    expect(http.get).not.toHaveBeenCalled();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
