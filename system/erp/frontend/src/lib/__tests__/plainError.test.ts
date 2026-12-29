import { afterEach, expect, it } from "vitest";
import { ApiError, DocumentError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { PlainError, plainError } from "../plainError";

const OURS = "المشكلة من عندنا، مش من عندك. استنى دقيقة وجرّب تاني.", OFFLINE = "مفيش نت. اتأكد منه وجرّب تاني.";
afterEach(() => useI18nStore.setState({ locale: "ar" }));

it.each([
  ["a server's own error", new ApiError(500, "error", { detail: "error" }), OURS],
  ["an answer with no sentence in it", new ApiError(400, "فشل الطلب (400)"), OURS],
  ["the framework's English", new ApiError(404, "Not Found", { detail: "Not Found" }), OURS],
  ["a mistake in our code", new Error("x is undefined"), OURS],
  ["no connection", new ApiError(0, "تعذر الاتصال بالخادم"), OFFLINE],
  ["the browser's own failure", new TypeError("Failed to fetch"), OFFLINE],
  ["a refusal written for the person", new ApiError(403, "مالكش صلاحية هنا", { detail: "مالكش صلاحية هنا" }), "مالكش صلاحية هنا"],
  ["words the page wrote", new PlainError("استنى النت"), "استنى النت"],
  ["a document that didn't open", new DocumentError(0, "تعذر فتح المستند. حاول مرة أخرى."), "تعذر فتح المستند. حاول مرة أخرى."],
])("says %s in plain words", (_, error, words) => expect(plainError(error)).toBe(words));

it("speaks the screen's language, with the server's English when it has it", () => {
  useI18nStore.setState({ locale: "en" });
  expect(plainError(new ApiError(500, "error"))).toBe("The problem is on our side, not yours. Wait a minute and try again.");
  expect(plainError(new ApiError(409, "السعر اتغيّر", { detail: "السعر اتغيّر", detail_en: "The price changed" }))).toBe("The price changed");
});
