"""The refusals' English (frontend/src/lib/refusals.ts) is found by the Arabic the server writes. A sentence changed
here and not there would quietly lose its English, so each one there must still be written somewhere in the backends."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
REFUSALS = ROOT / "system/core/frontend/src/lib/refusals.ts"
BACKENDS = ("system/core/backend/app", "owner/backend", "website/backend")
# Said with the reason filled in: the sentence and its second half are written apart.
APART = "«{}» لسه من غير سعر، فما ينفعش يتباع. "


def _written() -> set[str]:
    """Every text in the backends, with {} for what is filled in."""
    out = set()
    for root in BACKENDS:
        for path in (ROOT / root).rglob("*.py"):
            for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Constant) and isinstance(n.value, str):
                    out.add(re.sub(r"\{\w+\}", "{}", n.value))
                elif isinstance(n, ast.JoinedStr):
                    out.add("".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values))
    return out


def test_every_translated_refusal_is_one_the_server_still_writes():
    pairs = re.findall(r'^  "(.+?)": "(.+)",$', REFUSALS.read_text(encoding="utf-8"), re.M)
    assert len(pairs) > 100
    written = _written()
    lost = [ar for ar, _ in pairs if ar not in written and not (ar.startswith(APART) and ar.removeprefix(APART) in written)]
    assert lost == []
    # The English may leave out the last of what is filled in, never ask for more.
    assert [ar for ar, en in pairs if ar.count("{}") < en.count("{}")] == []
    assert len({ar for ar, _ in pairs}) == len(pairs)
