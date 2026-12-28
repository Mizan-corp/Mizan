// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setUILang } from "@app/platform/site/studio/uiStrings";
import MessageConsent, { type Consent } from "../MessageConsent";

const YES: Consent = { agreed: true, source: "checkout", by: null, at: "2026-12-28T10:00:00+00:00" };
const NO: Consent = { agreed: false, source: "team", by: "منى", at: "2026-12-28T12:00:00+00:00" };

afterEach(() => {
  cleanup();
  setUILang("ar");
});

describe("a customer's answer to being messaged", () => {
  it("says who answered and when, and takes what they told the team since", async () => {
    const save = vi.fn().mockResolvedValue(NO);
    render(<MessageConsent consent={YES} save={save} />);
    screen.getByText("موافق يوصله رسايل على واتساب.");
    screen.getByText(/رد من الموقع · 28 ديسمبر 2026/);
    fireEvent.click(screen.getByRole("button", { name: "طلب نوقفها" }));
    await screen.findByText("مش عايز رسايل على واتساب.");
    screen.getByText(/كتبها \u2068منى\u2069 · 28 ديسمبر 2026/);
    expect(save).toHaveBeenCalledWith(false);
    screen.getByRole("button", { name: "رجع وافق" });
  });

  it("never takes silence for a yes, and keeps the answer on screen when saving fails", async () => {
    setUILang("en");
    const save = vi.fn().mockRejectedValue(new Error("x"));
    render(<MessageConsent consent={null} save={save} />);
    screen.getByText("Hasn’t been asked about WhatsApp messages.");
    fireEvent.click(screen.getByRole("button", { name: "They agreed" }));
    await screen.findByRole("alert");
    screen.getByText("Hasn’t been asked about WhatsApp messages.");
    expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/);
  });

  it("only reads for someone who can't change it", () => {
    render(<MessageConsent consent={NO} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
