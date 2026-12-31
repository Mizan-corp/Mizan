"""What one module asks another (app/framework/questions.py): a misspelled question would be answered "nobody knows" for
ever, so every one asked in the code is answered by one module."""
import ast
from pathlib import Path

from app.framework import questions

APP = Path(__file__).resolve().parents[1] / "app"


def _asked() -> dict[str, str]:
    found = {}
    for file in APP.rglob("*.py"):
        source = file.read_text(encoding="utf-8")
        if "questions" not in source or file.name == "questions.py":
            continue
        for call in ast.walk(ast.parse(source)):
            if isinstance(call, ast.Call) and getattr(call.func, "id", getattr(call.func, "attr", "")) == "ask":
                name = call.args[1] if len(call.args) > 1 else None
                assert isinstance(name, ast.Constant), f"{file}:{call.lineno}: a question is asked by its name, written there"
                found[name.value] = f"{file}:{call.lineno}"
    return found


def test_every_question_is_answered_by_one_module():
    assert questions.problems() == []
    assert {q: at for q, at in _asked().items() if q not in questions._answers()} == {}
    assert {"shifts.short", "person.salaried"} <= set(questions._answers())
