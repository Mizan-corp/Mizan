// @vitest-environment jsdom
// What a workspace has is what the server says is installed (PLAN E1-08). The store also said yes to a
// list of modules per sector, whether installed or not, so an owner who removed one still got its
// screen and its app tile. Most of the list's ids were no module at all.
import { beforeEach, describe, expect, it } from "vitest";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "./modules";

const has = (id: string) => useModulesStore.getState().hasModule(id);

beforeEach(() => {
  useAuth.setState({ tenant: { id: "t1", name: "x", slug: "x", sector: "restaurant" } as never });
  useModulesStore.setState({ activeModules: ["core", "pos", "inventory"] });
});

describe("hasModule", () => {
  it("is what the workspace has installed", () => {
    expect(has("pos")).toBe(true);
    expect(has("core")).toBe(true);
    expect(has("")).toBe(true); // a screen of no module
    expect(has("purchases")).toBe(false);
  });

  it.each([
    ["restaurant", "restaurant"], ["restaurant", "kitchen_kds"], ["healthcare", "healthcare_clinic"],
    ["pharmacy", "pharmacy"], ["school", "school"], ["hotel", "hospitality"], ["wholesale", "wholesale"],
  ])("a %s without the %s module doesn't have it", (sector, id) => {
    useAuth.setState({ tenant: { id: "t1", name: "x", slug: "x", sector } as never });
    expect(has(id)).toBe(false);
    useModulesStore.setState({ activeModules: ["core", id] });
    expect(has(id)).toBe(true);
  });

  it("still knows the clinic by its old id", () => {
    useModulesStore.setState({ activeModules: ["healthcare_clinic"] });
    expect(has("clinic")).toBe(true);
    useModulesStore.setState({ activeModules: ["clinic"] });
    expect(has("healthcare_clinic")).toBe(true);
  });
});
