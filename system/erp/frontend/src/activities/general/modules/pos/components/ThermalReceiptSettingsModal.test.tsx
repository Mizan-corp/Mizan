// @vitest-environment jsdom
// The receipt printer's settings: the preview is the receipt the server prints, at the roll's true
// width, from what is on the screen (saved or not), in either language.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: calls }));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() } }));

import { ThermalReceiptSettingsModal } from "./ThermalReceiptSettingsModal";

const SAVED = { id: "p1", paper_width: "80mm", header_note: "أهلًا", footer_note: "شكرًا", printer_type: "browser_thermal" };

beforeEach(() => {
  calls.get.mockReset().mockResolvedValue(SAVED);
  calls.put.mockReset().mockResolvedValue({});
  calls.post.mockReset().mockImplementation(async (_: string, body: { paper_width: string; lang: string }) => ({
    html: `<style id="page"></style><p>${body.paper_width} ${body.lang}</p>`,
  }));
});
afterEach(cleanup);

const frame = () => screen.findByTitle(/معاينة الإيصال/) as Promise<HTMLIFrameElement>;

describe("the receipt printer's settings", () => {
  it("previews the server's receipt at the width chosen, before it is saved, in either language", async () => {
    render(<ThermalReceiptSettingsModal isOpen onClose={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: /^58 مم/ }));
    fireEvent.click(screen.getByRole("button", { name: /معاينة/ }));
    expect((await frame()).style.width).toBe("58mm");
    expect((await frame()).getAttribute("srcdoc")).toContain("58mm ar");
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    await waitFor(async () => expect((await frame()).getAttribute("srcdoc")).toContain("58mm en"));
    expect(calls.post).toHaveBeenLastCalledWith("/modules/pos_hardware/test-print", { ...SAVED, paper_width: "58mm", lang: "en" });
    expect(calls.put).not.toHaveBeenCalled();
  });

  it("saves the width and the notes", async () => {
    render(<ThermalReceiptSettingsModal isOpen onClose={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: /^58 مم/ }));
    fireEvent.change(screen.getByLabelText(/أسفل الإيصال/), { target: { value: "الاستبدال خلال أسبوع" } });
    fireEvent.click(screen.getByRole("button", { name: /حفظ/ }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/modules/pos_hardware/config",
      { ...SAVED, paper_width: "58mm", footer_note: "الاستبدال خلال أسبوع" }));
  });

  it("offers a ready line about returns, and writes it only when it is tapped", async () => {
    const line = "البضاعة المباعة ترد وتستبدل خلال 14 يوماً بموجب الفاتورة";
    const fresh = { ...SAVED, footer_note: null, footer_suggestion: line };
    calls.get.mockResolvedValue(fresh);
    render(<ThermalReceiptSettingsModal isOpen onClose={() => undefined} />);
    const field = await screen.findByLabelText<HTMLInputElement>(/أسفل الإيصال/);
    expect(field.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: /^58 مم/ }));
    fireEvent.click(screen.getByRole("button", { name: /حفظ/ }));
    await waitFor(() => expect(calls.put).toHaveBeenLastCalledWith("/modules/pos_hardware/config", { ...fresh, paper_width: "58mm" }));
    fireEvent.click(screen.getByRole("button", { name: /استخدم جملة جاهزة/ }));
    expect(field.value).toBe(line);
    expect(screen.queryByRole("button", { name: /استخدم جملة جاهزة/ })).toBeNull();
  });

  it("shows why when the server refuses, and promises nothing a receipt doesn't do", async () => {
    calls.put.mockRejectedValue(new Error("ليس لديك صلاحية"));
    render(<ThermalReceiptSettingsModal isOpen onClose={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: /^80 مم/ }));
    fireEvent.click(screen.getByRole("button", { name: /حفظ/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("ليس لديك صلاحية");
    expect(document.body.textContent).not.toMatch(/QR|درج|الضريبي/);
  });
});
