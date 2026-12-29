"""The app's own pages on an on-site install say what they may load, as the cloud's do (deploy/server/tests/test_csp.py
compares the two). The API's answers are left alone: the shop's public pages carry their own policy."""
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
