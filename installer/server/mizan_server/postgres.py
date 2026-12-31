"""The install's private PostgreSQL 16: one cluster in <data>/pg, reachable only
from this machine (127.0.0.1, password auth), never on the network."""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

from mizan_server.layout import EXE, IS_WINDOWS, Config


# Below the ports that Windows (49152 up) and Linux (32768 up) lend to any program that connects somewhere.
DB_PORT = 25432


class PostgresError(RuntimeError):
    why = "database"


def why(e: Exception) -> str | None:
    """The word Mizan Setup says it with (setup/src/reasons.ts), if it has one."""
    full = re.search(r"No space left|Errno 28\b|WinError 112\b", str(e))
    return "disk" if full else getattr(e, "why", None)


def _as_user(cfg: Config, cmd: list[str]) -> list[str]:
    """PostgreSQL refuses to run as root: a root install runs it as its own user."""
    if cfg.run_as and not IS_WINDOWS and os.geteuid() == 0:
        return ["runuser", "-u", cfg.run_as, "--", *cmd]
    return cmd


def _env(cfg: Config, extra: dict | None = None) -> dict[str, str]:
    # PostgreSQL's own folder first, so its programs find its DLLs on Windows.
    path = os.pathsep.join([str(cfg.pgbin), os.environ.get("PATH", "")])
    return {**os.environ, "PATH": path, "LC_ALL": "C", **(extra or {})}


def _failure(name: str, r: subprocess.CompletedProcess) -> str:
    out = (r.stderr or r.stdout or "").strip()[-800:]
    code = r.returncode if r.returncode >= 0 else r.returncode & 0xFFFFFFFF
    hint = " (a DLL is missing: install the Microsoft Visual C++ Redistributable)" if code == 0xC0000135 else ""
    return f"{name} failed (exit code {code:#x}){hint}" + (f": {out}" if out else "")


def _run(cfg: Config, cmd: list[str], *, env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    full_env = _env(cfg, {"PGPASSWORD": cfg.db_password, **(env or {})})
    try:
        r = subprocess.run(_as_user(cfg, cmd), capture_output=True, text=True, encoding="utf-8", errors="replace", env=full_env,
                           creationflags=0x08000000 if IS_WINDOWS else 0)  # CREATE_NO_WINDOW
    except OSError as e:  # e.g. half written: Windows doesn't start it at all
        raise PostgresError(f"{Path(cmd[0]).name} can't run: {e}") from None
    if check and r.returncode != 0:
        raise PostgresError(_failure(Path(cmd[0]).name, r))
    return r


def tool(cfg: Config, name: str) -> str:
    path = cfg.pgbin / f"{name}{EXE}"
    if not path.exists():
        raise PostgresError(f"PostgreSQL isn't installed correctly: {path} is missing")
    return str(path)


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if not IS_WINDOWS:  # there it takes a port another program is using
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 50):
        if port_free(port):
            return port
    raise PostgresError(f"No free port near {preferred}")


def is_initialised(cfg: Config) -> bool:
    return (cfg.pgdata / "PG_VERSION").exists()


def _icacls(path: Path, *grants: str) -> None:
    r = subprocess.run(["icacls", str(path), "/grant", *grants, "/T", "/C", "/Q"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=0x08000000)
    if r.returncode != 0:
        raise PostgresError(f"Couldn't set permissions on {path}: {(r.stdout or r.stderr).strip()[-400:]}")


def grant_windows_access(cfg: Config) -> None:
    """Windows: run as an administrator, PostgreSQL restarts itself without the
    Administrators group. It must still be able to read its programs (otherwise
    Windows reports a missing DLL) and write its data, whatever the folders'
    permissions: Users may read and run pgsql/; this account and SYSTEM (the
    service) get full control of the data."""
    who = subprocess.run(["whoami"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         creationflags=0x08000000).stdout.strip()
    _icacls(cfg.install / "pgsql", "*S-1-5-32-545:(OI)(CI)RX")
    _icacls(cfg.data, "*S-1-5-18:(OI)(CI)F", *([f"{who}:(OI)(CI)F"] if who else []))


def initdb(cfg: Config) -> None:
    cfg.pgdata.mkdir(parents=True, exist_ok=True)
    if cfg.run_as and not IS_WINDOWS and os.geteuid() == 0:
        subprocess.run(["chown", "-R", f"{cfg.run_as}:{cfg.run_as}", str(cfg.data)], check=True)
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".pw", dir=cfg.data) as f:
        f.write(cfg.db_password)
        pwfile = f.name
    if cfg.run_as and not IS_WINDOWS and os.geteuid() == 0:
        subprocess.run(["chown", cfg.run_as, pwfile], check=True)
    try:
        _run(cfg, [tool(cfg, "initdb"), "-D", str(cfg.pgdata), "-U", cfg.db_user, f"--pwfile={pwfile}",
                   "--auth=scram-sha-256", "-E", "UTF8", "--locale=C"])
    finally:
        os.unlink(pwfile)
    conf = cfg.pgdata / "postgresql.conf"
    conf.write_text(conf.read_text(encoding="utf-8") + f"""
# --- Mizan ---
listen_addresses = '127.0.0.1'
port = {cfg.db_port}
unix_socket_directories = ''
max_connections = 60
logging_collector = on
log_directory = 'log'
log_rotation_age = 1d
log_truncate_on_rotation = on
log_filename = 'postgresql-%a.log'
""", encoding="utf-8")


def running(cfg: Config) -> bool:
    return _run(cfg, [tool(cfg, "pg_ctl"), "status", "-D", str(cfg.pgdata)], check=False).returncode == 0


def start(cfg: Config) -> None:
    """Start the database, on another port when its own is taken; `cfg.listening_port` says which."""
    if running(cfg):
        return
    log = cfg.data / "logs" / "postgres-start.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    if cfg.run_as and not IS_WINDOWS and os.geteuid() == 0:
        subprocess.run(["chown", "-R", f"{cfg.run_as}:{cfg.run_as}", str(log.parent)], check=True)
    # Not a pipe: the server inherits pg_ctl's output handles, and on Windows a
    # captured pipe would then never close.
    out_path = cfg.data / "logs" / "pg_ctl.out"
    for _ in range(3):
        port = cfg.db_port if port_free(cfg.db_port) else free_port(DB_PORT)
        elsewhere = [] if port == cfg.db_port else ["-o", f"-p {port}"]
        with open(out_path, "w") as out:
            r = subprocess.run(_as_user(cfg, [tool(cfg, "pg_ctl"), "start", "-D", str(cfg.pgdata), "-l", str(log), "-w", "-t", "90", *elsewhere]),
                               stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               env=_env(cfg), creationflags=0x08000000 if IS_WINDOWS else 0)
        if r.returncode == 0:
            return
        if port_free(port):  # else someone took it in between
            break
    detail = out_path.read_text(encoding="utf-8", errors="replace").strip() or (log.read_text(encoding="utf-8", errors="replace")[-800:] if log.exists() else "")
    raise PostgresError(f"pg_ctl start failed: {detail[-800:]}")


def stop(cfg: Config) -> None:
    if not running(cfg):
        return
    r = _run(cfg, [tool(cfg, "pg_ctl"), "stop", "-D", str(cfg.pgdata), "-m", "fast", "-w", "-t", "60"], check=False)
    if r.returncode != 0 and running(cfg):  # it may have ended by itself in between: its service was closing it
        raise PostgresError(_failure("pg_ctl", r))


def _conn(cfg: Config) -> list[str]:
    return ["-h", "127.0.0.1", "-p", str(cfg.listening_port), "-U", cfg.db_user]


def ensure_database(cfg: Config) -> None:
    r = _run(cfg, [tool(cfg, "psql"), *_conn(cfg), "-d", "postgres", "-tAc",
                   f"SELECT 1 FROM pg_database WHERE datname = '{cfg.db_name}'"])
    if r.stdout.strip() != "1":
        _run(cfg, [tool(cfg, "createdb"), *_conn(cfg), cfg.db_name])


def open_shifts(cfg: Config) -> int:
    return int(_run(cfg, [tool(cfg, "psql"), *_conn(cfg), "-d", cfg.db_name, "-qtAc",
                          "SELECT count(*) FROM shifts WHERE status = 'open'"]).stdout.strip())


def sessions(cfg: Config) -> list[dict]:
    """Who is connected to Mizan's database, and what each is doing; [] when it can't be asked."""
    r = _run(cfg, [tool(cfg, "psql"), *_conn(cfg), "-d", "postgres", "-qtAc",
                   "SELECT coalesce(json_agg(json_build_object('pid', pid, 'state', state, 'wait', wait_event_type, "
                   "'changed', state_change, 'query', left(regexp_replace(query, '\\s+', ' ', 'g'), 160), "
                   "'blocked_by', pg_blocking_pids(pid)) ORDER BY pid), '[]') FROM pg_stat_activity "
                   f"WHERE datname = '{cfg.db_name}' AND backend_type = 'client backend'"],
             env={"PGCONNECT_TIMEOUT": "10"}, check=False)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else []


def end_sessions(cfg: Config, timeout: float = 30) -> None:
    """End every session on Mizan's database and wait until none is left. One that doesn't end when asked
    goes with the server, which is started again. PostgresError when there still is one."""
    count = f"SELECT count(*) FROM pg_stat_activity WHERE datname = '{cfg.db_name}'"

    def left() -> int:
        return int(_run(cfg, [tool(cfg, "psql"), *_conn(cfg), "-d", "postgres", "-qtAc", count]).stdout.strip())

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _run(cfg, [tool(cfg, "psql"), *_conn(cfg), "-d", "postgres", "-qtAc",
                   f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{cfg.db_name}'"])
        if not left():
            return
        time.sleep(0.5)
    _run(cfg, [tool(cfg, "pg_ctl"), "stop", "-D", str(cfg.pgdata), "-m", "immediate", "-w", "-t", "60"])
    start(cfg)
    if n := left():
        raise PostgresError(f"{n} sessions are still connected to the database")


def dump(cfg: Config, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    _run(cfg, [tool(cfg, "pg_dump"), *_conn(cfg), "-Fc", "-f", str(target), cfg.db_name])
    return target


def _change_places(cfg: Config, fresh: str, old: str) -> None:
    """`fresh` becomes Mizan's database and the current one `old`, in one step, whoever is connected.

    Ending the sessions first isn't enough: a server that runs connects again at once. The renaming itself keeps new
    ones out from its start, and waits five seconds for those there are, so they are ended meanwhile."""
    rename = [tool(cfg, "psql"), *_conn(cfg), "-d", "postgres", "-qtA", "-v", "ON_ERROR_STOP=1", "--single-transaction",
              "-c", f'ALTER DATABASE "{cfg.db_name}" RENAME TO "{old}"', "-c", f'ALTER DATABASE "{fresh}" RENAME TO "{cfg.db_name}"']
    with ThreadPoolExecutor(1) as pool:
        done = pool.submit(_run, cfg, rename)
        while not done.done():
            _run(cfg, [tool(cfg, "psql"), *_conn(cfg), "-d", "postgres", "-qtAc",
                       f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{cfg.db_name}'"], check=False)
            wait([done], timeout=0.2)
        done.result()


def restore(cfg: Config, source: Path) -> None:
    """Make the database exactly what the backup holds.

    It is restored beside the current one and takes its name only once it is whole, so a backup that can't
    be read changes nothing. `pg_restore --clean` into the current database can't drop a table that a newer
    version's tables point at: an update that failed after its migrations left the two versions mixed."""
    fresh, old = f"{cfg.db_name}_restoring", f"{cfg.db_name}_replaced"
    for leftover in (fresh, old):  # of a restore that was cut off
        _run(cfg, [tool(cfg, "dropdb"), *_conn(cfg), "--if-exists", "--force", leftover])
    _run(cfg, [tool(cfg, "createdb"), *_conn(cfg), fresh])
    try:
        _run(cfg, [tool(cfg, "pg_restore"), *_conn(cfg), "--no-owner", "--exit-on-error", "-d", fresh, str(source)])
        _change_places(cfg, fresh, old)
    except PostgresError:
        _run(cfg, [tool(cfg, "dropdb"), *_conn(cfg), "--if-exists", "--force", fresh], check=False)
        raise
    _run(cfg, [tool(cfg, "dropdb"), *_conn(cfg), "--if-exists", "--force", old], check=False)
