// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";

const answer = (status: number, body: unknown) => vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })));
afterEach(() => vi.unstubAllGlobals());

describe("what a refused request says", () => {
  it("is the server's own words when it sent some", async () => {
    answer(409, { detail: "الفرع فيه وردية مفتوحة" });
    await expect(api.get("/x")).rejects.toMatchObject({ status: 409, message: "الفرع فيه وردية مفتوحة" });
  });

  it.each([[{ detail: "" }], [{ detail: "  " }], [{}]])("is never empty: %j", async (body) => {
    answer(500, body);
    await expect(api.get("/x")).rejects.toMatchObject({ message: expect.stringContaining("المشكلة من عندنا") });
  });
});
