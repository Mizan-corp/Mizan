// @vitest-environment jsdom
// The page of a module that is off, in English: all of it, with only the words the page itself brings.
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";

const who = vi.hoisted(() => ({ may: true }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "u1" }, tenant: null, can: () => who.may });
  return { useAuth: Object.assign((pick: (s: ReturnType<typeof state>) => unknown) => pick(state()), { getState: state }) };
});

import { ModuleOff } from "./ModuleOff";

beforeEach(() => useI18nStore.setState({ locale: "en" }));
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });

it.each([[true, "You can turn it on under “How you work”.", ["How you work"]], [false, "Ask the shop’s owner to turn it on.", []]])(
  "says it in English (may turn it on: %s), and links to the modules only then", (may, says, buttons) => {
    who.may = may;
    render(<MemoryRouter><ModuleOff /></MemoryRouter>);
    expect(screen.getByRole("heading").textContent).toBe("This part is off");
    expect(screen.getByText(says)).toBeTruthy();
    expect(screen.queryAllByRole("button").map((b) => b.textContent)).toEqual(buttons);
    expect(arabicShown()).toEqual([]);
  });
