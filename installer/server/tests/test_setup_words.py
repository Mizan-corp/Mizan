"""An error reaches Mizan Setup with a word for what went wrong (`why`), and Setup has an Arabic sentence for each."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from mizan_server import postgres
from mizan_server.update import UpdateError

INSTALLER = Path(__file__).resolve().parents[2]
SAYS = (INSTALLER / "setup" / "src" / "reasons.ts").read_text(encoding="utf-8")
WHY = re.compile(r"""\bwhy ?[=:] ?"(\w+)"|"why"\s*:\s*"(\w+)"|Some\("(\w+)"\)|"(\w+)" if postgres\.why|else "(\w+)"\)|again\.", "(\w+)"\)""")


def test_every_word_has_its_sentence():
    said = dict(re.findall(r'^  (\w+): "(.+)",$', SAYS, re.M))
    sources = [INSTALLER / "server" / "mizan_server" / f"{n}.py" for n in ("engine", "update", "postgres")]
    sources += [INSTALLER / "setup" / "src-tauri" / "src" / "install.rs",
                INSTALLER.parent / "system" / "core" / "backend" / "app" / "onprem" / "setup.py"]
    used = {word for f in sources for found in WHY.findall(f.read_text(encoding="utf-8")) for word in found if word}
    assert used == set(said)
    assert all(re.search("[\u0600-\u06ff]", sentence) for sentence in said.values())


@pytest.mark.parametrize(("error", "word"), [
    (OSError(28, "No space left on device"), "disk"),
    (OSError("[('a', 'b', \"[WinError 112] There is not enough space on the disk\")]"), "disk"),
    (postgres.PostgresError("pg_ctl start failed"), "database"),
    (postgres.PostgresError("pg_dump: could not write: No space left on device"), "disk"),
    (UpdateError("The new version didn't answer.", why="no_answer"), "no_answer"),
    (ValueError("something else"), None),
])
def test_the_word_for_an_error(error, word):
    assert postgres.why(error) == word
