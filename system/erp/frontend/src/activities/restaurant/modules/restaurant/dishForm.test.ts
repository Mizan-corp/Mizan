import { expect, it } from "vitest";
import { dishBody, dishProblems, newGroup, openDish, row } from "./dishForm";
import type { Dish, Menu } from "./setupApi";

const koshary: Dish = {
  id: "d1", name: "كشري", name_en: null, section_id: "s1", price: "45.00", made_here: true, sold_out: false, station_id: null, image_url: null, is_demo: false,
  sizes: [{ id: "z1", name: "صغير", price: "45.00" }, { id: "z2", name: "كبير", price: "75.50" }], groups: ["g1"],
};
const menu: Menu = {
  sections: [{ id: "s1", name: "أطباق", name_en: null }], dishes: [koshary], top: [],
  groups: [{ id: "g1", name: "إضافات", pick: "any", dishes: ["d1"], choices: [{ id: "c1", name: "تقلية", price: "10.00" }, { id: "c2", name: "من غير بصل", price: "0.00" }] }],
};

it("opens as a person would have written it, and saves the same dish", () => {
  const form = openDish(koshary, menu);
  expect(form.sizes.map((s) => s.price)).toEqual(["45", "75.50"]);
  expect(form.groups[0].rows.map((r) => r.price)).toEqual(["10", ""]);
  expect(dishProblems(form)).toEqual([]);
  expect(dishBody(form, "b1", false)).toEqual({
    name: "كشري", section: "أطباق", made_here: true, price: null,
    sizes: [{ id: "z1", name: "صغير", price: "45.00" }, { id: "z2", name: "كبير", price: "75.50" }],
    groups: [{ id: "g1", name: "إضافات", pick: "any", choices: [{ id: "c1", name: "تقلية", price: "10.00" }, { id: "c2", name: "من غير بصل", price: "0" }] }],
  });
});

it("reads «33,5» as 33.50 and never guesses", () => {
  const form = { ...openDish(koshary, menu), sizes: [], groups: [], price: "٣٣,٥" };
  expect(dishBody(form, "b1", true)).toMatchObject({ price: "33.50", station: { branch_id: "b1", station_id: null } });
  expect(dishProblems({ ...form, price: "33x" })).toEqual(["السعر بالأرقام"]);
  expect(dishProblems({ ...form, price: "" })).toEqual([]); // no price yet: on the menu, but it can't be ordered
});

it("says what a size or an addition still needs", () => {
  const form = openDish(koshary, menu);
  expect(dishProblems({ ...form, sizes: [row("صغير", "0"), row("صغير", "60")] })).toEqual(["اسم وسعر كل حجم", "اسم مختلف لكل حجم"]);
  expect(dishProblems({ ...form, groups: [newGroup("one", " ")] })).toEqual(["اسم المجموعة", "اسم كل إضافة"]);
  expect(dishProblems({ ...form, groups: [{ ...newGroup("any", "إضافات"), rows: [row("دقة", "5x")] }] })).toEqual(["سعر الإضافة بالأرقام"]);
});
