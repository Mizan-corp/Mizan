// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { createRepairsClient, RepairsError } from "./api";

const AR = "العميل وافق على السعر ولسه مفيش فاتورة للإصلاح ده.";
const EN = "The customer agreed to the price and this repair has no invoice yet.";

describe("what the server refuses", () => {
  afterEach(() => { vi.unstubAllGlobals(); document.documentElement.lang = ""; });

  it.each([["ar", AR], ["en", EN]])("is said in the page's language (%s), with its code", async (lang, words) => {
    document.documentElement.lang = lang;
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: AR, detail_en: EN, code: "not_billed" }), { status: 409 })));
    const err = await createRepairsClient({ baseUrl: "/api" }).setStage("t1", { stage: "delivered", public_note: null, internal_note: null }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(RepairsError);
    expect(err).toMatchObject({ message: words, code: "not_billed", status: 409 });
  });
});
