"""The app's own pages on an on-site install say what they may load, as the cloud's do (deploy/server/tests/test_csp.py
compares the two). The API's answers are left alone: the shop's public pages carry their own policy."""
import base64
import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.onprem.server import PAGE_POLICY, build_server_app


def test_the_apps_pages_carry_the_policy(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html>")
    (tmp_path / "assets" / "reader.wasm").write_bytes(b"\0asm")
    monkeypatch.setattr(settings, "MIZAN_WEB_DIR", str(tmp_path))
    api = FastAPI()
    api.get("/shop")(lambda: "a page with its own policy")
    client = TestClient(build_server_app(api))
    for path in ("/", "/c/shop/pos/new"):
        page = client.get(path)
        assert page.status_code == 200 and page.headers["content-security-policy"] == PAGE_POLICY, path
    reader = client.get("/assets/reader.wasm")
    assert reader.headers["content-type"] == "application/wasm"
    assert reader.headers["content-security-policy"] == PAGE_POLICY
    assert "content-security-policy" not in client.get("/api/shop").headers


def test_a_pages_own_script_may_run_and_no_other(tmp_path, monkeypatch):
    script = "\n  document.title = 'ميزان ما فتحش';\n"
    (tmp_path / "index.html").write_bytes(f'<!doctype html><script>{script}</script><script type="module" src="/a.js"></script>'.replace("\n", "\r\n").encode())
    (tmp_path / "other.html").write_text("<!doctype html>")
    monkeypatch.setattr(settings, "MIZAN_WEB_DIR", str(tmp_path))
    client = TestClient(build_server_app(FastAPI()))
    # The browser reads a page's CRLF as LF before it takes the hash.
    its_own = f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'"
    for path in ("/", "/c/shop/pos"):
        assert client.get(path).headers["content-security-policy"] == PAGE_POLICY.replace("script-src 'self'", f"script-src 'self' {its_own}"), path
    assert client.get("/other.html").headers["content-security-policy"] == PAGE_POLICY
