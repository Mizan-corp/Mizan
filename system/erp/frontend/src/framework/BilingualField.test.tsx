// @vitest-environment jsdom
// One form control for a record's Arabic and English (E1-06, ERP-GAPS G5): the two side by side,
// each in its own direction and language, as a line, a paragraph or rich text.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BilingualField, type Bilingual } from "./BilingualField";

afterEach(cleanup);

function Harness({ kind, initial, onChange }: { kind?: "text" | "textarea" | "rich"; initial: Bilingual; onChange: (v: Bilingual) => void }) {
  const [value, setValue] = useState(initial);
  return <BilingualField id="f-cat-name" label="الاسم" required kind={kind} value={value}
                         onChange={(v) => { setValue(v); onChange(v); }} />;
}

describe("BilingualField", () => {
  it("shows Arabic and English side by side, each in its own direction", () => {
    const onChange = vi.fn();
    render(<Harness initial={{ ar: "لابتوبات", en: "" }} onChange={onChange} />);
    const ar = screen.getByLabelText("الاسم بالعربي") as HTMLInputElement;
    const en = screen.getByLabelText("الاسم بالإنجليزي") as HTMLInputElement;
    expect([ar.value, ar.dir, ar.lang, ar.required]).toEqual(["لابتوبات", "rtl", "ar", true]);
    expect([en.dir, en.lang, en.required]).toEqual(["ltr", "en", false]);
    expect(ar.id).toBe("f-cat-name");
    fireEvent.change(en, { target: { value: "Laptops" } });
    expect(onChange).toHaveBeenLastCalledWith({ ar: "لابتوبات", en: "Laptops" });
    expect(screen.getByText("الاسم *")).toBeTruthy();
    expect(screen.getByText(/اختياري/)).toBeTruthy();
  });

  it("writes paragraphs in a textarea", () => {
    render(<Harness kind="textarea" initial={{ ar: "", en: "" }} onChange={vi.fn()} />);
    expect(screen.getByLabelText("الاسم بالعربي").tagName).toBe("TEXTAREA");
    expect(screen.getByLabelText("الاسم بالإنجليزي").tagName).toBe("TEXTAREA");
  });

  it("edits rich text with bold, italic and lists, and reports the markup", () => {
    const onChange = vi.fn();
    render(<Harness kind="rich" initial={{ ar: "سطر أول\nسطر تاني", en: "" }} onChange={onChange} />);
    const ar = screen.getByRole("textbox", { name: "الاسم بالعربي" });
    const en = screen.getByRole("textbox", { name: "الاسم بالإنجليزي" });
    // A description written before the editor (plain text) opens as its paragraphs.
    expect(ar.innerHTML).toBe("<p>سطر أول</p><p>سطر تاني</p>");
    expect([en.getAttribute("dir"), en.getAttribute("lang"), en.getAttribute("contenteditable")]).toEqual(["ltr", "en", "true"]);
    for (const name of ["عريض", "مائل", "قائمة نقاط", "قائمة مرقمة"]) {
      expect(screen.getAllByRole("button", { name })).toHaveLength(2);
    }
    en.innerHTML = "<p>A <strong>light</strong> laptop</p>";
    fireEvent.input(en);
    expect(onChange).toHaveBeenLastCalledWith({ ar: "سطر أول\nسطر تاني", en: "<p>A <strong>light</strong> laptop</p>" });
    // An editor emptied by the owner is empty, not a stray paragraph.
    en.innerHTML = "<p><br></p>";
    fireEvent.input(en);
    expect(onChange).toHaveBeenLastCalledWith({ ar: "سطر أول\nسطر تاني", en: "" });
  });

  it("opens one line typed with no marks as it was typed", () => {
    render(<BilingualField id="d" kind="rich" value={{ ar: "قص &amp; لصق", en: "5 &lt; 10 & up" }} onChange={vi.fn()} />);
    expect(screen.getAllByRole("textbox").map((box) => box.textContent)).toEqual(["قص & لصق", "5 < 10 & up"]);
  });

  it("takes the screen's own names for each language", () => {
    render(<BilingualField id="svc" value={{ ar: "", en: "" }} onChange={vi.fn()}
                           ariaLabels={{ ar: "اسم الخدمة", en: "اسم الخدمة بالإنجليزية" }} />);
    expect(screen.getByLabelText("اسم الخدمة")).toBeTruthy();
    expect(screen.getByLabelText("اسم الخدمة بالإنجليزية")).toBeTruthy();
  });
});
