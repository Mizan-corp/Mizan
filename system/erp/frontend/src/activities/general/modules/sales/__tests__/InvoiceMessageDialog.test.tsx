// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { arabicShown } from "@app/testing/arabicShown";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get } }));

import { useI18nStore } from "@/i18n";
import { InvoiceMessageDialog } from "../components/InvoiceMessageDialog";

const SALE = { id: "s1", invoice_number: "INV-7" };
const ANSWER = { whatsapp: "201012345678", lang: "ar", suggested: "invoice", items: [
  { id: "invoice", text: "دي فاتورتك رقم INV-7", text_en: "This is your invoice INV-7" },
  { id: "general", text: "بخصوص الفاتورة رقم INV-7.", text_en: "About invoice INV-7." },
] };
const href = async (name: string) => decodeURIComponent((await screen.findByRole("link", { name })).getAttribute("href") ?? "");

afterEach(() => {
  cleanup();
  get.mockReset();
  useI18nStore.getState().setLocale("ar");
});

describe("sending an invoice on WhatsApp", () => {
  it("opens the customer's chat with the message written, and gives the PDF to attach", async () => {
    get.mockResolvedValue(ANSWER);
    const onPdf = vi.fn();
    renderWithQuery(<InvoiceMessageDialog sale={SALE} onClose={() => undefined} onPdf={onPdf} />);
    expect(await href("افتح واتساب")).toBe("https://wa.me/201012345678?text=دي فاتورتك رقم INV-7");
    expect(get).toHaveBeenCalledWith("/invoices/s1/messages");
    fireEvent.click(screen.getByRole("button", { name: "نزّل ملف PDF" }));
    expect(onPdf).toHaveBeenCalledWith(SALE);
    fireEvent.click(screen.getByRole("button", { name: "تغيير" }));
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(await href("افتح واتساب")).toContain("This is your invoice INV-7");
  });

  it("lets a walk-in customer's chat be chosen in WhatsApp, in English", async () => {
    useI18nStore.getState().setLocale("en");
    get.mockResolvedValue({ ...ANSWER, whatsapp: null, lang: "en" });
    renderWithQuery(<InvoiceMessageDialog sale={SALE} onClose={() => undefined} onPdf={() => undefined} />);
    expect(await href("Open WhatsApp")).toBe("https://wa.me/?text=This is your invoice INV-7");
    expect(screen.getByText(/no complete WhatsApp number/)).toBeTruthy();
    expect(arabicShown()).toEqual([]);
  });
});
