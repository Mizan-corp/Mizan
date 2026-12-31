// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useUiStore } from "@/stores/ui";

const h = vi.hoisted(() => ({ shell: null as string | null }));
vi.mock("@app/lib/nav", () => ({ useRoleScreens: () => ({ data: { shell: h.shell } }) }));

import { useMenuPlace } from "./menuPlace";

afterEach(() => { localStorage.clear(); h.shell = null; });
const place = () => renderHook(() => useMenuPlace()).result.current;

it("is where the person put it, else where their activity starts with it, else at the side", () => {
  useUiStore.setState({ layoutMode: "sidebar" });
  expect(place()).toBe("sidebar");
  h.shell = "topnav";
  expect(place()).toBe("topnav");
  h.shell = "nowhere";
  expect(place(), "one this app doesn't have").toBe("sidebar");
  h.shell = "topnav";
  localStorage.setItem("mizan.layout", "rail");
  useUiStore.setState({ layoutMode: "rail" });
  expect(place()).toBe("rail");
});
