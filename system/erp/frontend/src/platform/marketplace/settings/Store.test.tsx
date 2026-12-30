// @vitest-environment jsdom
// Store listing images: a listing with an icon image shows it in place of the kind icon,
// one without keeps the kind icon, and the detail dialog renders one image per screenshot.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), media: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: h.get, post: h.post }, fetchMediaUrl: h.media }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: any) => sel({ can: () => true }) }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import Store from "./Store";

configure({ asyncUtilTimeout: 10_000 });

const base = {
  kind: "community" as const, name_en: null, description: null, version: "1.0.0",
  installs: 0, developer: "acme", installed_version: null,
};
const withImages = { ...base, id: "acme.visits", name: "زيارات", icon_image: "/modules/store/acme.visits/media/assets/icon.png",
                       screenshots: ["/modules/store/acme.visits/media/assets/1.png", "/modules/store/acme.visits/media/assets/2.png"] };
const plain = { ...base, id: "acme.plain", name: "بسيط", icon_image: null, screenshots: [] };

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><Store /></ToastProvider></QueryClientProvider>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the add-on store", () => {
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
        : { item: withImages, detail: { ...base, scopes: [], entities: [], permissions: [], description: "" } }));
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
    expect(container.querySelector("section")).toBeNull();
    cleanup();
    h.get.mockImplementation((_: string, q: { kind?: string }) => Promise.resolve({ items: q?.kind ? [] : [plain] }));
    mount();
    await screen.findByText("بسيط");
    fireEvent.click(screen.getByRole("button", { name: "أشكال" }));
    await waitFor(() => expect(screen.queryByText("بسيط")).toBeNull());
    expect(screen.getByRole("button", { name: "أشكال" })).toBeTruthy();
  });

  it("a listing without media shows no images at all", async () => {
    h.get.mockImplementation((path: string) => Promise.resolve(
      path === "/modules/store" ? { items: [plain] }
        : { item: plain, detail: { ...base, scopes: [], entities: [], permissions: [], description: "" } }));
    mount();
    fireEvent.click(await screen.findByText("بسيط"));
    await screen.findByRole("button", { name: "ركّبها" });
    expect(document.querySelectorAll("img").length).toBe(0);
    expect(h.media).not.toHaveBeenCalled();
  });

  it("asks for agreement to what an add-on reads, in English too", async () => {
    useI18nStore.setState({ locale: "en" });
    h.get.mockImplementation((path: string) => Promise.resolve(path === "/modules/store" ? { items: [{ ...plain, name: "Plain", installs: 2 }] }
      : { item: { ...plain, name: "Plain" }, detail: { ...base, name: "Plain", description: "", entities: [], permissions: [], scopes: [{ id: "customers:read", text: "قراءة العملاء", text_en: "Read customers", new: false }] } }));
    h.post.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByText("Plain"));
    const install = await screen.findByRole<HTMLButtonElement>("button", { name: "Install it" });
    expect(document.body.textContent).toContain("2 shops have it");
    expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/);
    expect(install.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(install);
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/store/acme.plain/install", { approved_scopes: ["customers:read"] }));
  });
});
