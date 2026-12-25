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

  it("sends no request until the button is pressed", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("no network in tests"));
    try {
      window.location.hash = "#t=tok.sig";
      state.undoEmailChange.mockResolvedValue({ ok: true, email: "m***@old.example", login: "mona", new_password_needed: true });
      render(<MemoryRouter><EmailUndo /></MemoryRouter>);
      await new Promise((r) => setTimeout(r, 20)); // any effect on load has run
      // A mail scanner opening the link changes nothing.
      expect(fetchSpy).not.toHaveBeenCalled();
      expect(state.undoEmailChange).not.toHaveBeenCalled();

      fireEvent.click(screen.getByRole("button", { name: /تراجع عن التغيير/ }));
      await waitFor(() => expect(state.undoEmailChange).toHaveBeenCalledWith("tok.sig"));
      expect(state.undoEmailChange).toHaveBeenCalledTimes(1);
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("says what undoing does, in Arabic and then English, before it is confirmed", () => {
    window.location.hash = "#t=tok.sig";
    const { container } = render(<MemoryRouter><EmailUndo /></MemoryRouter>);
    const ar = container.querySelector<HTMLElement>('div[lang="ar"][dir="rtl"]')!;
    const en = container.querySelector<HTMLElement>('div[lang="en"][dir="ltr"]')!;
    expect(ar && en).toBeTruthy();
    expect(ar.compareDocumentPosition(en) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(ar.querySelectorAll("li")).toHaveLength(3);
    expect(en.querySelectorAll("li")).toHaveLength(3);

    const [ar1, ar2, ar3] = [...ar.querySelectorAll("li")].map((li) => li.textContent ?? "");
    expect(ar1).toMatch(/يُسجَّل خروجك من كل مكان: لوحة المالك وكل مساحات العمل/); // 1. signed out everywhere
    expect(ar2).toMatch(/كلمة مرور جديدة من «نسيت كلمة المرور»، ويصل رمزها إلى ذلك البريد/); // 2. new password, code here
    expect(ar2).toMatch(/الحسابات المرتبطة بفريق ميزان تحتفظ بكلمة مرورها/);
    expect(ar3).toMatch(/لا تعمل حسابات دخولك إلى مساحات العمل حتى تفعل ذلك، لأنها تستخدم كلمة المرور نفسها/); // 3. ERP logins

    const [en1, en2, en3] = [...en.querySelectorAll("li")].map((li) => li.textContent ?? "");
    expect(en1).toMatch(/signed out everywhere: the owner panel and every workspace/);
    expect(en2).toMatch(/set a new password with "Forgot password" \(نسيت كلمة المرور\).*the code goes to that address/);
    expect(en2).toMatch(/accounts linked to the Mizan team keep their password/);
    expect(en3).toMatch(/workspace \(ERP\) logins stop working until then, because they share this password/);

    expect(state.undoEmailChange).not.toHaveBeenCalled();
  });

  it("undoes only when asked, then sends the owner to choose a new password", async () => {
    window.location.hash = "#t=tok.sig";
    state.undoEmailChange.mockResolvedValue({ ok: true, email: "m***@old.example", login: "mona", new_password_needed: true });
    render(<MemoryRouter><EmailUndo /></MemoryRouter>);
    expect(state.undoEmailChange).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /تراجع عن التغيير/ }));
    await waitFor(() => expect(state.undoEmailChange).toHaveBeenCalledWith("tok.sig"));
    expect(await screen.findByText(/عاد بريد حسابك إلى/)).toBeTruthy();
    expect(screen.getByText(/Your account's email is back to/)).toBeTruthy();
    expect(screen.getByText(/Your workspace \(ERP\) logins stay off until you do/)).toBeTruthy();
    const next = screen.getByRole("button", { name: /اختر كلمة مرور جديدة/ }).closest("a")!;
    expect(next.getAttribute("href")).toBe("/login?forgot=1&login=mona");
  });

  it("tells a staff-linked account, in both languages, that its password is unchanged", async () => {
    window.location.hash = "#t=tok.sig";
    state.undoEmailChange.mockResolvedValue({ ok: true, email: "a***@old.example", login: "ops", new_password_needed: false });
    render(<MemoryRouter><EmailUndo /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: /تراجع عن التغيير/ }));
    expect(await screen.findByText(/كلمة مرور هذا الحساب لم تتغير/)).toBeTruthy();
    expect(screen.getByText(/This account's password hasn't changed/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /اختر كلمة مرور جديدة/ })).toBeNull();
  });
});
