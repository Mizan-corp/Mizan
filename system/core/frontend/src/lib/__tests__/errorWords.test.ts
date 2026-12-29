import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, downloadExport, DocumentError } from "../api";
import { errorWords, refusalInEnglish, translateRefusalsWith } from "../errorWords";

const answer = (status: number, body: unknown) => new Response(typeof body === "string" ? body : JSON.stringify(body),
  { status, headers: { "content-type": typeof body === "string" ? "text/html" : "application/json" } });
const failing = async (call: Promise<unknown>) => (await call.catch((e: unknown) => e)) as ApiError;
const fetched = vi.fn();
const page = { documentElement: { lang: "ar" }, cookie: "" };
beforeEach(() => { vi.stubGlobal("fetch", fetched); vi.stubGlobal("document", page); vi.stubGlobal("window", { location: { origin: "https://x.test" } }); page.documentElement.lang = "ar"; });
afterEach(() => { vi.unstubAllGlobals(); fetched.mockReset(); translateRefusalsWith(() => undefined); });

describe("a failed request's message", () => {
  it.each([
    ["a fault of the server's", 500, { detail: "error" }, "المشكلة من عندنا"],
    ["a fault that carries its own text", 500, { detail: "فشل: SELECT * FROM users" }, "المشكلة من عندنا"],
    ["a gateway's page", 502, "<html>Bad gateway</html>", "مش عارفين نوصل لميزان"],
    ["the framework's English", 404, { detail: "Not Found" }, "ده مش موجود دلوقتي"],
    ["the validator's English", 422, { detail: [{ type: "missing", loc: ["body", "qty"], msg: "Field required" }] }, "فيه خانة مكتوبة غلط"],
    ["a refusal written for the person", 409, { detail: "الشهر ده مقفول" }, "الشهر ده مقفول"],
    ["a check of ours in a value", 422, { detail: [{ type: "value_error", msg: "Value error, الرقم ناقص" }] }, "الرقم ناقص"],
    ["a service that is off, said by us", 503, { detail: "إرسال البريد غير متاح" }, "إرسال البريد غير متاح"],
  ])("is a plain sentence for %s", async (_, status, body, words) => {
    fetched.mockResolvedValue(answer(status, body));
    const e = await failing(api.get("/x"));
    expect(e.message).toContain(words);
    expect(e.message).not.toMatch(/[A-Za-z]|\d{3}/);
  });

  it("keeps what came back, the status and the code, for a log and for code that decides", async () => {
    fetched.mockResolvedValue(answer(403, { detail: "licence", code: "licence_read_only" }));
    expect(await failing(api.get("/x"))).toMatchObject({ status: 403, code: "licence_read_only", raw: "licence", body: { detail: "licence" } });
    fetched.mockRejectedValue(new TypeError("Failed to fetch"));
    expect(await failing(api.post("/x"))).toMatchObject({ status: 0, raw: "TypeError: Failed to fetch", message: "مش عارفين نوصل لميزان. اتأكد من النت وجرّب تاني." });
  });

  it("is the same for a download", async () => {
    fetched.mockResolvedValue(answer(500, { detail: "boom" }));
    const e = await failing(downloadExport("/x"));
    expect(e).toBeInstanceOf(DocumentError);
    expect(e).toMatchObject({ status: 500, raw: "boom" });
    expect(e.message).toContain("المشكلة من عندنا");
  });
});

describe("in English", () => {
  it("translates a refusal, with what it fills in, and says the status's sentence when nobody has", () => {
    expect(errorWords(400, { detail: "تجاوز حد الائتمان (الحد: 500, المتبقي: 20)" }, true)).toBe("This is over the customer's credit limit (limit: \u2068500\u2069, left: \u206820\u2069).");
    expect(errorWords(400, { detail: "المخزون غير كافي لـ ماوس (المتاح 8 علب، و3 علب صلاحيتها منتهية)" }, true)).toBe("There isn't enough stock of \u2068ماوس\u2069 to sell.");
    expect(errorWords(409, { detail: "الشهر ده مقفول" }, true)).toMatch(/^This can't be done now/);
    expect(errorWords(409, { detail: "السعر اتغيّر", detail_en: "The price changed" }, true)).toBe("The price changed");
    expect(errorWords(404, { detail: "Not Found" }, true)).toMatch(/^This isn't here any more/);
  });

  it("keeps the server's own words when the screen asks about them and nobody has translated them", () => {
    expect(errorWords(409, { detail: "التذكرة من غير فاتورة. تسلّمها كده؟" }, true)).toBe("التذكرة من غير فاتورة. تسلّمها كده؟");
    expect(errorWords(409, { detail: "التذكرة من غير فاتورة.", code: "not_billed" }, true)).toBe("التذكرة من غير فاتورة.");
    expect(errorWords(400, { detail: "الشهر ده مقفول.", can_date_today: true }, true)).toBe("الشهر ده مقفول.");
    expect(errorWords(409, { detail: "الشهر ده مقفول.", can_date_today: false }, true)).toMatch(/^This can't be done now/);
    expect(errorWords(409, { detail: "من غير فاتورة", detail_en: "No invoice", code: "not_billed" }, true)).toBe("No invoice");
  });

  it("says a warning about a patient, and an expense's other way out", () => {
    const allergy = "تحذير دوائي: المريض لديه حساسية مسجلة تتطابق مع الدواء (Penicillin). يرجى تفعيل التجاوز الطبي بعد مراجعة الطبيب المعالج.";
    expect(errorWords(400, { detail: allergy }, true)).toBe(allergy);
    expect(errorWords(400, { detail: "المصروف «إيجار» من شهر 2026-10، وهو مغلق، فمش هيتعتمد بتاريخه. سجّله بتاريخ النهارده، وتاريخه الأصلي هيفضل مكتوب في الملاحظات.", can_date_today: true }, true)).toContain("Record it as of today");
  });

  it("asks the app's own table too", () => {
    expect(refusalInEnglish("كلمة من الشاشة")).toBeUndefined();
    translateRefusalsWith((ar) => (ar === "كلمة من الشاشة" ? "A word of the screen's" : undefined));
    expect(refusalInEnglish("كلمة من الشاشة")).toBe("A word of the screen's");
  });
});
