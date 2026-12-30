import { expect, it } from "vitest";
import { add, bodyOf, type Draft, mend, step, totalOf } from "./draft";
import type { Dish, Group } from "./setupApi";

const dish = (id: string, more: Partial<Dish> = {}): Dish => ({ id, name: id, name_en: null, section_id: null, price: "45.00", made_here: true, sizes: [], groups: [], sold_out: false, station_id: null, image_url: null, is_demo: false, ...more });
const extras: Group = { id: "g", name: "إضافات", pick: "any", dishes: [], choices: [{ id: "sauce", name: "دقة", price: "5.00" }, { id: "dry", name: "من غير بصل", price: "0.00" }] };
const koshary = dish("koshary", { sizes: [{ id: "s", name: "صغير", price: "45.00" }, { id: "l", name: "كبير", price: "75.00" }], groups: ["g"] });
const empty: Draft = { id: "o", people: 4, lines: [] };
const plain = { size: null, options: [], note: "", qty: 1 };

it("adds the size and the extras to the price, sizes first", () => {
  const { lines: [x] } = add(empty, koshary, [extras], { size: "l", options: ["dry", "sauce"], note: " شطة ", qty: 2 });
  expect(x).toMatchObject({ price: "80.00", options: ["l", "sauce", "dry"], picked: [{ name: "كبير" }, { name: "دقة" }, { name: "من غير بصل" }], note: "شطة", qty: 2 });
  expect(totalOf([x])).toBe("160.00");
});

it("counts the same dish once, and a different one apart", () => {
  const tea = dish("tea");
  let d = add(add(empty, tea, [], plain), tea, [], plain);
  expect(d.lines.map((x) => x.qty)).toEqual([2]);
  d = add(d, tea, [], { ...plain, note: "من غير سكر" });
  expect(d.lines.map((x) => x.qty)).toEqual([2, 1]);
  expect(step(step(d, d.lines[1].id, -1), d.lines[0].id, 1).lines.map((x) => x.qty)).toEqual([3]);
});

it("never changes a line the kitchen may already have", () => {
  const tea = dish("tea");
  const sent: Draft = { ...empty, lines: add(empty, tea, [], plain).lines.map((x) => ({ ...x, tried: true })) };
  expect(step(sent, sent.lines[0].id, 1)).toEqual(sent);
  expect(add(sent, tea, [], plain).lines.map((x) => x.qty)).toEqual([1, 1]);
  expect(bodyOf(sent, "b", "t", null, false).lines[0].id).toBe(sent.lines[0].id);
});

it("leaves out what can't go, and takes a price that changed", () => {
  const d = ["tea", "rice", "fish"].reduce((x, id) => add(x, dish(id), [], plain), empty);
  const [tea, rice, fish] = d.lines;
  const rest = mend(d, [{ id: tea.id, why: "sold_out", name: null, price: null }, { id: rice.id, why: "price", name: null, price: "50.00" }, { id: fish.id, why: "sample", name: null, price: null }]);
  expect(rest.lines.map((x) => [x.name, x.price])).toEqual([["rice", "50.00"], ["fish", "45.00"]]);
});
