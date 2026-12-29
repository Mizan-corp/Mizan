// @vitest-environment jsdom
// Store listing images: a listing with an icon image shows it in place of the kind icon,
// one without keeps the kind icon, and the detail dialog renders one image per screenshot.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn(), media: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: { get: h.get, post: vi.fn() },
  ApiError: class extends Error {},
  fetchMediaUrl: h.media,
}));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: any) => sel({ can: () => true }) }));
vi.mock("@/components/kit/badge", () => ({ Badge: () => null }));
vi.mock("@/components/ui", () => ({
  Button: (p: any) => <button {...p} />, Spinner: () => <i />, useToast: () => ({ toast: vi.fn() }),
  Empty: () => null, ErrorBox: () => null, Input: (p: any) => <input {...p} />,
  Modal: (p: any) => (p.open ? <div>{p.title}{p.children}</div> : null),
}));
vi.mock("@app/platform/community/components/CommunityModules", () => ({ PackageReview: () => null }));
vi.mock("@app/platform/themes/components/ThemesSection", () => ({ Preview: () => null }));

import { StoreSection } from "./StoreSection";

const base = {
  kind: "community" as const, name_en: null, description: null, version: "1.0.0",
  installs: 0, developer: "acme", installed_version: null,
};
const withImages = { ...base, id: "acme.visits", name: "زيارات", icon_image: "/modules/store/acme.visits/media/assets/icon.png",
                       screenshots: ["/modules/store/acme.visits/media/assets/1.png", "/modules/store/acme.visits/media/assets/2.png"] };
const plain = { ...base, id: "acme.plain", name: "بسيط", icon_image: null, screenshots: [] };

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><StoreSection /></QueryClientProvider>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("StoreSection listing images", () => {
  it("shows the icon image for a listing that declares one, the kind icon otherwise", async () => {
    h.get.mockResolvedValue({ items: [withImages, plain] });
    h.media.mockResolvedValue("blob:mock");
    mount();
    await screen.findByText("زيارات");
    expect(h.media).toHaveBeenCalledWith("/modules/store/acme.visits/media/assets/icon.png");
    await waitFor(() => expect(document.querySelectorAll("button img").length).toBe(1));
    expect(screen.getByText("بسيط")).toBeTruthy();
    expect(h.media).toHaveBeenCalledTimes(1); // the plain listing never asks for media
  });

  it("renders one image per screenshot in the detail dialog, and none without", async () => {
    h.get.mockImplementation((path: string) => Promise.resolve(
      path === "/modules/store" ? { items: [withImages] }
        : { item: withImages, detail: { scopes: [] } }));
    h.media.mockResolvedValue("blob:mock");
    mount();
    fireEvent.click(await screen.findByText("زيارات"));
    await waitFor(() => expect(document.querySelectorAll("img").length).toBe(3)); // icon + 2 screenshots
    expect(h.media).toHaveBeenCalledWith("/modules/store/acme.visits/media/assets/1.png");
    expect(h.media).toHaveBeenCalledWith("/modules/store/acme.visits/media/assets/2.png");
  });

  it("isn't there while the store has nothing in it, and stays when a filter finds nothing", async () => {
    h.get.mockImplementation(() => Promise.resolve({ items: [] }));
    const { container } = mount();
    await waitFor(() => expect(h.get).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 50));
    expect(container.innerHTML).toBe("");
    cleanup();
    h.get.mockImplementation((_: string, q: { kind?: string }) => Promise.resolve({ items: q?.kind ? [] : [plain] }));
    mount();
    await screen.findByText("بسيط");
    fireEvent.click(screen.getByRole("radio", { name: "مظاهر" }));
    await waitFor(() => expect(screen.queryByText("بسيط")).toBeNull());
    expect(screen.getByRole("radio", { name: "مظاهر" })).toBeTruthy();
  });

  it("a listing without media shows no images at all", async () => {
    h.get.mockImplementation((path: string) => Promise.resolve(
      path === "/modules/store" ? { items: [plain] }
        : { item: plain, detail: { scopes: [] } }));
    mount();
    fireEvent.click(await screen.findByText("بسيط"));
    await screen.findByText(/تثبيت|مثبّت/);
    expect(document.querySelectorAll("img").length).toBe(0);
    expect(h.media).not.toHaveBeenCalled();
  });
});
