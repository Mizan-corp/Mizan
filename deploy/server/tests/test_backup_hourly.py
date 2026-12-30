"""The hourly off-site dump (backup-offsite.sh --hourly) and what each kind of backup keeps.

With no standby, the nightly dump was all that left the server: a dead disk lost up to a day. These run
the real scripts with real gpg, flock and files, against a stub `docker` (pg_dump's bytes) and a stub
`curl` that is a bucket in a directory. Nothing touches the network.
"""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
SCRIPT = SERVER / "backup-offsite.sh"
HOUR = 3600
PASSPHRASE = "correct horse battery staple, hourly"

pytestmark = pytest.mark.skipif(shutil.which("gpg") is None, reason="needs gpg (present on homie and on the CI runners)")

DOCKER = """#!/bin/bash
echo "$*" >> "$BOX/docker.log"
case "$*" in
  *pg_terminate_backend*) touch "$BOX/ended" ;;
  *pg_dump*)
    printf 'PGDMP first half '
    for _ in $(seq 1 "${DUMP_SECONDS:-0}"); do [ -e "$BOX/ended" ] && exit 1; sleep 1; done
    [ -n "${DUMP_FAILS:-}" ] && exit 1
    printf 'second half'; [ ! -s "$BOX/pad" ] || cat "$BOX/pad" ;;
esac
"""

CURL = """#!%s
import os, sys
box, args = os.environ["BOX"], sys.argv[1:]
url = args[-1]; path = os.path.join(box, "bucket", url.split("/bucket/", 1)[1])
out = args[args.index("-o") + 1] if "-o" in args else None
if "-T" in args:
    if os.environ.get("R2_DOWN") or os.path.exists(path): sys.exit(22)  # locked: no overwrite
    data = open(args[args.index("-T") + 1], "rb").read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(data[:-1] if os.environ.get("R2_CUTS") else data)
elif "-I" in args:
    print("HTTP/1.1 200 OK\\r\\nContent-Length: %%d\\r\\n\\r" %% os.path.getsize(path))
else:
    open(out, "wb").write(open(path, "rb").read())
""" % sys.executable

MAIL = """#!/bin/bash
[ "$1" = - ] || exec %s "$@"
cat > /dev/null; [ -z "${MAIL_DOWN:-}" ] || exit 1
shift; printf '%%s\\n--\\n' "$*" >> "$BOX/mail.log"
""" % sys.executable


@pytest.fixture
def box(tmp_path):
    for d in ("bin", "bucket", "backups", "root", "state"):
        (tmp_path / d).mkdir()
    for name, text in (("docker", DOCKER), ("curl", CURL), ("python3", MAIL)):
        (tmp_path / "bin" / name).write_text(text)
        (tmp_path / "bin" / name).chmod(0o755)
    (tmp_path / "r2.env").write_text("R2_ACCESS_KEY_ID=k\nR2_SECRET_ACCESS_KEY=s\nR2_ENDPOINT=https://r2.test\nR2_BUCKET=bucket\n")
    (tmp_path / "pass").write_text(PASSPHRASE)
    (tmp_path / "mizan.env").write_text("EMAIL_FROM=a@b.c\n")
    (tmp_path / "root" / "deploy.lock").touch()
    return tmp_path


def env(box: Path, **more) -> dict:
    return {**os.environ, "PATH": f"{box / 'bin'}:{os.environ['PATH']}", "BOX": str(box), "GNUPGHOME": str(box),
            "MIZAN_BACKUPS": str(box / "backups"), "MIZAN_ROOT": str(box / "root"), "MIZAN_STATE": str(box / "state"),
            "R2_ENV": str(box / "r2.env"), "PASSFILE": str(box / "pass"), "ENV_FILE": str(box / "mizan.env"), **more}


def run(box: Path, *args: str, script: Path = SCRIPT, **more) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(script), *args], env=env(box, **more), capture_output=True, text=True, timeout=60)


def aged(path: Path, hours: float, text: str = "old") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    at = time.time() - hours * HOUR
    os.utime(path, (at, at))
    return path


def files(folder: Path) -> set[str]:
    return {p.name for p in folder.iterdir() if p.is_file()} if folder.exists() else set()


def mails(box: Path) -> int:
    log = box / "mail.log"
    return log.read_text().count("\n--\n") if log.exists() else 0


def objects(box: Path) -> set[str]:
    return {str(p.relative_to(box / "bucket")) for p in (box / "bucket").rglob("*") if p.is_file()}


# ---- what is kept ----------------------------------------------------------------------------


def test_hourly_dumps_go_after_two_days_and_never_push_out_another(box):
    nightly = {aged(box / "backups" / f"mizan-nightly{n:02}.dump", 24 * n).name for n in range(14)}
    old = {aged(box / "backups/hourly" / f"mizan-h{n:02}.dump.gpg", n + 0.5).name for n in range(72)}
    done = run(box, "--hourly")
    assert done.returncode == 0, done.stderr
    assert files(box / "backups") == nightly
    left = files(box / "backups/hourly")
    assert left & old == {f"mizan-h{n:02}.dump.gpg" for n in range(48)}
    assert len(left - old) == 1


def test_the_nightly_backup_counts_only_its_own_14(box):
    before = [aged(box / "backups" / f"mizan-n{n:02}.dump", 1 + n) for n in range(14)]
    hourly = {aged(box / "backups/hourly" / f"mizan-h{n:02}.dump.gpg", n).name for n in range(48)}
    script = box / "backup.sh"
    text = (SERVER / "backup.sh").read_text()
    assert text.count("cd /srv/mizan\n") == 1
    script.write_text(text.replace("cd /srv/mizan\n", f"cd {box / 'root'}\n"))
    done = run(box, script=script)
    assert done.returncode == 0, done.stderr
    left = files(box / "backups")
    assert len(left) == 14 and {p.name for p in before} - left == {before[-1].name}
    assert files(box / "backups/hourly") == hourly


def test_the_nightly_upload_takes_the_nightly_dump_and_not_a_newer_hourly_one(box):
    aged(box / "backups/mizan-20261230-003000.dump", 5, "the nightly one")
    aged(box / "backups/hourly/mizan-20261230-044500.dump.gpg", 0)
    done = run(box)
    assert done.returncode == 0, done.stderr
    assert objects(box) == {"mizan-20261230-003000.dump.gpg"}
    assert run(box, "--get", "mizan-20261230-003000.dump.gpg", str(box / "out")).returncode == 0
    assert (box / "out").read_text() == "the nightly one"


def test_a_failed_dump_deletes_nothing_and_leaves_no_half_file(box):
    old = {aged(box / "backups/hourly" / f"mizan-h{n}.dump.gpg", 60 + n).name for n in range(3)}
    assert run(box, "--hourly", DUMP_FAILS="1").returncode != 0
    assert files(box / "backups/hourly") == old and objects(box) == set()


# ---- the copy itself -------------------------------------------------------------------------


def test_the_same_encrypted_file_is_here_and_off_site_and_comes_back(box):
    assert run(box, "--hourly").returncode == 0
    (name,) = files(box / "backups/hourly")
    here = box / "backups/hourly" / name
    assert objects(box) == {f"hourly/{name}"}
    assert here.read_bytes() == (box / "bucket/hourly" / name).read_bytes()
    assert b"PGDMP" not in here.read_bytes() and here.stat().st_mode & 0o077 == 0
    assert run(box, "--get", f"hourly/{name}", str(box / "out")).returncode == 0
    assert (box / "out").read_text() == "PGDMP first half second half"


def test_the_dump_runs_idle_inside_the_database_container(box):
    run(box, "--hourly")
    assert "nice -n 19 ionice -c 3 pg_dump" in (box / "docker.log").read_text()


def test_an_unknown_argument_uploads_nothing(box):
    aged(box / "backups/mizan-1.dump", 1)
    assert run(box, "--hourley").returncode == 64 and objects(box) == set()


# ---- a release has the way -------------------------------------------------------------------


def test_no_dump_while_a_release_holds_the_lock(box):
    with open(box / "root/deploy.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = run(box, "--hourly")
    assert done.returncode == 0 and "a release is running" in done.stdout
    assert not (box / "docker.log").exists() and mails(box) == 0


def test_a_release_that_starts_stops_the_dump_at_the_server(box):
    going = subprocess.Popen(["bash", str(SCRIPT), "--hourly"], env=env(box, DUMP_SECONDS="25"), stdout=subprocess.PIPE, text=True)
    while not (box / "docker.log").exists():
        time.sleep(0.05)
    with open(box / "root/deploy.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        out, _ = going.communicate(timeout=15)
    assert going.returncode == 0 and "a release started" in out
    assert (box / "ended").exists() and "pg_terminate_backend" in (box / "docker.log").read_text()
    assert files(box / "backups/hourly") == set() and objects(box) == set() and mails(box) == 0


def test_looking_at_the_lock_never_refuses_a_release(box):
    going = subprocess.Popen(["bash", str(SCRIPT), "--hourly"], env=env(box, DUMP_SECONDS="3"), stdout=subprocess.DEVNULL)
    tries = 0
    with open(box / "root/deploy.lock") as lock:
        while going.poll() is None:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises when somebody holds it
            fcntl.flock(lock, fcntl.LOCK_UN)
            tries += 1
            time.sleep(0.0005)
    assert tries > 500 and going.returncode == 0


def test_a_dump_that_hangs_is_stopped_and_counts_as_a_failure(box):
    done = run(box, "--hourly", DUMP_SECONDS="40", HOURLY_MAX="2")
    assert done.returncode != 0 and (box / "ended").exists() and mails(box) == 1


# ---- one email -------------------------------------------------------------------------------


def test_one_email_for_a_row_of_failures_then_quiet_until_it_worked_again(box):
    for _ in range(3):
        assert run(box, "--hourly", DUMP_FAILS="1").returncode != 0
    assert mails(box) == 1
    assert run(box, "--hourly").returncode == 0
    assert mails(box) == 1
    assert run(box, "--hourly", DUMP_FAILS="1").returncode != 0
    assert mails(box) == 2


def test_a_failure_that_lasts_is_said_again_after_a_day(box):
    run(box, "--hourly", DUMP_FAILS="1")
    aged(box / "state/backup-hourly.failing", 25)
    run(box, "--hourly", DUMP_FAILS="1")
    assert mails(box) == 2


def test_an_email_that_was_not_sent_is_tried_again(box):
    run(box, "--hourly", DUMP_FAILS="1", MAIL_DOWN="1")
    run(box, "--hourly", DUMP_FAILS="1")
    assert mails(box) == 1


@pytest.mark.parametrize("fault", ["R2_DOWN", "R2_CUTS"])
def test_an_upload_that_did_not_arrive_whole_is_a_failure_and_the_dump_stays_here(box, fault):
    assert run(box, "--hourly", **{fault: "1"}).returncode != 0
    assert len(files(box / "backups/hourly")) == 1
    assert mails(box) == 1 and "The dump itself is on homie" in (box / "mail.log").read_text()


def test_a_server_without_the_buckets_credentials_says_so(box):
    (box / "r2.env").unlink()
    assert run(box, "--hourly").returncode != 0 and mails(box) == 1


@pytest.mark.parametrize("fault", ["R2_DOWN", "R2_CUTS"])
def test_the_nightly_upload_still_emails_every_failure(box, fault):
    aged(box / "backups/mizan-20261230-003000.dump", 1)
    for _ in range(2):
        shutil.rmtree(box / "bucket")
        (box / "bucket").mkdir()
        assert run(box, **{fault: "1"}).returncode != 0
    assert mails(box) == 2 and "Mizan off-site backup failed" in (box / "mail.log").read_text()
