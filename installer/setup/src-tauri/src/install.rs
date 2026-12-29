//! The install job: unpack the payload, run `mizan-server install --json`, then
//! (single device) put the Mizan app and its shortcuts in place.
//!
//! A computer that has Mizan keeps it until the new version runs: the payload is unpacked
//! beside it, and that version's `install --over` replaces it as an update does, or puts it
//! back whole. Nothing is ever written over a program that may be running.
//!
//! The wizard runs it in-process, or, on Windows when administrator rights are
//! needed, in an elevated copy of this program that writes progress to a file
//! the wizard follows.

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use crate::embedded::{self, Embedded};

#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct Options {
    pub licence: String,
    pub admin_password: String,
    pub admin_username: Option<String>,
    pub install_dir: String,
    pub port: Option<u16>,
    pub demo: bool,
    /// Development/testing only (hidden in the wizard).
    #[serde(default)]
    pub extra_args: Vec<String>,
}

pub fn server_program(install_dir: &Path) -> PathBuf {
    install_dir.join("server").join(if cfg!(windows) { "mizan-server.exe" } else { "mizan-server" })
}

pub fn app_program(install_dir: &Path) -> PathBuf {
    install_dir.join(if cfg!(windows) { "Mizan.exe" } else { "mizan-app" })
}

pub fn default_install_dir() -> PathBuf {
    if cfg!(windows) {
        PathBuf::from(std::env::var("ProgramFiles").unwrap_or_else(|_| r"C:\Program Files".into())).join("Mizan")
    } else {
        dirs::home_dir().unwrap_or_default().join(".local").join("opt").join("mizan")
    }
}

/// The Mizan this computer has: where its settings say, else in the folder asked for.
pub fn installed(asked: &Path) -> Option<PathBuf> {
    [crate::platform::installed_dir(), Some(asked.to_path_buf())].into_iter().flatten().find(|d| server_program(d).exists())
}

const ADMINISTRATORS: &str = "Mizan is installed on this computer by its administrator";

/// Said instead of installing a second Mizan beside the one the administrator installed.
pub fn not_yours() -> Option<String> {
    crate::platform::installed_by_the_administrator().map(|dir| {
        format!("{ADMINISTRATORS}, in {}. Run Mizan Setup as the administrator to update it (sudo). Nothing was changed.", dir.display())
    })
}

pub fn version_in(dir: &Path) -> Option<String> {
    fs::read_to_string(dir.join("VERSION")).ok().map(|v| v.trim().to_string()).filter(|v| !v.is_empty())
}

/// `mizan-server install --over` ends with this when no install was ever finished here (cli.py).
pub const NOTHING_HERE: i32 = 4;
/// What the wizard gets then, when it hasn't asked for a licence and a password yet.
const UNFINISHED: &str = "unfinished";

/// This version unpacked beside the installed one, app included.
pub struct Beside(PathBuf);

impl Beside {
    pub fn unpack(emb: &Embedded, installed: &Path, progress: impl FnMut(usize, usize)) -> Result<Self, String> {
        let mut name = installed.file_name().unwrap_or_default().to_os_string();
        name.push(".new");
        let beside = Beside(installed.with_file_name(name));
        if beside.0.exists() {
            fs::remove_dir_all(&beside.0).map_err(|e| format!("{}: {e}", beside.0.display()))?; // of a Setup that was cut off
        }
        embedded::extract(emb, &beside.0, progress)?;
        if app_program(installed).exists() {
            embedded::write_program(emb, &app_program(&beside.0)).map_err(|e| format!("Couldn't unpack the Mizan app: {e}"))?;
        }
        Ok(beside)
    }

    pub fn program(&self) -> PathBuf {
        server_program(&self.0)
    }
}

impl Drop for Beside {
    fn drop(&mut self) {
        for _ in 0..20 {
            if fs::remove_dir_all(&self.0).is_ok() || !self.0.exists() {
                return;
            }
            std::thread::sleep(std::time::Duration::from_millis(500)); // Windows keeps a program's file for a moment after it ends
        }
    }
}

#[cfg_attr(not(windows), allow(dead_code))]
pub fn needs_elevation(install_dir: &Path) -> bool {
    if !cfg!(windows) || crate::platform::is_admin() {
        return false;
    }
    if installed(install_dir).is_some() {
        return true; // its service is stopped and started
    }
    // Writable without administrator rights? (e.g. a folder in the user's profile)
    let probe = install_dir.join(".mizan-write-test");
    let ok = fs::create_dir_all(install_dir).and_then(|_| fs::write(&probe, b"")).is_ok();
    let _ = fs::remove_file(&probe);
    !ok
}

/// The word the wizard says an error of this program with (setup/src/reasons.ts). The engine's come with theirs.
fn why(error: &str) -> Option<&'static str> {
    if ["os error 28)", "os error 112)"].iter().any(|full| error.contains(full)) {
        Some("disk")
    } else if error.starts_with(ADMINISTRATORS) {
        Some("administrator")
    } else {
        None
    }
}

/// Run the whole job, sending each progress event (JSON) to `emit`.
pub fn run(emb: &Embedded, opts: &Options, mut emit: impl FnMut(Value)) -> Result<Value, String> {
    let done = job(emb, opts, &mut emit);
    if let Err(e) = &done {
        if let Some(why) = why(e) {
            emit(json!({"step": "install", "status": "error", "why": why, "message": e}));
        }
    }
    done
}

fn job(emb: &Embedded, opts: &Options, mut emit: impl FnMut(Value)) -> Result<Value, String> {
    let dir = PathBuf::from(&opts.install_dir);

    if let Some(why) = not_yours() {
        return Err(why);
    }
    if let Some(there) = installed(&dir) {
        emit(json!({"step": "extract", "status": "running"}));
        let beside = Beside::unpack(emb, &there, |done, total| {
            emit(json!({"step": "extract", "status": "progress", "done": done, "total": total}));
        })?;
        emit(json!({"step": "extract", "status": "done"}));
        match engine(&beside.program(), opts, &["--over"], &mut emit)? {
            Some(summary) => return finish(emb, &there, summary, emit),
            None if opts.licence.trim().is_empty() || opts.admin_password.is_empty() => return Err(UNFINISHED.into()),
            None => {}
        }
    }

    // 1. Unpack
    emit(json!({"step": "extract", "status": "running"}));
    embedded::extract(emb, &dir, |done, total| {
        emit(json!({"step": "extract", "status": "progress", "done": done, "total": total}));
    })?;
    emit(json!({"step": "extract", "status": "done"}));

    // 2. The engine
    let summary = engine(&server_program(&dir), opts, &[], &mut emit)?.ok_or("The installation failed.")?;

    // 3. Single device: the Mizan app and its shortcuts
    finish(emb, &dir, summary, emit)
}

fn finish(emb: &Embedded, dir: &Path, summary: Value, mut emit: impl FnMut(Value)) -> Result<Value, String> {
    if summary["mode"] == "desktop" {
        emit(json!({"step": "shortcuts", "status": "running"}));
        let app = app_program(dir);
        if summary["updated_from"].is_null() || !app.exists() {
            embedded::write_program(emb, &app).map_err(|e| format!("Couldn't install the Mizan app: {e}"))?;
        }
        crate::platform::create_shortcuts(&app);
        emit(json!({"step": "shortcuts", "status": "done"}));
    }
    Ok(summary)
}

/// Run `mizan-server install`, sending on its progress. None: it ended with NOTHING_HERE.
fn engine(program: &Path, opts: &Options, more: &[&str], emit: &mut impl FnMut(Value)) -> Result<Option<Value>, String> {
    let mut args: Vec<String> = vec![
        "install".into(), "--json".into(),
        "--licence-file".into(), "-".into(), // on standard input: see below
    ];
    if let Some(u) = &opts.admin_username {
        if !u.trim().is_empty() {
            args.push(format!("--admin-username={}", u.trim()));
        }
    }
    if let Some(p) = opts.port {
        args.extend(["--port".into(), p.to_string()]);
    }
    if opts.demo {
        args.push("--demo".into());
    }
    args.extend(more.iter().map(|a| a.to_string()));
    args.extend(opts.extra_args.iter().cloned());
    // Development/testing only: e.g. "--app-env development --cloud-url http://localhost:8003".
    if let Ok(extra) = std::env::var("MIZAN_SETUP_EXTRA_ARGS") {
        args.extend(extra.split_whitespace().map(String::from));
    }

    let mut cmd = Command::new(program);
    cmd.args(&args)
        .env("MIZAN_ADMIN_PASSWORD", &opts.admin_password) // neither is on the command line, which others can read
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = cmd.spawn().map_err(|e| format!("Couldn't start the installer engine: {e}"))?;
    if let Some(mut input) = child.stdin.take() {
        let _ = input.write_all(opts.licence.as_bytes()); // closed here; if it ended already, its own error says why
    }
    let stdout = child.stdout.take().unwrap();
    let mut summary = Value::Null;
    let mut last_error: Option<String> = None;
    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
        let Ok(event) = serde_json::from_str::<Value>(&line) else { continue };
        if event["status"] == "error" {
            last_error = event["message"].as_str().map(String::from);
        }
        if event["step"] == "done" {
            summary = event.clone();
        }
        emit(event);
    }
    let stderr = child.stderr.take().map(|s| BufReader::new(s).lines().map_while(Result::ok).collect::<Vec<_>>().join("\n"));
    let status = child.wait().map_err(|e| e.to_string())?;
    if status.code() == Some(NOTHING_HERE) {
        return Ok(None);
    }
    if !status.success() {
        return Err(last_error.or(stderr.filter(|s| !s.is_empty())).unwrap_or_else(|| "The installation failed.".into()));
    }
    Ok(Some(summary))
}

/// Windows: run the job in an elevated copy of this program, following its progress file.
#[cfg(windows)]
pub fn run_elevated(opts: &Options, mut emit: impl FnMut(Value)) -> Result<Value, String> {
    use std::io::{Seek, SeekFrom};
    use std::time::Duration;

    let tmp = std::env::temp_dir().join(format!("mizan-setup-{}", std::process::id()));
    fs::create_dir_all(&tmp).map_err(|e| e.to_string())?;
    let opts_file = tmp.join("options.json");
    let progress_file = tmp.join("progress.jsonl");
    fs::write(&opts_file, serde_json::to_vec(opts).unwrap()).map_err(|e| e.to_string())?;
    fs::write(&progress_file, b"").map_err(|e| e.to_string())?;

    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let handle = crate::platform::spawn_elevated(&exe, &["--elevated-install", &opts_file.display().to_string(), &progress_file.display().to_string()])
        .inspect_err(|e| {
            let _ = fs::remove_file(&opts_file); // refused: the password doesn't stay behind
            emit(json!({"step": "install", "status": "error", "why": "permission", "message": e}));
        })?;

    let mut pos = 0u64;
    let mut summary = Value::Null;
    let mut error: Option<String> = None;
    loop {
        let finished = crate::platform::wait_process(handle, 400);
        if let Ok(mut f) = fs::File::open(&progress_file) {
            let _ = f.seek(SeekFrom::Start(pos));
            let mut reader = BufReader::new(f);
            let mut line = String::new();
            while reader.read_line(&mut line).unwrap_or(0) > 0 {
                if !line.ends_with('\n') {
                    break; // a partial line: read it next time
                }
                pos += line.len() as u64;
                if let Ok(event) = serde_json::from_str::<Value>(line.trim()) {
                    if event["step"] == "done" {
                        summary = event.clone();
                    }
                    if event["status"] == "error" {
                        error = event["message"].as_str().map(String::from);
                    }
                    if event["step"] != "result" {
                        emit(event);
                    }
                }
                line.clear();
            }
        }
        if let Some(code) = finished {
            let _ = fs::remove_file(&opts_file);
            return if code == 0 { Ok(summary) } else { Err(error.unwrap_or_else(|| "The installation failed.".into())) };
        }
        std::thread::sleep(Duration::from_millis(100));
    }
}

/// The elevated side: run the job, writing progress lines to a file.
pub fn elevated_entry(opts_file: &str, progress_file: &str) -> i32 {
    let Ok(raw) = fs::read(opts_file) else { return 2 };
    let Ok(opts) = serde_json::from_slice::<Options>(&raw) else { return 2 };
    let Ok(emb) = embedded::read_self() else { return 2 };
    let mut out = fs::OpenOptions::new().append(true).open(progress_file).ok();
    let mut write = |v: Value| {
        if let Some(f) = out.as_mut() {
            let _ = writeln!(f, "{v}");
            let _ = f.flush();
        }
    };
    match run(&emb, &opts, &mut write) {
        Ok(_) => 0,
        Err(e) => {
            write(json!({"step": "install", "status": "error", "message": e}));
            1
        }
    }
}
