// @vitest-environment jsdom
// The add-ons from outside Mizan: what each reads is said before and after it is installed.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), postForm: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: h }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { PackageReview, type Summary } from "../components/PackageReview";
import Installed from "./Installed";

const SUMMARY: Summary = {
  id: "acme.loyalty", name: "Loyalty", version: "1.0.0", developer: "Acme", description: "", permissions: [], installed_version: null,
  entities: [{ id: "card", name: "Card", fields: 1 }], scopes: [{ id: "customers:read", text: "قراءة العملاء", text_en: "Read customers", new: true }], sends_to: "acme.test",
};
const ADD_ON = { id: "acme.loyalty", name: "Loyalty", version: "1.0.0", developer: "Acme", entities: [], scopes: ["customers:read", "branches:read", "events:sale.confirmed"], sends_to: "acme.test", installed_at: "2026-12-03T10:00:00Z" };
const show = (items: object[] = [ADD_ON]) => {
  h.get.mockImplementation((path: string) => Promise.resolve({ items: path.endsWith("/deliveries") ? [{ id: "1", event: "sale.confirmed", status: "failed", attempts: 3, last_status_code: 500, last_error: null, created_at: "2026-12-04T10:00:00Z" }] : items }));
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><Installed /></ToastProvider></QueryClientProvider>);
};
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("the add-ons", () => {
  it("says what each reads and is told, from whom and since when", async () => {
    const { container } = show();
    await screen.findByText("Loyalty");
    expect(container.textContent).toContain("من Acme، اتركّبت يوم");
    expect(container.textContent).toMatch(/بتقرا: العملاء والفروع\. بتتبلّغ لما: فاتورة تتأكد\. على سيرفر: acme\.test/);
  });

  it("says when there are none, and still installs one from its file, once what it reads is agreed to", async () => {
    show([]);
    expect(await screen.findByText("مفيش إضافات من بره ميزان.")).toBeTruthy();
    h.postForm.mockResolvedValueOnce(SUMMARY).mockResolvedValueOnce(ADD_ON);
    fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "a.mzm")] } });
    const dialog = await screen.findByRole("dialog"), go = within(dialog).getByRole<HTMLButtonElement>("button", { name: "ركّبها" });
    expect(go.disabled).toBe(true);
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(go);
    await waitFor(() => expect(h.postForm).toHaveBeenLastCalledWith("/community/packages/install", expect.any(FormData)));
    expect((h.postForm.mock.lastCall![1] as FormData).get("approved_scopes")).toBe('["customers:read"]');
  });

  it("keeps the records of who changed their mind and pressed that very moment", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "شيل «Loyalty»" }));
    fireEvent.click(await screen.findByRole("radio", { name: /^امسحها خالص/ }));
    h.del.mockResolvedValue({});
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    env.IS_REACT_ACT_ENVIRONMENT = false; // drawn as a browser draws it: what a drawing leaves for after comes later
    await new Promise<void>((done) => {
      const drawn = new MutationObserver(() => {
        const go = screen.queryByRole("button", { name: "شيلها" });
        if (!go) return;
        drawn.disconnect();
        go.click();
        done();
      });
      drawn.observe(document.body, { childList: true, subtree: true, characterData: true });
      screen.getByRole("radio", { name: /^سيبها محفوظة/ }).click();
    });
    env.IS_REACT_ACT_ENVIRONMENT = true;
    await waitFor(() => expect(h.del).toHaveBeenCalledTimes(1));
    expect(h.del.mock.lastCall![0]).not.toContain("delete_records");
  });

  it("makes a key, shows what was sent, and removes it with its records kept, all in English", async () => {
    useI18nStore.setState({ locale: "en" });
    document.documentElement.lang = "en"; // as the app sets it: dates are written by it
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Connection key of “Loyalty”" }));
    h.post.mockResolvedValue({ token: "mzx_1", webhook_secret: "s" });
    fireEvent.click(screen.getByRole("button", { name: "Make a new key" }));
    expect(await screen.findByText("mzx_1")).toBeTruthy();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Delivery log of “Loyalty”" }));
    expect(await screen.findByText("Not delivered")).toBeTruthy();
    expect(screen.getByRole("dialog").textContent).toContain("3 tries · HTTP 500");
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Remove “Loyalty”" }));
    const dialog = await screen.findByRole("dialog");
    expect(arabicShown(document.body)).toEqual([]);
    h.del.mockResolvedValue(undefined);
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(h.del).toHaveBeenCalledWith("/community/modules/acme.loyalty"));
  });
});

it("says what a package has access to in English", () => {
  useI18nStore.setState({ locale: "en" });
  const { container } = render(<PackageReview summary={SUMMARY} agreed={false} onAgree={() => {}} />);
  expect(container.textContent).toContain("Read customers");
  expect(container.textContent).toContain("“Card” records (1 field)");
  expect(arabicShown(container)).toEqual([]);
});
