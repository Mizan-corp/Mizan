// @vitest-environment jsdom
// A refused value is told in the page's language: never the validator's English or a field's code name.
import { afterEach, expect, it, vi } from "vitest";
import { api, ApiError } from "../api";

const refuse = (detail: unknown) => vi.stubGlobal("fetch", vi.fn(async () =>
  new Response(JSON.stringify({ detail }), { status: 422, headers: { "content-type": "application/json" } })));
const said = async () => (await api.post("/x", {}).catch((e: ApiError) => e)) as ApiError;
afterEach(() => { vi.unstubAllGlobals(); document.documentElement.lang = ""; });

const RAW = [{ type: "decimal_parsing", msg: "Input should be a valid decimal", loc: ["body", "retail_price"] }];

it("says which way to go, and keeps the server's whole answer", async () => {
  refuse(RAW);
  const e = await said();
  expect(e.message).toBe("فيه خانة مكتوبة غلط. راجع اللي كتبته وجرّب تاني.");
  expect(e.body).toEqual({ detail: RAW });
  document.documentElement.lang = "en";
  refuse(RAW);
  expect((await said()).message).toMatch(/^One of the values isn't right/);
});

it("shows a sentence written for the user as it is", async () => {
  refuse([...RAW, { type: "value_error", msg: "Value error, الوصف أطول من 5000 حرف", loc: ["body", "description"] }]);
  expect((await said()).message).toBe("الوصف أطول من 5000 حرف");
});

it("says of a number the server can't read how to write it, in the page's language", async () => {
  const unread = [{ type: "decimal_parsing", msg: "اكتب المبلغ أو الكمية بالأرقام، 33.50 مثلًا.", msg_en: "Write the amount or quantity in digits, for example 33.50." }];
  refuse(unread);
  expect((await said()).message).toBe(unread[0].msg);
  document.documentElement.lang = "en";
  refuse(unread);
  expect((await said()).message).toBe(unread[0].msg_en);
});
