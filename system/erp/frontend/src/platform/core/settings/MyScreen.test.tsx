// @vitest-environment jsdom
import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useUiStore } from "@/stores/ui";
import type { Work } from "@app/framework/settings/types";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: state }));

import MyAccount from "./MyAccount";
import MyScreen from "./MyScreen";

configure({ asyncUtilTimeout: 10_000 }); // a busy machine needs longer than 1 s
const nothing = () => undefined;
let work: Work | null = null, draw: () => void = nothing;
const onWork = (w: Work | null) => { work = w; draw(); }; // the same one at every drawing, as the frame's is
function Page() {
  const [, count] = useState(0);
  draw = () => count((n) => n + 1);
  return <MyScreen values={{}} set={nothing} problems={{}} path="" onDirty={nothing} onWork={onWork} about={nothing} aboutHelp={nothing} />;
}
const show = (it: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider>{it}</ToastProvider></QueryClientProvider>);

beforeEach(() => {
  localStorage.clear();
  state.get.mockResolvedValue({ menu: [], shell: "topnav" });
  useUiStore.setState({ themeMode: "light", density: "compact", layoutMode: "sidebar", soundMuted: false });
  useAuth.setState({ token: "old", user: { id: "u", username: "mona", full_name: "منى حسن", role: "cashier", acting_role: { id: "r", code: "cashier", name: "كاشير", name_en: "Cashier" } } as never });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("my screen on this device", () => {
  it("changes nothing until it's saved, then this device alone", async () => {
    show(<Page />);
    await waitFor(() => expect((screen.getByRole("radio", { name: "فوق" }) as HTMLInputElement).checked).toBe(true)); // where the activity's work starts with it
    fireEvent.click(screen.getByRole("radio", { name: "غامق" }));
    fireEvent.click(screen.getByRole("radio", { name: "جنب الشاشة" }));
    fireEvent.click(screen.getByRole("switch", { name: "صوت الكاشير" }));
    expect([work?.count, useUiStore.getState().themeMode]).toEqual([3, "light"]);
    await act(() => work!.save());
    expect([useUiStore.getState().themeMode, useUiStore.getState().layoutMode, useUiStore.getState().soundMuted]).toEqual(["dark", "sidebar", true]);
    expect(work).toBeNull();
    expect(state.put).not.toHaveBeenCalled();
  });

  it("forgets what was chosen when it's let go", () => {
    show(<Page />);
    fireEvent.click(screen.getByRole("radio", { name: "English" }));
    act(() => work!.discard());
    expect((screen.getByRole("radio", { name: "العربية" }) as HTMLInputElement).checked).toBe(true);
    expect(useI18nStore.getState().locale).toBe("ar");
  });
});

describe("my account", () => {
  const type = (label: string, text: string) => fireEvent.change(screen.getByLabelText(label), { target: { value: text } });

  it("changes one's own password, and says under which field it's wrong", async () => {
    show(<MyAccount />);
    expect(screen.getByText("كاشير")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "غيّرها" }));
    const save = await screen.findByRole("button", { name: "احفظ" });
    type("كلمة السر دلوقتي", "wrong-one");
    type("كلمة السر الجديدة", "short");
    fireEvent.click(save);
    expect(document.activeElement).toBe(screen.getByLabelText("كلمة السر الجديدة"));
    expect(state.put).not.toHaveBeenCalled();
    type("كلمة السر الجديدة", "Long-enough-9");
    state.put.mockRejectedValueOnce(new ApiError(400, "Current password incorrect"));
    fireEvent.click(save);
    expect((await screen.findByRole("alert")).textContent).toBe("كلمة السر دي مش صح.");
    state.put.mockResolvedValueOnce({ access_token: "new" });
    fireEvent.click(save);
    await waitFor(() => expect(useAuth.getState().token).toBe("new"));
    expect(state.put).toHaveBeenLastCalledWith("/auth/me/password", { current_password: "wrong-one", new_password: "Long-enough-9" });
  });

  it("sends an owner to the owner panel", () => {
    useI18nStore.setState({ locale: "en" });
    useAuth.setState({ user: { ...useAuth.getState().user!, is_owner: true } });
    show(<MyAccount />);
    expect(screen.getByRole("button", { name: "Open the owner panel" }).getAttribute("href")).toContain("/");
    expect(screen.queryByRole("button", { name: "Change it" })).toBeNull();
    expect(document.body.textContent).not.toMatch(/[\u0600-\u06ff]{3}.*كلمة/);
  });
});
