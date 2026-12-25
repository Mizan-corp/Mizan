// @vitest-environment jsdom
// Changing the owner's email (security, 2026-12-25): a new address needs the current password and
// waits for its code (resend or withdraw it); the old address's undo link works signed out.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { Owner } from "@app/lib/data";

const state = vi.hoisted(() => ({
  me: null as unknown as Owner,
  updateMe: vi.fn(),
  cancelPendingEmail: vi.fn(),
  sendEmailCode: vi.fn(),
  undoEmailChange: vi.fn(),
}));

vi.mock("@app/lib/data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/lib/data")>()),
  useMe: () => ({ data: state.me }),
  useAction: (fn: (v: unknown) => Promise<unknown>) => ({ mutateAsync: fn, isPending: false }),
  actions: {
    updateMe: state.updateMe,
    cancelPendingEmail: state.cancelPendingEmail,
    sendEmailCode: state.sendEmailCode,
    verifyEmail: vi.fn(),
    changePassword: vi.fn(),
    undoEmailChange: state.undoEmailChange,
  },
}));

import Account from "./Account";
import EmailUndo, { undoToken } from "./EmailUndo";

const base: Owner = {
  id: "o1", login: "mona", full_name: "منى", email: "mona@old.example", email_verified: true, pending_email: null,
  email_service: true, phone: null, tour_done: true, created_at: null,
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function renderAccount(me: Owner) {
  state.me = me;
  render(<MemoryRouter><Account /></MemoryRouter>);
  return screen.getByDisplayValue(me.email ?? "").closest("form")!;
}

describe("the profile's email", () => {
  it("asks for the current password before a new address is sent", async () => {
    state.updateMe.mockResolvedValue({ ...base, pending_email: "mona@new.example" });
    const form = renderAccount(base);
    expect(within(form).queryByLabelText("كلمة المرور الحالية")).toBeNull();

    fireEvent.change(within(form).getByDisplayValue("mona@old.example"), { target: { value: "mona@new.example" } });
    const save = within(form).getByRole("button", { name: "حفظ" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(form).getByLabelText("كلمة المرور الحالية"), { target: { value: "secret123" } });
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(state.updateMe).toHaveBeenCalledWith(
      expect.objectContaining({ email: "mona@new.example", current_password: "secret123" })));
  });

  it("saves the name with the session alone and never sends the password", async () => {
    state.updateMe.mockResolvedValue({ ...base, full_name: "منى علي" });
    const form = renderAccount(base);
    fireEvent.change(within(form).getByDisplayValue("منى"), { target: { value: "منى علي" } });
    fireEvent.click(within(form).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(state.updateMe).toHaveBeenCalled());
    expect(state.updateMe.mock.calls[0][0]).not.toHaveProperty("current_password");
  });

  it("shows the pending address waiting for its code, with resend and cancel", async () => {
    state.sendEmailCode.mockResolvedValue({ ok: true, to: "m***@new.example" });
    state.cancelPendingEmail.mockResolvedValue(base);
    renderAccount({ ...base, pending_email: "mona@new.example" });

    expect(screen.getByText("بانتظار التأكيد")).toBeTruthy();
    expect(screen.getAllByText("mona@new.example").length).toBeGreaterThan(0);
    expect(screen.getByText(/بريدك المعتمد حتى تؤكد الجديد/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "أرسل رمزًا جديدًا" }));
    await waitFor(() => expect(state.sendEmailCode).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "إلغاء التغيير" }));
    await waitFor(() => expect(state.cancelPendingEmail).toHaveBeenCalled());
  });
});

describe("the undo link", () => {
  it("reads its token from the fragment", () => {
    expect(undoToken("#t=abc.def")).toBe("abc.def");
    expect(undoToken("")).toBe("");
  });

  it("undoes only when asked, then sends the owner to choose a new password", async () => {
    window.location.hash = "#t=tok.sig";
    state.undoEmailChange.mockResolvedValue({ ok: true, email: "m***@old.example", login: "mona", new_password_needed: true });
    render(<MemoryRouter><EmailUndo /></MemoryRouter>);
    expect(state.undoEmailChange).not.toHaveBeenCalled(); // a mail scanner opening the link changes nothing

    fireEvent.click(screen.getByRole("button", { name: "تراجع عن التغيير" }));
    await waitFor(() => expect(state.undoEmailChange).toHaveBeenCalledWith("tok.sig"));
    expect(await screen.findByText(/عاد بريد حسابك إلى/)).toBeTruthy();
    const next = screen.getByRole("button", { name: "اختر كلمة مرور جديدة" }).closest("a")!;
    expect(next.getAttribute("href")).toBe("/login?forgot=1&login=mona");
  });
});
