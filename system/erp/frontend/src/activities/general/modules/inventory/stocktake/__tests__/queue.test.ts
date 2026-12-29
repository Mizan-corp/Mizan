import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import * as api from "../api";
import { forgetRefused, keep, sendQueue, useQueue } from "../queue";

vi.mock("../api", async (real) => ({ ...(await real<typeof api>()), send: vi.fn() }));
const send = vi.mocked(api.send);

const scan = (product_id: string, user_id = "ahmed") =>
  keep({ stocktake_id: "s1", user_id, product_id, op: "add", qty: "1", round: 1 } as Parameters<typeof keep>[0]);
const ids = () => useQueue.getState().entries.map((e) => e.id);
const answer = (saved: string[], refused: { id: string; reason: string }[] = []) =>
  ({ saved, refused }) as unknown as api.Sent;

beforeEach(() => {
  send.mockReset();
  useQueue.setState({ entries: [], error: null });
});

describe("what this device counted", () => {
  it("leaves only when the server names it, and the rest is sent again", async () => {
    scan("a");
    scan("b");
    const [first, second] = ids();
    send.mockResolvedValueOnce(answer([first])).mockResolvedValueOnce(answer([]));
    await sendQueue("ahmed", () => {});
    expect(ids()).toEqual([second]);
    expect(send.mock.calls[1][1].map((e) => e.id)).toEqual([second]);
  });

  it("keeps the same id after a lost answer, so the server counts it once", async () => {
    scan("a");
    const [id] = ids();
    send.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(answer([id]));
    await sendQueue("ahmed", () => {});
    expect(ids()).toEqual([id]);
    await sendQueue("ahmed", () => {});
    expect(send.mock.calls.map((c) => c[1][0].id)).toEqual([id, id]);
    expect(ids()).toEqual([]);
  });

  it("keeps a refused one with its reason, and doesn't send it again", async () => {
    scan("a");
    const [id] = ids();
    send.mockResolvedValueOnce(answer([], [{ id, reason: "gone" }]));
    await sendQueue("ahmed", () => {});
    await sendQueue("ahmed", () => {});
    expect(send).toHaveBeenCalledTimes(1);
    expect(useQueue.getState().entries[0].refused).toBe("gone");
    forgetRefused("s1");
    expect(ids()).toEqual([]);
  });

  it("sends only what this person counted", async () => {
    scan("a", "mona");
    await sendQueue("ahmed", () => {});
    expect(send).not.toHaveBeenCalled();
  });

  it("keeps everything and says why when the server turns the request away", async () => {
    scan("a");
    send.mockRejectedValueOnce(new ApiError(403, "مالكش صلاحية تعدّ هنا", { detail: "مالكش صلاحية تعدّ هنا" }));
    await sendQueue("ahmed", () => {});
    expect(ids()).toHaveLength(1);
    expect(useQueue.getState().error).toBe("مالكش صلاحية تعدّ هنا");
  });
});
