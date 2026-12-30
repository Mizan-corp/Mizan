"""One share of a folder's test files: python shard.py <folder> <share> <shares>, printed on one line.

The list is read from the folder, so a new file is in exactly one share without being added anywhere.
A file is never divided. The shares are evened out by the number of tests in each file.
"""

import re
import sys
from pathlib import Path


def shares(folder: Path, count: int) -> list[list[str]]:
    files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("test_*.py")}
    weight = {name: len(re.findall(r"^\s*(?:async )?def test_", p.read_text(encoding="utf-8"), re.M)) + 1 for name, p in files.items()}
    out: list[list[str]] = [[] for _ in range(count)]
    load = [0] * count
    for name in sorted(files, key=lambda n: (-weight[n], n)):
        i = load.index(min(load))
        out[i].append(name)
        load[i] += weight[name]
    return [sorted(names) for names in out]


if __name__ == "__main__":
    folder, share, count = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    if not 1 <= share <= count:
        sys.exit(f"share {share} of {count}")
    names = shares(folder, count)[share - 1]
    if not names:
        sys.exit(f"{folder}: nothing in share {share} of {count}")
    print(*(f"{folder.as_posix()}/{name}" for name in names))
