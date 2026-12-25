"""The nightly off-site copy of uploads (deploy/server/uploads-offsite.sh, SYSTEM-REVIEW R1).

Uploaded files (site images, product photos, clinical images and signatures in private_uploads)
lived only on homie's disk. The script sends them, encrypted on the server, to S3-compatible object
storage: a full archive, then each night what changed, in parts checked against a manifest.

These run the real script with real tar and gpg against a stub `curl` that is an S3 bucket in a
temp directory (objects locked: no overwrite, no delete). Nothing touches the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
REPO = SERVER.parents[1]
SCRIPT = SERVER / "uploads-offsite.sh"
DRILL = REPO / "docs" / "uploads-offsite-restore-drill.md"

SECRET = "s3cr3t-NOT-ON-ANY-COMMAND-LINE"
PASSPHRASE = "correct horse battery staple, off-site"
MARKER = b"PRIVATE-SIGNATURE-PLAINTEXT"
S3_VARS = ["UPLOADS_S3_ENDPOINT", "UPLOADS_S3_BUCKET", "UPLOADS_S3_ACCESS_KEY_ID", "UPLOADS_S3_SECRET_ACCESS_KEY"]

pytestmark = pytest.mark.skipif(
    shutil.which("gpg") is None or "GNU tar" not in subprocess.run(
        ["tar", "--version"], capture_output=True, text=True).stdout,
    reason="needs gpg and GNU tar (present on homie and on the CI runners)",
)

# An S3 bucket in a directory: PUT (refused when the key exists or the MD5 does not match), HEAD,
# GET, ListObjectsV2 with pages of FAKE_S3_PAGE keys. Every argv is logged; the key pair has to
# arrive in the -K config.
FAKE_CURL = r'''#!/usr/bin/env python3
import base64, hashlib, json, os, sys, urllib.parse
args = sys.argv[1:]
with open(os.environ["FAKE_S3_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
store = os.environ["FAKE_S3_DIR"]
out = upload = url = config = None
head = False
headers = {}
valued = {"--connect-timeout", "--speed-limit", "--speed-time", "--retry", "--aws-sigv4", "--limit-rate", "-m", "-X"}
i = 0
while i < len(args):
    a = args[i]
    if a == "-o": out = args[i + 1]; i += 2
    elif a == "-T": upload = args[i + 1]; i += 2
    elif a == "-H":
        k, v = args[i + 1].split(":", 1); headers[k.strip().lower()] = v.strip(); i += 2
    elif a == "-K": config = open(args[i + 1]).read(); i += 2
    elif a in valued: i += 2
    elif a == "-I": head = True; i += 1
    elif a.startswith("-"): i += 1
    else: url = a; i += 1
if config != 'user = "%s"\n' % os.environ["FAKE_S3_USER"]:
    sys.exit(22)
u = urllib.parse.urlsplit(url)
bucket, _, key = u.path.lstrip("/").partition("/")
if u.scheme + "://" + u.netloc != os.environ["FAKE_S3_ENDPOINT"] or bucket != os.environ["FAKE_S3_BUCKET"]:
    sys.exit(6)
path = os.path.join(store, key)

def emit(data):
    if out:
        open(out, "wb").write(data)
    else:
        sys.stdout.buffer.write(data)

if upload:
    fail = os.environ.get("FAKE_S3_FAIL_PUT")
    if fail and fail in key: sys.exit(22)
    if os.path.exists(path): sys.exit(22)  # locked: no overwrite
    data = open(upload, "rb").read()
    if headers.get("content-md5") != base64.b64encode(hashlib.md5(data).digest()).decode():
        sys.exit(22)  # BadDigest
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(data)
    emit(b"")
elif head:
    if not os.path.isfile(path): sys.exit(22)
    emit(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % os.path.getsize(path))
elif not key:
    q = urllib.parse.parse_qs(u.query)
    prefix = q.get("prefix", [""])[0]
    keys = sorted(os.path.relpath(os.path.join(d, f), store) for d, _, fs in os.walk(store) for f in fs)
    keys = [k for k in keys if k.startswith(prefix)]
    start = int(q.get("continuation-token", ["0"])[0])
    page = int(os.environ.get("FAKE_S3_PAGE", "1000"))
    chunk = keys[start:start + page]
    more = start + page < len(keys)
    xml = '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
    xml += "".join("<Contents><Key>%s</Key><Size>%d</Size></Contents>" % (k, os.path.getsize(os.path.join(store, k))) for k in chunk)
    xml += "<IsTruncated>%s</IsTruncated>" % ("true" if more else "false")
    if more: xml += "<NextContinuationToken>%d</NextContinuationToken>" % (start + page)
    emit((xml + "</ListBucketResult>").encode())
else:
    if not os.path.isfile(path): sys.exit(22)
    emit(open(path, "rb").read())
'''


class Box:
    def __init__(self, root: Path):
        self.root = root
        self.data = root / "data"
        self.bucket = root / "bucket"
        self.log = root / "curl.log"
        self.env_file = root / "uploads-offsite.env"
        self.passfile = root / "uploads.passphrase"
        stub = root / "bin"
        stub.mkdir()
        (stub / "curl").write_text(FAKE_CURL)
        (stub / "curl").chmod(0o755)
        gnupg = root / "gnupg"
        gnupg.mkdir(mode=0o700)
        self.bucket.mkdir()
        self.env = {
            **os.environ,
            "PATH": f"{stub}:{os.environ['PATH']}",
            "GNUPGHOME": str(gnupg),
            "UPLOADS_OFFSITE_ENV": str(self.env_file),
            "UPLOADS_PASSFILE": str(self.passfile),
            "UPLOADS_DATA": str(self.data),
            "UPLOADS_STATE": str(root / "state"),
            "UPLOADS_WORK": str(root / "work"),
            "MAIL_ENV": str(root / "no-mail.env"),
            "FAKE_S3_DIR": str(self.bucket),
            "FAKE_S3_LOG": str(self.log),
            "FAKE_S3_ENDPOINT": "https://acct.r2.example",
            "FAKE_S3_BUCKET": "mizan-uploads",
            "FAKE_S3_USER": f"AKID:{SECRET}",
        }
        for k in [k for k in self.env if k.startswith("UPLOADS_S3_")]:
            del self.env[k]

    def configure(self, **drop):
        values = dict(zip(S3_VARS, ["https://acct.r2.example", "mizan-uploads", "AKID", SECRET]))
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items() if k not in drop))
        if "passphrase" not in drop:
            self.passfile.write_text(PASSPHRASE + "\n")

    def write(self, rel: str, data: bytes):
        p = self.data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def run(self, *args, **env):
        return subprocess.run([str(SCRIPT), *args], env={**self.env, **env}, capture_output=True,
                              text=True, timeout=120)

    def keys(self) -> list[str]:
        return sorted(str(p.relative_to(self.bucket)) for p in self.bucket.rglob("*") if p.is_file())

    def argvs(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def chains(self) -> list[str]:
        return sorted({k.split("/")[1] for k in self.keys()})


def tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    yield b
    subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=b.env, capture_output=True)


def night_one(box: Box):
    box.write("uploads/t/1/site_image/hero.jpg", os.urandom(200_000))  # never changes
    box.write("uploads/t/1/site_image/a.png", os.urandom(10_000))
    box.write("uploads/t/2/c.txt", b"catalogue text\n")
    box.write("private_uploads/t/1/consent/sig.png", MARKER * 400)


# Off until configured ------------------------------------------------------------------------------

def test_not_configured_is_one_line_and_success(box):
    night_one(box)
    r = box.run()
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().count("\n") == 0 and "off, not configured" in r.stdout
    assert box.argvs() == [] and box.keys() == []
    assert not (box.root / "state").exists()


@pytest.mark.parametrize("drop", [
    {"UPLOADS_S3_SECRET_ACCESS_KEY": 1},
    {"UPLOADS_S3_BUCKET": 1, "UPLOADS_S3_ENDPOINT": 1},
    {"passphrase": 1},
    dict.fromkeys(S3_VARS, 1),  # only the passphrase
])
def test_partly_configured_refuses(box, drop):
    night_one(box)
    box.configure(**drop)
    r = box.run()
    assert r.returncode == 78, (r.stdout, r.stderr)
    assert "refusing to run" in r.stderr
    for name in drop:
        assert (str(box.passfile) if name == "passphrase" else name) in r.stderr
    assert box.argvs() == [] and box.keys() == []


def test_list_and_restore_need_the_whole_configuration(box):
    assert box.run("--list").returncode == 78
    assert box.run("--restore", "x", str(box.root / "out")).returncode == 78


# The copy -----------------------------------------------------------------------------------------

def test_full_then_incremental_and_each_night_restores(box):
    box.configure()
    night_one(box)
    first = box.run()
    assert first.returncode == 0, first.stderr
    assert "uploads-offsite: full uploads/" in first.stdout
    state_one = tree(box.data)

    box.write("uploads/t/1/site_image/a.png", os.urandom(10_000))   # changed
    (box.data / "uploads/t/2/c.txt").unlink()                        # deleted
    box.write("private_uploads/t/2/new.jpg", os.urandom(3_000))      # added
    second = box.run(FAKE_S3_PAGE="2")
    assert second.returncode == 0, second.stderr
    assert "uploads-offsite: incr uploads/" in second.stdout

    keys = box.keys()
    [chain] = box.chains()
    manifests = [k for k in keys if k.endswith(".manifest")]
    assert [re.sub(r"-\d{8}T\d{6}Z", "", k.split("/")[2]) for k in manifests] == [
        "000-full.tar.gpg.manifest", "001-incr.tar.gpg.manifest"]
    size = lambda prefix: sum((box.bucket / k).stat().st_size for k in keys if prefix in k and not k.endswith("manifest"))
    assert size("/001-incr-") < size("/000-full-") / 4, "the second night must send only what changed"

    now = box.root / "restore-now"
    r = box.run("--restore", chain, str(now), FAKE_S3_PAGE="2")
    assert r.returncode == 0, r.stderr
    assert tree(now) == tree(box.data)

    then = box.root / "restore-night-one"
    r = box.run("--restore", f"{chain}:0", str(then))
    assert r.returncode == 0, r.stderr
    assert tree(then) == state_one

    assert not any("DELETE" in argv for argv in box.argvs()), "the script never deletes"


def test_nothing_readable_leaves_the_machine(box):
    box.configure()
    night_one(box)
    assert box.run().returncode == 0
    for key in box.keys():
        blob = (box.bucket / key).read_bytes()
        assert MARKER not in blob and b"sig.png" not in blob and b"consent" not in blob, key
        assert PASSPHRASE.encode() not in blob, key
    for argv in box.argvs():
        assert not any(SECRET in a or PASSPHRASE in a for a in argv), argv


def test_parts_are_split_and_each_matches_its_manifest(box):
    box.configure()
    box.write("uploads/t/1/big.bin", os.urandom(40_000))
    r = box.run(UPLOADS_PART_SIZE="8K")
    assert r.returncode == 0, r.stderr
    [manifest] = [k for k in box.keys() if k.endswith(".manifest")]
    parts = [line.split() for line in (box.bucket / manifest).read_text().splitlines() if line.startswith("part ")]
    assert len(parts) >= 5
    for _, key, size, sha in parts:
        blob = (box.bucket / key).read_bytes()
        assert len(blob) == int(size) and hashlib.sha256(blob).hexdigest() == sha
    out = box.root / "out"
    assert box.run("--restore", manifest.split("/")[1], str(out)).returncode == 0
    assert tree(out) == tree(box.data)


def test_a_damaged_part_stops_the_restore(box):
    box.configure()
    night_one(box)
    assert box.run(UPLOADS_PART_SIZE="64K").returncode == 0
    part = next(k for k in box.keys() if k.endswith(".001"))
    blob = bytearray((box.bucket / part).read_bytes())
    blob[100] ^= 0xFF
    (box.bucket / part).write_bytes(bytes(blob))
    r = box.run("--restore", box.chains()[0], str(box.root / "out"))
    assert r.returncode != 0
    assert "does not match its manifest" in r.stderr


def test_a_failed_night_is_sent_again(box):
    box.configure()
    night_one(box)
    assert box.run().returncode == 0
    box.write("uploads/t/3/late.png", os.urandom(2_000))
    failed = box.run(FAKE_S3_FAIL_PUT=".manifest")
    assert failed.returncode == 1
    assert (box.root / "state" / "seq").read_text().strip() == "0", "the state must not move on"
    listing = box.run("--list")
    assert "incomplete" in listing.stdout and "complete" in listing.stdout

    time.sleep(1.1)  # names carry the second; nightly runs never share one
    again = box.run()
    assert again.returncode == 0, again.stderr
    assert (box.root / "state" / "seq").read_text().strip() == "1"
    out = box.root / "out"
    assert box.run("--restore", box.chains()[0], str(out)).returncode == 0
    assert tree(out) == tree(box.data)


def test_a_new_chain_starts_after_full_every_days(box):
    box.configure()
    night_one(box)
    assert box.run().returncode == 0
    time.sleep(1.1)
    r = box.run(UPLOADS_FULL_EVERY_DAYS="0")
    assert r.returncode == 0 and "uploads-offsite: full" in r.stdout
    assert len(box.chains()) == 2


def test_restore_of_one_path_and_never_into_live_files(box):
    box.configure()
    night_one(box)
    assert box.run().returncode == 0
    box.write("uploads/t/1/other.png", b"x")
    assert box.run().returncode == 0
    chain = box.chains()[0]

    out = box.root / "one"
    r = box.run("--restore", chain, str(out), "private_uploads/t/1/consent/sig.png")
    assert r.returncode == 0, r.stderr
    assert tree(out) == {"private_uploads/t/1/consent/sig.png": MARKER * 400}

    r = box.run("--restore", chain, str(box.data))
    assert r.returncode == 64 and "not empty" in r.stderr


# Installed beside the release, never part of it ----------------------------------------------------

def test_a_release_never_runs_it():
    for path in [SERVER / "deploy.sh", SERVER / "mizan-deploy-run", SERVER / "mizan-deploy-entry",
                 REPO / ".github" / "workflows" / "deploy-server.yml"]:
        assert "uploads-offsite" not in path.read_text(), path


def test_the_timer_runs_it_nightly():
    service = (SERVER / "mizan-uploads-offsite.service").read_text()
    timer = (SERVER / "mizan-uploads-offsite.timer").read_text()
    assert "Type=oneshot" in service and "ExecStart=/srv/mizan/uploads-offsite.sh" in service
    assert re.search(r"^OnCalendar=\*-\*-\* \d\d:\d\d:00$", timer, re.M)
    assert "Persistent=true" in timer and "WantedBy=timers.target" in timer


def test_the_bucket_rules_keep_a_complete_chain():
    """The lock outlasts a chain (a compromised server cannot delete the current one) and the
    lifecycle keeps the previous chain until the current one is complete."""
    doc = DRILL.read_text()
    lock = int(re.search(r"lock add \S+ \S+ \"\" --retention-days (\d+)", doc).group(1))
    expire = int(re.search(r"lifecycle add \S+ \S+ \"\" --expire-days (\d+)", doc).group(1))
    full_every = int(re.search(r"FULL_EVERY_DAYS=\$\{UPLOADS_FULL_EVERY_DAYS:-(\d+)\}", SCRIPT.read_text()).group(1))
    assert lock > full_every
    assert expire >= 2 * full_every + 7
    assert expire > lock
