// @vitest-environment jsdom
// F10 at the till: the roll in the printer, and the receipt on it as the server prints it. What the
// receipt says is on the settings page, for whoever may change it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), manage: true }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: calls }));
vi.mock("@/stores/auth", () => {
  const session = { user: { id: "u1" }, tenant: null, can: () => calls.manage };
  return { useAuth: Object.assign((sel: (s: unknown) => unknown) => sel(session), { getState: () => session }) };
});

import { useI18nStore } from "@/i18n";
import { ThermalReceiptSettingsModal } from "./ThermalReceiptSettingsModal";

const PATH = "/sales/receipt/paper";
const onClose = vi.fn();
function mount(manage = true) {
  calls.manage = manage;
  useI18nStore.setState({ locale: "ar" });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><ThermalReceiptSettingsModal isOpen onClose={onClose} /></MemoryRouter></QueryClientProvider>);
}
const paper = () => [...document.querySelectorAll("iframe")].map((f) => f.getAttribute("srcdoc")).join();

configure({ asyncUtilTimeout: 5000 }); // a busy machine needs longer than 1 s to open the dialog
beforeEach(() => {
  onClose.mockReset();
  calls.put.mockReset().mockResolvedValue({});
  calls.get.mockReset().mockImplementation(async (url: string) => {
    const q = new URLSearchParams(url.split("?")[1]), width = q.get("width") ?? "80mm";
    return { width, html: `<style id="page"></style><p>${width} ${q.get("lang")}</p>` };
  });
});
afterEach(cleanup);

describe("the paper in the till's printer", () => {
  it("shows the receipt on the shop's roll, then on the one picked, in either language, and saves nothing by itself", async () => {
    mount();
    expect((await screen.findByRole<HTMLInputElement>("radio", { name: /80 مم/ })).checked).toBe(true);
    await waitFor(() => expect(paper()).toContain("80mm ar"));
    fireEvent.click(screen.getByRole("radio", { name: /58 مم/ }));
    await waitFor(() => expect(paper()).toContain("58mm ar"));
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    await waitFor(() => expect(paper()).toContain("58mm en"));
    expect(calls.put).not.toHaveBeenCalled();
  });

  it("saves the roll and closes; a refusal stays, with why", async () => {
    mount();
    fireEvent.click(await screen.findByRole("radio", { name: /58 مم/ }));
    calls.put.mockRejectedValueOnce(new Error("ليس لديك صلاحية"));
    fireEvent.click(screen.getByRole("button", { name: "احفظ" }));
    expect((await screen.findByRole("alert")).textContent).toBe("ليس لديك صلاحية");
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(calls.put).toHaveBeenLastCalledWith(PATH, { width: "58mm" });
  });

  it("leads whoever may change it to what the receipt says, and has no field for it here", async () => {
    mount();
    expect((await screen.findByRole("link", { name: /الكلام اللي على الإيصال/ })).getAttribute("href")).toMatch(/\/settings\/receipts$/);
    expect(screen.queryByRole("textbox")).toBeNull();
    cleanup();
    mount(false);
    await screen.findByRole("radio", { name: /80 مم/ });
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("says so when it can't be read, and tries again", async () => {
    calls.get.mockRejectedValueOnce(new Error("x"));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "جرّب تاني" }));
    expect(await screen.findByRole("radio", { name: /80 مم/ })).toBeTruthy();
  });
});
