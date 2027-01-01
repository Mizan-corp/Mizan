"""Every kind of file the app stores, and who may have one.

On the cloud nginx gives everything in the uploads folder to whoever has its address (deploy/server/), and scanned supplier
invoices were in it. A kind that isn't in KINDS fails here, so whoever adds one says first whether anybody may see it:

- PUBLIC: a picture a shop shows. nginx serves it to anyone.
- PAPER: stored beside the pictures (`files.store`), read only at /api/uploads by who holds its permission
  (`uploads_readback._KIND_PERM`). nginx refuses it, and so does a shop's own server.
- PRIVATE: stored with `files.store_private`, in a folder that has no address. The choice for a new kind that isn't a picture.
"""
import ast
import re
import subprocess
import unittest
import uuid
from pathlib import Path

from test_uploads_readback import TID, FakeDB, InstalledServer, file_row, user_with

from app.framework import files, shape
from app.framework import uploads_readback as readback

ROOT = Path(__file__).resolve().parents[4]
PUBLIC, PAPER, PRIVATE = "public", "paper", "private"
KINDS = {
    "logo": PUBLIC, "logo_icon": PUBLIC, "logo_width": PUBLIC, "cover": PUBLIC,
    "product_image": PUBLIC, "product_image_width": PUBLIC, "site_image": PUBLIC, "site_image_width": PUBLIC,
    "po_invoice": PAPER,
    "clinic_image": PRIVATE, "clinic_signature": PRIVATE,
    # Any module's, on the pages it brings to the site (framework/public_pages.py): the website gives it out while one shows it.
    "record_photo": PUBLIC, "record_photo_width": PUBLIC,
}
COMING = {"record_photo", "record_photo_width"}  # the first module that stores them isn't in yet
# A kind that is worked out where it is stored: what it can be.
WORKED_OUT = {"width_kind": files.WIDTH_KINDS}


def _kind_of(value: ast.expr, constants: dict[str, str]) -> tuple[str, ...]:
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return (value.value,)
    if isinstance(value, ast.Name) and value.id in constants:
        return (constants[value.id],)
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in WORKED_OUT:
        return WORKED_OUT[value.func.id]
    return ()


def stored() -> dict[str, set[str]]:
    """{kind: the functions that store it}, read from the code: a call of `store` or `store_private` that names a kind."""
    found: dict[str, set[str]] = {}
    unread = []
    for part in ("system", "owner", "website", "admin"):
        for path in sorted((ROOT / part).rglob("*.py")):
            if {"tests", "node_modules", ".venv"} & set(path.relative_to(ROOT).parts):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            constants = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                         and isinstance(n.value.value, str) for t in n.targets if isinstance(t, ast.Name)}
            for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
                name = getattr(call.func, "attr", getattr(call.func, "id", None))
                kind = next((k.value for k in call.keywords if k.arg == "kind"), None)
                if name not in ("store", "store_private") or kind is None:
                    continue
                kinds = _kind_of(kind, constants)
                if not kinds:
                    unread.append(f"{path.relative_to(ROOT)}:{call.lineno}")
                for k in kinds:
                    found.setdefault(k, set()).add(name)
    assert not unread, f"the kind stored here can't be read from the code; write it out, or add it to WORKED_OUT: {unread}"
    return found


def upload_blocks() -> list[str]:
    """Each place where nginx serves the uploads folder: the website, the app, and the shops' own sites."""
    shops = subprocess.run(["sh", str(ROOT / "deploy/server/storefront-hosts.sh"), "{slug}-c.allmizan.live"],
                           capture_output=True, text=True, check=True).stdout
    text = (ROOT / "deploy/server/nginx.conf").read_text(encoding="utf-8") + shops
    found = re.findall(r"^    location \^~ /uploads/ \{\n(.*?)^    \}$", text, re.M | re.S)
    assert len(found) == text.count("alias /data/uploads/") == 3, "a place that serves the folder isn't read by this test"
    return found


class Kinds(unittest.TestCase):
    def test_every_kind_the_app_stores_is_listed(self):
        self.assertEqual(set(stored()) | COMING, set(KINDS), "say here whether anybody may see it")

    def test_each_is_stored_where_its_listing_says(self):
        for kind, by in stored().items():
            self.assertEqual(by, {"store_private" if KINDS[kind] == PRIVATE else "store"}, kind)

    def test_a_modules_private_files_are_deleted_with_its_records(self):
        said = {kind: module for module in shape.switching() for kind in shape.files_of(module)}
        self.assertEqual(set(said), {k for k, is_ in KINDS.items() if is_ == PRIVATE}, "FILES in the module's switching.py")
        for module in set(said.values()):
            self.assertEqual(len(shape._told(module, "NOT_IN_THE_COPY") or ()), 2, module)

    def test_nginx_gives_pictures_and_refuses_papers(self):
        for block in upload_blocks():
            refused = re.findall(r"location ~ (\S+) \{ return 404; \}", block)
            for kind, is_ in KINDS.items():
                address = f"/uploads/t/{TID}/{kind}/{uuid.uuid4()}-deadbeef.pdf"
                self.assertEqual(any(re.search(r, address) for r in refused), is_ == PAPER, kind)

    def test_a_paper_names_its_permission_and_no_site_shows_one(self):
        papers = {k for k, is_ in KINDS.items() if is_ == PAPER}
        self.assertEqual(set(readback._KIND_PERM), papers)
        source = (ROOT / "website/backend/website_api/routers/uploads.py").read_text(encoding="utf-8")
        shown = set(ast.literal_eval(re.search(r"^PUBLIC_KINDS = (\(.*?\))", source, re.M | re.S).group(1)))
        self.assertLessEqual(shown, {k for k, is_ in KINDS.items() if is_ == PUBLIC})


class OnInstalled(InstalledServer, unittest.IsolatedAsyncioTestCase):
    async def test_a_shops_own_server_refuses_papers_and_private_files(self):
        for kind, is_ in KINDS.items():
            if is_ == PUBLIC:
                continue
            rel = f"t/{TID}/{kind}/{uuid.uuid4()}-deadbeef.pdf"
            file = Path(self._dir.name, rel)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"a paper")  # there, even for a kind that never is
            row = file_row(rel) if is_ == PAPER else None
            for user, wanted in ((None, 401), (user_with(), 404)):
                status, _, body = await self._get("/uploads/" + rel, FakeDB(row), user=user)
                self.assertEqual((status, b"a paper" in body), (wanted, False), f"{kind}, {'signed in' if user else 'not signed in'}")
