/** What was typed in sign-up, kept in this tab until the workspace exists: going back, or a reload, loses nothing. */
const ACCOUNT = "mizan.owner", SETUP = "mizan.signup", OLD = "vendora.owner";

export interface AccountDraft { full_name: string; username: string; password: string; email: string; phone: string }
export interface SetupDraft {
  step: number; sector: string; company: string; size: string; samples: boolean;
  palette: string; colors: string | null; body: string; display: string;
}

function read<T>(...keys: string[]): Partial<T> {
  try {
    return JSON.parse(keys.map((k) => sessionStorage.getItem(k)).find(Boolean) ?? "{}") ?? {};
  } catch {
    return {};
  }
}

export const accountDraft = () => read<AccountDraft>(ACCOUNT, OLD);
export const keepAccount = (draft: AccountDraft) => sessionStorage.setItem(ACCOUNT, JSON.stringify(draft));
export const setupDraft = () => read<SetupDraft>(SETUP);
export const keepSetup = (draft: SetupDraft) => sessionStorage.setItem(SETUP, JSON.stringify(draft));

/** A picture can't be written there, so the logo is kept only while the page isn't reloaded. */
export const logoDraft: { file: File | null } = { file: null };

export function forgetSignup() {
  for (const key of [ACCOUNT, SETUP, OLD]) sessionStorage.removeItem(key);
  logoDraft.file = null;
}
