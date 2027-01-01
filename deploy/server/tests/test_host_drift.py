"""A release says which files on the server differ from the repo's (issue #546).

homie keeps its own copies of deploy.sh, compose.yaml, the job scripts and the systemd units, and no
release installs them. On 26 December 2026 its deploy.sh turned out to predate two merged changes,
and nothing had said so. The API image now carries a copy of every file in host-files.txt, and
deploy.sh has the host's host-drift.sh compare them before it touches anything.

Three rules hold it: the public job log gets no line of any file, nothing from the image runs on the
host and its list is not trusted, and no outcome fails or delays a release.

These run the real scripts against temp directories and stub docker/curl binaries. No docker needed.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
REPO = SERVER.parents[1]
LIST = SERVER / "host-files.txt"
DRIFT = SERVER / "host-drift.sh"
DEPLOY = SERVER / "deploy.sh"
IN_IMAGE = "/srv/mizan/deploy-host/"
TAG = "a" * 40

COMPOSE = ("deploy/server/compose.yaml", "/srv/mizan/compose.yaml")
CRON = ("deploy/server/mizan-cron.sh", "/srv/mizan/mizan-cron.sh")

# `create` and `cp` stand in for an image whose /srv/mizan/deploy-host is $STUB_COPIES.
DOCKER = r"""#!/bin/sh
echo "docker $*" >> "$STUB_LOG"
[ "$1" != create ] || [ ! -e /proc/self/fd/9 ] || echo "the release's lock is open here" >> "$STUB_LOG"
case "$1:${STUB_FAIL:-}" in
  create:create) echo "Error response from daemon: no space left on device" >&2; exit 1 ;;
  create:hang) sleep 60 ;;
  cp:old-image) echo "Error response from daemon: Could not find the file /srv/mizan/deploy-host/. in container x" >&2; exit 1 ;;
  cp:cp) echo "Error response from daemon: no space left on device" >&2; exit 1 ;;
  cp:*) cp -R "$STUB_COPIES/." "$3" ;;
esac
"""
CURL = '#!/bin/sh\necho "{\\"commit\\": \\"$STUB_TAG\\"}"\n'


def entries() -> list[tuple[str, str]]:
    lines = [line.split() for line in LIST.read_text(encoding="utf-8").splitlines()]
    return [tuple(line) for line in lines if line and not line[0].startswith("#")]


def copied_by_the_dockerfile() -> dict[str, str]:
    """{path in the image: path in the repo} for every COPY from the build context."""
    text = (SERVER / "Dockerfile.api").read_text(encoding="utf-8").replace("\\\n", " ")
    copies = {}
    for line in re.findall(r"^COPY (?!--from)(.+)$", text, re.MULTILINE):
        *sources, dest = line.split()
        for source in sources:
            copies[dest + Path(source).name if dest.endswith("/") else dest] = source
    return copies


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def box(tmp_path):
    """The image's /srv/mizan/deploy-host as the Dockerfile builds it, and a host that matches it."""
    for dest, source in copied_by_the_dockerfile().items():
        if dest.startswith(IN_IMAGE):
            target = tmp_path / "copies" / dest[len(IN_IMAGE):]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / source, target)
    for repo, host in entries():
        target = tmp_path / "host" / host.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / repo, target)
    for name, body in (("docker", DOCKER), ("curl", CURL)):
        write(tmp_path / "bin" / name, body)
        (tmp_path / "bin" / name).chmod(0o755)
    (tmp_path / "home").mkdir()
    (tmp_path / "scratch").mkdir()
    return tmp_path


def on_host(box: Path, entry: tuple[str, str]) -> Path:
    return box / "host" / entry[1].lstrip("/")


def run(box: Path, script: Path, *args: str, **env) -> subprocess.CompletedProcess:
    done = subprocess.run(["sh", str(script), *args], capture_output=True, text=True, timeout=60, env={
        **os.environ, "PATH": f"{box / 'bin'}:{os.environ['PATH']}", "TMPDIR": str(box / "scratch"),
        "MIZAN_HOME": str(box / "home"), "MIZAN_HOST_ROOT": str(box / "host"), "MIZAN_FENCED": str(box / "fenced"),
        "STUB_LOG": str(box / "calls"), "STUB_COPIES": str(box / "copies"), "STUB_TAG": TAG, **env,
    })
    assert list((box / "scratch").iterdir()) == [], "the image's copies are removed"
    return done


def drift(box: Path, **env) -> list[str]:
    done = run(box, DRIFT, TAG, **env)
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    return done.stdout.splitlines()


def diff_file(box: Path, tag: str = TAG) -> Path:
    return box / "home" / "host-drift" / f"{tag}.diff"


def short(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# ---- the list and the image ------------------------------------------------------------------


def test_every_listed_file_is_in_the_repo_and_listed_once():
    assert entries()
    for entry in entries():
        assert len(entry) == 2, entry
        assert (REPO / entry[0]).is_file(), entry
        assert entry[1].startswith(("/srv/mizan/", "/usr/local/sbin/", "/etc/systemd/system/")), entry
    hosts = [host for _, host in entries()]
    assert len(hosts) == len(set(hosts))


def test_what_a_release_or_a_person_writes_on_the_host_is_never_listed():
    hosts = {host for _, host in entries()}
    for name in ("edge/active.conf", ".env", "mizan.env", "r2.env", "uploads-offsite.env", "active-slot"):
        assert f"/srv/mizan/{name}" not in hosts


def test_everything_a_release_or_a_timer_runs_is_listed():
    listed = dict(entries())
    for unit in [*SERVER.glob("mizan-*.service"), *SERVER.glob("mizan-*.timer")]:
        assert listed.get(f"deploy/server/{unit.name}") == f"/etc/systemd/system/{unit.name}"
    for repo, _ in entries():
        if repo.endswith(".service"):
            for command in re.findall(r"^ExecStart=(\S+)", (REPO / repo).read_text(), re.MULTILINE):
                assert command in listed.values(), f"{repo} runs {command}"
    for host in ("/srv/mizan/deploy.sh", "/srv/mizan/host-drift.sh", "/srv/mizan/backup.sh", "/srv/mizan/compose.yaml", "/srv/mizan/edge/nginx.conf",
                 "/usr/local/sbin/mizan-deploy-entry", "/usr/local/sbin/mizan-deploy-run"):
        assert host in listed.values()


def test_the_api_image_carries_the_list_and_every_listed_file():
    copies = copied_by_the_dockerfile()
    assert copies.get(IN_IMAGE + "host-files.txt") == "deploy/server/host-files.txt"
    for repo, _ in entries():
        assert copies.get(IN_IMAGE + repo) == repo


# ---- what it reports -------------------------------------------------------------------------


def test_a_host_that_matches_prints_nothing_and_leaves_no_diff(box):
    assert drift(box) == []
    assert not diff_file(box).exists()


def test_a_changed_file_gets_its_path_and_both_hashes(box):
    here = on_host(box, COMPOSE)
    here.write_text(here.read_text().replace("COOKIE_SECURE: always", "COOKIE_SECURE: auto"))
    out = drift(box)
    assert out[0] == f"!! differs: /srv/mizan/compose.yaml (host {short(here)}, release {short(REPO / COMPOSE[0])})"
    assert out[1] == f"the diff is on this host: {diff_file(box)}"
    assert "docs/deploy-homie.md" in out[2]
    assert len(out) == 3


def test_a_change_in_comments_only_says_so(box):
    here = on_host(box, CRON)
    here.write_text(here.read_text().replace("\n#", "\n# an older comment\n#", 1))
    assert drift(box)[0].startswith("!! comments only: /srv/mizan/mizan-cron.sh (host ")


def test_an_indented_comment_is_a_comment_and_a_shebang_is_not(box):
    here = on_host(box, COMPOSE)
    here.write_text(re.sub(r"\n +# ", "\n    # was: ", here.read_text(), count=1))
    assert drift(box)[0].startswith("!! comments only: /srv/mizan/compose.yaml")
    shutil.copy(REPO / COMPOSE[0], here)
    script = on_host(box, CRON)
    script.write_text("#!/bin/false\n" + script.read_text().split("\n", 1)[1])
    assert drift(box)[0].startswith("!! differs: /srv/mizan/mizan-cron.sh")


def test_a_missing_file_gets_one_quiet_line(box):
    on_host(box, CRON).unlink()
    assert drift(box) == ["-- missing: /srv/mizan/mizan-cron.sh"]


def test_a_mizan_file_that_only_the_host_has_is_named(box):
    write(box / "host/usr/local/sbin/mizan-by-hand.sh", "#!/bin/sh\n")
    write(box / "host/etc/systemd/system/mizan-by-hand.timer", "[Timer]\n")
    write(box / "host/etc/systemd/system/other.timer", "[Timer]\n")
    write(box / "host/etc/systemd/system/other.service.d/mizan-by-hand.conf", "[Service]\n")
    write(box / "host/etc/systemd/system/other.service.d/override.conf", "[Service]\n")
    assert drift(box) == ["-- host-only: /usr/local/sbin/mizan-by-hand.sh", "-- host-only: /etc/systemd/system/mizan-by-hand.timer",
                          "-- host-only: /etc/systemd/system/other.service.d/mizan-by-hand.conf"]


# ---- the public log gets no line of any file ---------------------------------------------------


def test_the_diff_stays_on_the_host_in_a_private_file(box):
    here = on_host(box, COMPOSE)
    here.write_text(here.read_text() + "    SOMETHING: hunter2\n")
    done = run(box, DRIFT, TAG)
    assert "!! differs: /srv/mizan/compose.yaml" in done.stdout
    assert "hunter2" not in done.stdout + done.stderr
    assert re.search(r"^-    SOMETHING: hunter2$", diff_file(box).read_text(), re.MULTILINE)
    assert diff_file(box).stat().st_mode & 0o777 == 0o600
    assert diff_file(box).parent.stat().st_mode & 0o777 == 0o700


def test_every_line_it_can_print_is_one_of_the_known_shapes(box):
    for number, (_, host) in enumerate(entries()):
        here = box / "host" / host.lstrip("/")
        here.unlink() if number % 3 == 0 else here.write_text(here.read_text() + f"hunter{number}\n")
    write(box / "host/usr/local/sbin/mizan-by-hand.sh", "hunter\n")
    shapes = r"(!! (differs|comments only): \S+ \(host [0-9a-f]{12}, release [0-9a-f]{12}\)|-- (missing|host-only): \S+" \
             r"|the diff is on this host: \S+|to install a file: docs/deploy-homie.md, .*)"
    out = drift(box)
    assert len(out) == len(entries()) + 3
    assert [line for line in out if not re.fullmatch(shapes, line)] == []


def test_the_last_five_diffs_are_kept(box):
    on_host(box, COMPOSE).write_text("services: {}\n")
    for age in range(1, 8):
        write(diff_file(box, f"old{age}"), "x\n")
        os.utime(diff_file(box, f"old{age}"), (time.time() - age * 3600,) * 2)
    drift(box)
    assert {p.stem for p in diff_file(box).parent.iterdir()} == {TAG, "old1", "old2", "old3", "old4"}


# ---- the image is data, and not trusted --------------------------------------------------------


def test_nothing_from_the_image_runs(box):
    for copy in (box / "copies").rglob("*"):
        if copy.is_file() and copy.name != "host-files.txt":
            copy.write_text(f"#!/bin/sh\ntouch {box}/ran\n")
            copy.chmod(0o755)
    write(box / "copies/host-drift.sh", f"touch {box}/ran\n")
    assert len(drift(box)) == len(entries()) + 2
    assert not (box / "ran").exists()
    calls = (box / "calls").read_text().splitlines()
    assert [call.split()[1] for call in calls] == ["rm", "create", "cp", "rm"]
    assert calls[1] == f"docker create --name mizan-host-files ghcr.io/mizan-corp/mizan-api:{TAG}"


@pytest.mark.parametrize("line", [
    "deploy/server/compose.yaml /etc/passwd",
    "deploy/server/compose.yaml /srv/mizan/../secret",
    "deploy/server/compose.yaml /srv/mizan/",
    "deploy/server/compose.yaml /srv/mizan/mizan.env",
    "deploy/server/compose.yaml /srv/mizan/.env",
    "deploy/server/compose.yaml /srv/mizan/backup.passphrase",
    "deploy/server/compose.yaml /srv/mizan-other/file",
    "deploy/server/compose.yaml /usr/local/sbin/other.sh",
    "deploy/server/compose.yaml /etc/systemd/system/ssh.service",
    "deploy/server/compose.yaml /etc/systemd/system/ssh.service.d/override.conf",
    "deploy/server/compose.yaml /etc/systemd/system/ssh.service.d/mizan-key",
    "deploy/server/compose.yaml /etc/systemd/system/ssh.service.d/keys/mizan-key.conf",
    "deploy/server/compose.yaml srv/mizan/secret",
    "deploy/server/compose.yaml /srv/mizan/sec*",
    "deploy/server/compose.yaml /srv/mizan/$(id)",
    "deploy/server/compose.yaml /srv/mizan/secret extra",
    "deploy/server/compose.yaml",
    "../../host/secret /srv/mizan/secret",
])
def test_a_line_of_the_list_outside_the_allowed_paths_is_skipped(box, line):
    for path in ("etc/passwd", "secret", "srv/secret", "srv/mizan/secret", "srv/mizan/mizan.env", "srv/mizan/.env",
                 "srv/mizan/backup.passphrase", "srv/mizan-other/file", "usr/local/sbin/other.sh", "etc/systemd/system/ssh.service",
                 "etc/systemd/system/ssh.service.d/override.conf", "etc/systemd/system/ssh.service.d/keys/mizan-key.conf"):
        write(box / "host" / path, "hunter2\n")
    write(box / "copies/host-files.txt", f"{COMPOSE[0]} {COMPOSE[1]}\n{line}\n")
    out = drift(box)
    assert out[0] == "!! line 2 of the image's list is not one this host accepts: skipped"
    assert all(other.startswith("-- host-only: ") for other in out[1:])
    assert not diff_file(box).exists()


@pytest.mark.parametrize("where", [COMPOSE[0], "deploy/server/extra", "deploy/extra"])
def test_a_link_among_the_copies_stops_the_comparison(box, where):
    write(box / "host/srv/mizan/mizan.env", "hunter2\n")
    link = box / "copies" / where
    link.unlink(missing_ok=True)
    link.symlink_to(box / "host/srv/mizan/mizan.env")
    assert drift(box) == ["host files not compared: the image's copies hold something other than files"]
    assert not diff_file(box).exists()


# ---- no outcome fails or delays a release ------------------------------------------------------


def test_it_exits_0_when_it_cannot_compare(box):
    assert drift(box, STUB_FAIL="old-image") == ["no host-file list in this image"]
    assert drift(box, STUB_FAIL="create") == ["host files not compared: docker could not open the image"]
    assert drift(box, STUB_FAIL="cp") == ["host files not compared: docker could not copy them out of the image"]
    (box / "copies" / COMPOSE[0]).unlink()
    assert drift(box) == ["!! not compared, cannot read the host's file or the release's: /srv/mizan/compose.yaml"]
    (box / "copies/host-files.txt").unlink()
    assert drift(box) == ["no host-file list in this image"]
    assert run(box, DRIFT).returncode == 0


def release(box: Path, **env) -> tuple[subprocess.CompletedProcess, list[str]]:
    home = box / "home"
    write(home / "edge/active.conf", "# stub\n")
    write(home / ".env", "MIZAN_TAG=old\n")
    write(home / "mizan.env", "POSTGRES_PASSWORD=x\n")
    write(home / "backup.sh", '#!/bin/sh\necho "backup" >> "$STUB_LOG"\n')
    (home / "backup.sh").chmod(0o755)
    if not (home / "host-drift.sh").exists():
        shutil.copy(DRIFT, home / "host-drift.sh")
    done = run(box, DEPLOY, TAG, **env)
    assert done.returncode == 0, done.stderr
    assert f"Deployed {TAG}" in done.stdout
    return done, (box / "calls").read_text().splitlines()


def test_deploy_compares_after_the_pull_and_before_the_backup():
    text = DEPLOY.read_text(encoding="utf-8")
    heading = 'echo "== host files against $TAG"'
    assert heading in text
    assert text.index("docker pull") < text.index(heading) < text.index('echo "== backup"') < text.index('echo "== migrate $TAG"')


def test_a_release_reports_the_drift_and_goes_on(box):
    on_host(box, COMPOSE).write_text("hunter2: {}\n")
    done, calls = release(box)
    out = done.stdout
    assert out.index(f"== host files against {TAG}") < out.index("!! differs: /srv/mizan/compose.yaml") < out.index("== backup")
    assert "hunter2" not in out + done.stderr
    before = calls[: calls.index("backup")]
    assert [call.split()[1] for call in before[-4:]] == ["rm", "create", "cp", "rm"]
    assert not [call for call in before if re.match(r"docker (run|start|exec)\b", call)]
    assert "the release's lock is open here" not in calls


def test_an_image_from_before_the_list_goes_on(box):
    done, _ = release(box, STUB_FAIL="old-image")
    assert "no host-file list in this image" in done.stdout


def test_a_docker_that_hangs_is_cut_off_and_the_release_goes_on(box):
    started = time.monotonic()
    done, _ = release(box, STUB_FAIL="hang", HOST_FILES_TIMEOUT="1")
    assert time.monotonic() - started < 20
    assert "host files not fully compared" in done.stdout


@pytest.mark.parametrize("broken", ["exit 3\n", "if then (\n", "set -eu\nfalse\n"])
def test_a_broken_comparison_never_stops_the_release(box, broken):
    write(box / "home/host-drift.sh", broken)
    done, _ = release(box)
    assert "host files not fully compared" in done.stdout


def test_a_host_without_the_script_is_told_so_and_the_release_goes_on(box):
    done, _ = release(box)
    assert "not installed" not in done.stdout
    (box / "home/host-drift.sh").unlink()
    done = run(box, DEPLOY, TAG)
    assert done.returncode == 0, done.stderr
    assert "host-drift.sh is not installed" in done.stdout
