import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { idb, SALE_QUEUE } from "../deviceStore";

/** A device whose saving a test moves along by hand. As in the browser, a transaction can be aborted
 * until it starts committing; after that abort() throws. */
function device() {
  const on: { oncomplete?: () => void; onabort?: () => void } = {};
  let committing = false;
  const t = Object.assign(on, {
    error: null as unknown,
    objectStore: () => ({ put: () => ({ result: "id" }) }),
    abort: vi.fn(() => {
      if (committing) throw new DOMException("The transaction has finished.", "InvalidStateError");
      on.onabort?.();
    }),
  });
  const db = { transaction: () => t, close: vi.fn() };
  vi.stubGlobal("indexedDB", { open: () => {
    const req: { result: unknown; onsuccess?: () => void } = { result: db };
    queueMicrotask(() => req.onsuccess?.());
    return req;
  } });
  return { t, commit: () => { committing = true; }, complete: () => on.oncomplete?.() };
}

const save = async () => {
  const said = vi.fn();
  idb(SALE_QUEUE, "readwrite", (s) => s.put({ id: "1" })).then(() => said("kept"), (e) => said(e));
  await vi.advanceTimersByTimeAsync(0);
  return said;
};

describe("a sale saved on a slow device", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("is waited for once it is being committed: it may well be kept, so it isn't said not to be", async () => {
    const d = device();
    const said = await save();
    d.commit();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(d.t.abort).toHaveBeenCalled();
    expect(said).not.toHaveBeenCalled();
    d.complete();
    await vi.advanceTimersByTimeAsync(0);
    expect(said).toHaveBeenCalledWith("kept");
  });

  it("is taken back when it isn't written within 5 seconds, and that is said, with a reason", async () => {
    const d = device();
    const said = await save();
    await vi.advanceTimersByTimeAsync(4_900);
    expect(said).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(200);
    expect(d.t.abort).toHaveBeenCalledOnce();
    expect(said).toHaveBeenCalledWith(expect.any(Error));
  });

  it("isn't touched after it was kept", async () => {
    const d = device();
    const said = await save();
    d.commit(); d.complete();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(said).toHaveBeenCalledWith("kept");
    expect(d.t.abort).not.toHaveBeenCalled();
  });
});
