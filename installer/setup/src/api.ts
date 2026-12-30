/**
 * The wizard's link to Mizan Setup (Rust). Outside Tauri (a normal browser, for
 * design work) a simulated install runs instead.
 */
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

export interface Licence {
  lid: string;
  mode: "desktop" | "lan";
  plan: string;
  valid_until: string;
  workspace: { id: string; name: string; slug: string | null; sector: string };
  owner: { login: string; full_name: string } | null;
}

export interface SetupInfo {
  version: string;
  platform: "windows" | "linux";
  is_admin: boolean;
  install_dir: string;
  found: { key: string; source: "stamp" | "file" | "downloads" | "clipboard"; file: string | null } | null;
  licence: Licence | null;
  installed: { mode: "desktop" | "lan"; http_port: number; tls: boolean; data_dir: string } | null;
  /** The version whose program is here. null with `installed`: only the data an uninstall kept. */
  installed_version: string | null;
  running: boolean;
  has_payload: boolean;
}

export interface Progress {
  step: string;
  status: "running" | "progress" | "done" | "skipped" | "error";
  message?: string;
  done?: number;
  total?: number;
  /** With an error while updating: the version that is back as it was. */
  kept?: string;
  /** With an error: what the wizard says it with (reasons.ts). `message` is the English for support. */
  why?: string | null;
  /** With an error: Mizan is installed as it was, and isn't running. */
  stopped?: boolean;
  [k: string]: unknown;
}

export interface Summary {
  url: string;
  mode: "desktop" | "lan";
  workspace: string;
  admin: string | null;
  addresses: string[];
  ca_certificate: string | null;
  data_dir: string;
  /** Set when Setup updated the Mizan that was here. */
  updated_from?: string;
  version?: string;
}

export interface InstallOptions {
  licence: string;
  admin_password: string;
  admin_username?: string;
  install_dir: string;
  port?: number;
  demo: boolean;
  extra_args?: string[];
}

export const IN_TAURI = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

// ─── Simulation (browser only) ─────────────────────────────────────────────

const sample: Licence = {
  lid: "demo",
  mode: (new URLSearchParams(location.search).get("mode") as "lan") ?? "desktop",
  plan: "pro",
  valid_until: new Date(Date.now() + 360 * 86400_000).toISOString(),
  workspace: { id: "x", name: "صيدلية الأمل", slug: "al-amal", sector: "pharmacy" },
  owner: { login: "nour", full_name: "نور حسن" },
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** ?installed=1.0.4 plays a computer that has Mizan, &fails=no_answer (a `why`) an update that goes back. */
const played = new URLSearchParams(location.search);
const FAILS_AT: Record<string, string> = { backup: "backup", in_use: "replace", database: "database" };

async function simulate(options: InstallOptions, onProgress: (p: Progress) => void): Promise<Summary> {
  for (let i = 0; i <= 10; i++) {
    onProgress({ step: "extract", status: i === 0 ? "running" : "progress", done: i * 120, total: 1200 });
    await sleep(120);
  }
  onProgress({ step: "extract", status: "done" });
  const was = options.admin_password ? null : played.get("installed");
  for (const step of was ? ["check", "backup", "replace", "database", "start"] : ["check", "prepare", "database", "workspace", "network", "service", "start"]) {
    onProgress({ step, status: "running" });
    await sleep(step === "workspace" ? 1400 : 500);
    const why = played.get("fails");
    if (was && why && step === (FAILS_AT[why] ?? "start")) {
      const message = `The update to 1.0.5 didn't go through, and Mizan ${was} is back as it was. (${why})`;
      onProgress({ step, status: "error", message, kept: why === "not_restored" ? undefined : was, why, stopped: played.has("stays-off") });
      throw new Error(message);
    }
    onProgress({ step, status: sample.mode === "desktop" && step === "network" ? "skipped" : "done" });
  }
  const lan = sample.mode === "lan";
  return {
    url: lan ? "https://mizan.local" : "http://localhost:47800",
    mode: sample.mode,
    workspace: sample.workspace.name,
    admin: "nour",
    addresses: lan ? ["https://192.168.1.20", "https://mizan.local"] : [],
    ca_certificate: lan ? "C:\\ProgramData\\Mizan\\tls\\mizan-ca.crt" : null,
    data_dir: "C:\\ProgramData\\Mizan",
    ...(was ? { updated_from: was, version: "1.0.5" } : {}),
  };
}

// ─── API ───────────────────────────────────────────────────────────────────

export async function setupInfo(): Promise<SetupInfo> {
  if (!IN_TAURI) {
    const found = new URLSearchParams(location.search).get("nolicence") === null;
    return {
      version: "1.0.5",
      platform: "windows",
      is_admin: false,
      install_dir: "C:\\Program Files\\Mizan",
      found: found ? { key: "MZN1.demo.demo", source: "downloads", file: "Mizan-al-amal.mzn" } : null,
      licence: found ? sample : null,
      installed: played.has("installed") ? { mode: sample.mode, http_port: 47800, tls: sample.mode === "lan", data_dir: "C:\\ProgramData\\Mizan" } : null,
      installed_version: played.get("installed"),
      running: !played.has("stopped"),
      has_payload: true,
    };
  }
  return invoke<SetupInfo>("setup_info");
}

export async function readLicence(input: { text?: string; path?: string }): Promise<{ key: string; licence: Licence }> {
  if (!IN_TAURI) {
    if (!input.text?.includes("MZN1.")) throw new Error("هذا ليس مفتاح ترخيص ميزان. انسخه من لوحة المالك (زر «تنزيل»).");
    return { key: input.text, licence: sample };
  }
  return invoke("read_licence", { text: input.text ?? null, path: input.path ?? null });
}

export async function runInstall(options: InstallOptions, onProgress: (p: Progress) => void): Promise<Summary> {
  if (!IN_TAURI) return simulate(options, onProgress);
  const unlisten = await listen<Progress>("install-progress", (e) => onProgress(e.payload));
  try {
    return await invoke<Summary>("run_install", { options });
  } finally {
    unlisten();
  }
}

export async function openMizan(url: string, desktop: boolean): Promise<void> {
  if (!IN_TAURI) {
    window.open(url, "_blank");
    return;
  }
  await invoke("open_mizan", { url, desktop });
}

export async function openPath(path: string): Promise<void> {
  if (IN_TAURI) await invoke("open_path", { path });
}

export async function pickLicenceFile(): Promise<string | null> {
  if (!IN_TAURI) return null;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const picked = await open({ multiple: false, filters: [{ name: "Mizan licence", extensions: ["mzn", "txt"] }] });
  return typeof picked === "string" ? picked : null;
}
