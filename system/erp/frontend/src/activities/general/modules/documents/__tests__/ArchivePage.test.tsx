// @vitest-environment jsdom
// The archive names every kind of document, in the screen's language, and asks the server for a kind by its own word.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));

import { useI18nStore } from "@/i18n";
import { DOCUMENT_KINDS } from "@/lib/documentKinds";
import ArchivePage from "../screens/ArchivePage";

const KINDS = Object.keys(DOCUMENT_KINDS);
const open = (locale: "ar" | "en", types = KINDS) => {
  useI18nStore.setState({ locale });
  document.documentElement.lang = locale;
  api.get.mockImplementation(async (path: string) => (path === "/archive" ? types.map((doc_type, n) => ({ id: `${n}`, doc_number: `D-${n}`, doc_type, created_at: "2026-12-29T10:00:00Z" })) : []));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ArchivePage /></QueryClientProvider>);
};
afterEach(() => { cleanup(); api.get.mockReset(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("the archive", () => {
  it.each(["ar", "en"] as const)("names every kind, in the list and in the filter (%s)", async (locale) => {
    open(locale);
    await screen.findByText("D-0");
    const page = document.body.textContent!;
    for (const kind of KINDS) {
      expect(screen.getAllByText(DOCUMENT_KINDS[kind]![locale]).length).toBeGreaterThanOrEqual(2);
      expect(page).not.toContain(kind === "quotation" || kind === "other" ? "_" : kind);
    }
    if (locale === "en") expect(page).not.toMatch(/[\u0600-\u06ff]/);
  });

  it("a return is one of the kinds to look for", async () => {
    open("ar", ["sale_return"]);
    await screen.findByText("D-0");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "sale_return" } });
    await waitFor(() => expect(api.get).toHaveBeenLastCalledWith("/archive", expect.objectContaining({ doc_type: "sale_return" })));
  });

  it("a kind this screen doesn't know yet is a document, never the software's word", async () => {
    open("en", ["made_up_kind"]);
    await screen.findByText("D-0");
    expect(document.body.textContent).not.toContain("made_up_kind");
    expect(screen.getAllByText("Document").length).toBeGreaterThan(1);
  });

  it("says it files by itself only while it is really empty; a search that finds nothing says what to try", async () => {
    open("ar", []);
    const byItself = "كل عملية بيع أو شراء أو صرف تؤرشف تلقائياً", tryOther = "جرّب رقم تاني أو نوع تاني.";
    await screen.findByText(byItself);
    expect(screen.queryByText(tryOther)).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "ZZZ" } });
    await screen.findByText(tryOther);
    expect(screen.queryByText(byItself)).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "" } });
    await screen.findByText(byItself);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "quotation" } });
    await screen.findByText(tryOther);
  });
});
