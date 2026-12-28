// @vitest-environment jsdom
// Website tab form-submissions inbox: lists visitor messages, filters unread,
// and marks a message read through /site/forms, with explicit empty/error states.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const state = vi.hoisted(() => ({
  listSubmissions: vi.fn(),
  markRead: vi.fn(),
}));

vi.mock("./siteForms", () => ({
  createSiteFormsClient: () => ({
    listSubmissions: state.listSubmissions,
    markRead: state.markRead,
  }),
}));

import WebsiteSubmissions, { whatsappHref } from "./WebsiteSubmissions";

const unread = {
  id: "s1",
  page_id: "p1",
  page_slug: "contact",
  block_id: "n_form01",
  payload: { name: "Ammar", email: "ammar@example.com", message: "عايز أسأل عن منتج" },
  created_at: "2026-11-26T00:00:00+00:00",
  read_at: null,
};

const read = {
  ...unread,
  id: "s2",
  payload: { email: "reader@example.com", message: "hello" },
  read_at: "2026-11-26T01:00:00+00:00",
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("WebsiteSubmissions", () => {
  it("lists messages with sender, text, page and read state", async () => {
    state.listSubmissions.mockResolvedValue({ submissions: [unread, read] });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    expect(await screen.findByText("Ammar")).toBeTruthy();
    // Whole, in its column; under the sender on a phone, where the column would push the button off screen.
    const shown = screen.getAllByText("عايز أسأل عن منتج");
    expect(shown.map((el) => el.parentElement!.className.split(" ").filter((c) => c.startsWith("sm:") || c === "hidden" || c.startsWith("line-clamp")))).toEqual([["sm:hidden"], ["hidden", "sm:table-cell"]]);
    expect(screen.getAllByText("/contact").length).toBe(4); // two messages, each in both places
    expect(screen.getByText("مقروءة")).toBeTruthy();
    expect(screen.getByRole("button", { name: "تحديد رسالة Ammar كمقروءة" })).toBeTruthy();
  });

  it("shows the answers to the form's own fields, each with its label", async () => {
    const fields = [
      { id: "i_topic", kind: "choice", label: { ar: "بخصوص إيه؟", en: "What about?" }, value: { ar: "تصليح", en: "A repair" } },
      { id: "i_agree", kind: "consent", label: { ar: "موافق على مكالمة", en: "May call" }, value: true },
      { id: "i_subject", kind: "text", label: { en: "Subject" }, value: "<b>x</b>" },
    ];
    state.listSubmissions.mockResolvedValue({ submissions: [{ ...unread, payload: { name: "منى", fields } }] });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    expect((await screen.findAllByText("بخصوص إيه؟:")).length).toBe(2); // in its column, and under the sender on a phone
    for (const words of ["تصليح", "أيوه", "Subject:", "<b>x</b>"]) expect(screen.getAllByText(words).length).toBe(2);
  });

  it("marks an unread message read through the API", async () => {
    state.listSubmissions.mockResolvedValue({ submissions: [unread] });
    state.markRead.mockResolvedValue({ ...unread, read_at: "2026-11-26T02:00:00+00:00" });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    const button = await screen.findByRole("button", { name: "تحديد رسالة Ammar كمقروءة" });
    fireEvent.click(button);
    await waitFor(() => expect(state.markRead).toHaveBeenCalledWith("s1"));
    expect(await screen.findByText("مقروءة")).toBeTruthy();
  });

  it("shows the phone a visitor left with a WhatsApp link to write back", async () => {
    const withPhone = { ...unread, payload: { ...unread.payload, phone: "0100 123 4567" } };
    state.listSubmissions.mockResolvedValue({ submissions: [withPhone, read] });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    expect(await screen.findByText("0100 123 4567")).toBeTruthy();
    const links = screen.getAllByRole("link", { name: "واتساب" });
    expect(links.length).toBe(1);
    expect(links[0].getAttribute("href")).toBe("https://wa.me/201001234567");
    expect(links[0].getAttribute("target")).toBe("_blank");
  });

  it("builds the WhatsApp address the way the kit writes the owner's number", () => {
    expect(whatsappHref("01001234567")).toBe("https://wa.me/201001234567");
    expect(whatsappHref("٠١٠٠١٢٣٤٥٦٧")).toBe("https://wa.me/201001234567");
    expect(whatsappHref("+20 100 123 4567")).toBe("https://wa.me/201001234567");
    expect(whatsappHref("00971501234567")).toBe("https://wa.me/971501234567");
    expect(whatsappHref("")).toBeNull();
    expect(whatsappHref(undefined)).toBeNull();
    expect(whatsappHref("call me")).toBeNull();
    expect(whatsappHref("123")).toBeNull();
  });

  it("falls back to the email when no name was asked", async () => {
    state.listSubmissions.mockResolvedValue({ submissions: [read] });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    expect(await screen.findByText("reader@example.com")).toBeTruthy();
  });

  it("toggles the unread-only filter and reloads", async () => {
    state.listSubmissions.mockResolvedValue({ submissions: [] });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    await screen.findByText("لسه مفيش رسائل");
    fireEvent.click(screen.getByRole("button", { name: "غير المقروءة بس" }));
    await waitFor(() => expect(state.listSubmissions).toHaveBeenLastCalledWith(true));
  });

  it("shows the empty and error states", async () => {
    state.listSubmissions.mockResolvedValue({ submissions: [] });
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    expect(await screen.findByText("لسه مفيش رسائل")).toBeTruthy();
    cleanup();
    state.listSubmissions.mockRejectedValue(new Error("down"));
    renderWithQuery(<WebsiteSubmissions apiBase="/api" />);
    await waitFor(() => expect(screen.getByRole("button", { name: /حاول|retry|تحديث/i })).toBeTruthy());
  });
});
