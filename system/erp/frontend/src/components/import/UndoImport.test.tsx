// @vitest-environment jsdom
// «تراجع عن الاستيراد»: asked once more before it runs, said clearly when it is no longer possible,
// and listed in the import history.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, post: state.post, put: vi.fn(), postForm: vi.fn() },
}));

import { ImportHistory, UndoImport } from "./UndoImport";
import { ImportDialog } from "./ImportDialog";
import type { ImportBatch, ImportJob } from "./importApi";

const BATCH: ImportBatch = {
  id: "b1", entity: "customers", file_name: "عملاء.xlsx", counts: { created: 20, updated: 2 }, status: "done",
  created_at: "2026-12-23T10:00:00Z", created_by_name: "مدير", undone_at: null, undone_by_name: null, can_undo: true, reasons: [],
};

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  state.get.mockReset();
  state.post.mockReset();
});

describe("UndoImport", () => {
  it("asks first, then undoes, says how far it has got and what it did", async () => {
    const onImported = vi.fn();
    const job: ImportJob = { id: "j1", kind: "undo", status: "running", file_name: "عملاء.xlsx", created_at: "2026-12-31T10:00:00Z", created_by_name: "مدير",
      done: 9, total: 20, result: null, undone: null, error: null };
    let now = job;
    state.get.mockImplementation(async (path: string) => (path.endsWith("/history") ? [BATCH] : path.endsWith("/current") ? { job: null } : now));
    state.post.mockResolvedValue({ ...job, status: "waiting" });
    wrap(<ImportDialog open onClose={() => undefined} path="/customers/import" entity="customers" noun={["العملاء", "Customers"]} onImported={onImported} />);
    await screen.findByText("آخر عمليات الاستيراد");
    fireEvent.click(screen.getByRole("button", { name: /تراجع عن الاستيراد/ }));
    expect(state.post).not.toHaveBeenCalled();
    expect(screen.getByText(/بقيود عكسية في الحسابات. متأكد؟/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "أيوه، اتراجع" }));
    expect(await screen.findByText("بنتراجع عن الاستيراد: 45%")).toBeTruthy();
    expect(state.post).toHaveBeenCalledWith("/customers/import/history/b1/undo/start");
    expect(onImported).not.toHaveBeenCalled();
    now = { ...job, status: "done", undone: { ...BATCH, status: "undone", removed: 20, restored: 2, balances_reversed: 14,
      kept: [{ message: "«عميل»: address اتعدّل بعد الاستيراد، فسيبناه زي ما هو", message_en: "" }] } };
    expect(await screen.findByText("اتلغى الاستيراد", undefined, { timeout: 4000 })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("اتمسح 20 · رجع لما كان 2 · اتلغى 14 رصيد افتتاحي");
    expect(screen.getByRole("status").textContent).toContain("اتعدّل بعد الاستيراد");
    expect(onImported).toHaveBeenCalledTimes(1);
  });

  it("says why it is no longer possible", () => {
    wrap(<UndoImport path="/customers/import" onStart={vi.fn()} batch={{ ...BATCH, can_undo: false,
      reasons: [{ message: "العملاء من الاستيراد ليهم حركات بعده (فواتير أو دفعات أو تسويات): «عميل الدفعة»", message_en: "" }] }} />);
    expect(screen.queryByRole("button", { name: /تراجع/ })).toBeNull();
    expect(screen.getByText(/التراجع مش ممكن/).parentElement!.textContent).toContain("«عميل الدفعة»");
  });

  it("lists the latest imports, an undone one marked", async () => {
    state.get.mockResolvedValue([BATCH, { ...BATCH, id: "b0", status: "undone", can_undo: false, undone_by_name: "محاسب",
                                          reasons: [{ message: "الاستيراد ده اتلغى قبل كده", message_en: "" }] }]);
    wrap(<ImportHistory path="/customers/import" onStart={vi.fn()} />);
    expect(await screen.findByText("آخر عمليات الاستيراد")).toBeTruthy();
    expect(state.get).toHaveBeenCalledWith("/customers/import/history", { limit: 5 });
    expect(screen.getAllByText("عملاء.xlsx")).toHaveLength(2);
    expect(screen.getByRole("button", { name: /تراجع عن الاستيراد/ })).toBeTruthy();
    expect(screen.getByText(/اتلغى — محاسب/)).toBeTruthy();
  });
});
