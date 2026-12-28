// The clinic's invoice and claim lists printed the server's code («submitted»). Every code it can send has words.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { CLAIM_STATUS, INVOICE_STATUS } from "./statusLabels";

const MODELS = readFileSync(join(__dirname, "../../../../../../../core/backend/app/activities/healthcare/modules/healthcare_clinic/models.py"), "utf8");
const codes = (first: string) => {
  const line = MODELS.split("\n").find((l) => l.includes("status: Mapped[str]") && l.includes(`# ${first}`))!;
  return line.split("#")[1].split(",").map((c) => c.trim());
};

describe("the clinic's statuses", () => {
  it("each have words", () => {
    expect(Object.keys(INVOICE_STATUS)).toEqual(codes("pending, partial"));
    expect(Object.keys(CLAIM_STATUS)).toEqual(codes("submitted, approved"));
    for (const words of [...Object.values(INVOICE_STATUS), ...Object.values(CLAIM_STATUS)]) expect(words).not.toMatch(/[A-Za-z]/);
  });
});
