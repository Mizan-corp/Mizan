// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: { get, post, put: vi.fn() } }));
import OperationsPage from "../screens/OperationsPage";

const doc = (number: string, status: string | null, meta: object = {}, more: object = {}) => ({
  id: number, doc_number: number, doc_type: number.startsWith("REQ") ? "stock_request" : "dispatch_order", status, created_by: "someone", created_at: "2026-12-28T10:00:00Z",
  metadata: { from: "المخزن", to: "المعادي", items: [{}], ...(number.startsWith("DSP") && { transfer_id: `t-${number}` }), ...meta }, ...more,
});
let docs: object[], pages: number;
const grant = (...held: string[]) => useAuth.setState({ user: { id: "me", full_name: "هدى" } as never, can: (p: string) => p.split("|").some((x) => held.includes(x)) });
const speak = (locale: "ar" | "en") => { useI18nStore.setState({ locale }); document.documentElement.lang = locale; };
beforeEach(() => {
  useModulesStore.setState({ activeModules: ["inventory", "operations", "purchases"] }); speak("ar"); docs = []; pages = 1; grant("operations", "operations:cancel", "purchases");
  get.mockImplementation(async (path: string) => {
    if (path === "/operations/") return { items: docs, total: docs.length, page: 1, pages };
    if (path === "/stock/warehouses") return [{ id: "a", name: "المخزن" }, { id: "b", name: "المعادي" }];
    return [];
  });
  post.mockResolvedValue({});
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter><OperationsPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
const row = async (number: string) => (await screen.findByText(number)).closest("li")!;

describe("the stock log", () => {
  it.each([
    ["REQ-1", "pending", {}, "مستني الموافقة"], ["REQ-1", "approved", {}, "بيتجهّز"], ["REQ-1", "fulfilled", {}, "اتبعت"], ["REQ-1", "cancelled", { refused: true }, "اترفض"], ["REQ-1", "cancelled", {}, "اتلغى"],
    ["DSP-1", "sent", {}, "في الطريق"], ["DSP-1", "partly", {}, "وصل جزء"], ["DSP-1", "short", {}, "محتاج قرار"], ["DSP-1", "less", {}, "وصل ناقص"], ["DSP-1", "done", {}, "وصل"], ["DSP-1", "cancelled", {}, "اتلغى"],
  ])("says of %s (%s) what the transfers page says", async (number, status, meta, said) => {
    docs = [doc(number, status, meta)]; show();
    const words = [...(await row(number)).querySelectorAll("span")].map((x) => x.textContent);
    expect(words).toContain(said);
  });

  it("tells whoever asked that the goods were sent to them", async () => {
    docs = [doc("REQ-1", "fulfilled", {}, { created_by: "me" })]; show();
    expect((await row("REQ-1")).textContent).toContain("اتبعت لك");
  });

  it("opens the request or the transfer, and an older document has no page to open", async () => {
    docs = [doc("REQ-1", "pending"), doc("DSP-1", "sent"), doc("DSP-0", "done", { transfer_id: undefined })]; show();
    expect((await row("REQ-1")).querySelector("a")!.getAttribute("href")).toMatch(/\/inventory\/transfers\/requests\/REQ-1$/);
    expect((await row("DSP-1")).querySelector("a")!.getAttribute("href")).toMatch(/\/inventory\/transfers\/t-DSP-1$/);
    expect((await row("DSP-0")).querySelector("a")).toBeNull();
  });

  it("cancels only a transfer that arrived, for who may, and says why when the server refuses", async () => {
    docs = [doc("DSP-1", "done"), doc("DSP-2", "sent"), doc("REQ-1", "pending")];
    post.mockRejectedValue(new ApiError(409, "التحويل ده بيتأكد استلامه. رجّع بضاعته بتحويل جديد.")); show();
    await row("DSP-1");
    const more = screen.getAllByRole("button", { name: /^أوامر تانية/ });
    expect(more.map((b) => b.getAttribute("aria-label"))).toEqual(["أوامر تانية: DSP-1"]);
    fireEvent.click(more[0]); fireEvent.click(await screen.findByRole("menuitem", { name: "الغي التحويل" }));
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "الغيه" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/operations/DSP-1/cancel", {}));
    expect(await screen.findByText("التحويل ده بيتأكد استلامه. رجّع بضاعته بتحويل جديد.")).toBeTruthy();
  });

  it("offers no cancelling without its permission", async () => {
    grant("operations"); docs = [doc("DSP-1", "done")]; show(); await row("DSP-1");
    expect(screen.queryByRole("button", { name: /^أوامر تانية/ })).toBeNull();
  });

  it("asks for the next page", async () => {
    docs = [doc("DSP-1", "done")]; pages = 3; show(); await row("DSP-1");
    fireEvent.click(screen.getByRole("button", { name: "التالي" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("/operations/", { page: 2, page_size: 50 }));
    expect(await screen.findByText("صفحة 2 من 3")).toBeTruthy();
  });

  it("leads to purchases for goods from a supplier, only when that page is there to open", async () => {
    show(); expect((await screen.findByRole("link", { name: "افتح المشتريات" })).getAttribute("href")).toMatch(/\/purchases$/);
    cleanup(); useModulesStore.setState({ activeModules: ["inventory", "operations"] }); show();
    await screen.findByRole("link", { name: "افتح التحويلات" }); expect(screen.queryByRole("link", { name: "افتح المشتريات" })).toBeNull();
    cleanup(); useModulesStore.setState({ activeModules: ["inventory", "operations", "purchases"] }); grant("operations"); show();
    await screen.findByRole("link", { name: "افتح التحويلات" }); expect(screen.queryByRole("link", { name: "افتح المشتريات" })).toBeNull();
  });

  it("has no Arabic of its own in English, or empty, or failed", async () => {
    speak("en"); docs = [doc("REQ-1", "cancelled", { from: "Main", to: "Maadi", refused: true }), doc("DSP-1", "sent", { from: "Main", to: "Maadi" }), doc("GRN-1", "done", { from: undefined }, { doc_type: "goods_receipt" })]; pages = 2;
    const arabic = /[\u0600-\u06ff]/;
    show(); expect((await row("REQ-1")).textContent).toContain("Refused"); expect(document.body.textContent).not.toMatch(arabic);
    expect(screen.getByText("Open purchases")).toBeTruthy();
    cleanup(); docs = []; show(); await screen.findByText("Nothing in the log yet"); expect(document.body.textContent).not.toMatch(arabic);
    cleanup(); get.mockRejectedValue(new ApiError(500, "Something went wrong.")); show(); await screen.findByText("The stock log didn’t open"); expect(document.body.textContent).not.toMatch(arabic);
  });
});
