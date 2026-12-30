"""Every kind of document in the archive has a name in Arabic and in English, and a return is read as a return: in the list, in
the filter, on its own and on paper. It is filed as an invoice, and its saved row is never rewritten: an earlier release knows
only the kinds of its day (framework/archived.py)."""
import os
import re
import uuid

import pytest

from app.framework.archived import filed_as, reads_as
from app.platform.archive.kinds import NAMES
from app.platform.archive.models import DocType
from tests.test_print_receipt import cleanup_db_connections, words  # noqa: F401
from tests.test_reporting import _client, _scenario, _sql, _token

on_postgres = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
ARABIC = re.compile(r"[\u0600-\u06ff]")


def test_every_kind_has_a_name_of_its_own_in_both_languages():
    kinds = {*(t.value for t in DocType), *reads_as()}
    assert kinds - NAMES.keys() == set(), "a kind with no name: add it to app/catalog/document_kinds.json"
    assert NAMES.keys() - kinds == set(), "a name of no kind"
    for lang in ("ar", "en"):
        said = [NAMES[k].get(lang, "").strip() for k in NAMES]
        assert all(said) and len(set(said)) == len(said), lang
    assert all(ARABIC.search(n["ar"]) and not ARABIC.search(n["en"]) and "_" not in n["ar"] + n["en"] for n in NAMES.values())


def test_what_is_read_as_another_kind_is_filed_as_one_an_earlier_release_knows():
    assert {filed_as(k) for k in reads_as()} <= {t.value for t in DocType}
    assert not reads_as().keys() & {t.value for t in DocType}


@on_postgres
async def test_the_database_files_no_kind_without_a_name():
    env = await _scenario()
    filed = {r[0] for r in await _sql(env, "SELECT unnest(enum_range(NULL::doc_type_enum))::text")}
    assert filed == {t.value for t in DocType}


@on_postgres
async def test_a_return_is_a_return_everywhere_and_its_row_is_as_it_was_saved():
    env = await _scenario()
    t, ret = env["tenant_id"], (await _sql(env, "SELECT id, invoice_number FROM sales WHERE return_of = :s", s=env["returned_sale"]))[0]
    for kind in DocType:
        await _sql(env, "INSERT INTO archived_documents (id, tenant_id, doc_number, doc_type, amount, metadata) VALUES (gen_random_uuid(), :t, :n, :k, 5, '{}')",
                   t=t, n=f"DOC-{kind.value}", k=kind.value)
    # It says it is a return, but no sale says so.
    await _sql(env, "INSERT INTO archived_documents (id, tenant_id, doc_number, doc_type, amount, ref_id, metadata) "
                    "VALUES (gen_random_uuid(), :t, 'RET-GONE', 'sale_invoice', 5, :r, '{\"type\": \"return\"}')", t=t, r=uuid.uuid4())

    async def saved():
        return [tuple(r) for r in await _sql(env, "SELECT id, xmin::text, a::text FROM archived_documents a WHERE tenant_id = :t ORDER BY id", t=t)]

    before, headers = await saved(), {"Authorization": f"Bearer {_token(env['users']['manager'], t)}"}
    async with _client() as c:
        async def listed(**params) -> dict[str, str]:
            r = await c.get("/archive", params={"limit": 1000, **params}, headers=headers)
            assert r.status_code == 200, r.text
            return {d["id"]: d["doc_type"] for d in r.json()}

        every = await listed()
        assert len(every) == len(before)
        by_kind = {kind: await listed(doc_type=kind) for kind in NAMES}
        assert {i: k for found in by_kind.values() for i, k in found.items()} == every
        assert sum(map(len, by_kind.values())) == len(every)  # no document is of two kinds
        assert all(set(found.values()) == {kind} for kind, found in by_kind.items())

        [returned] = by_kind["sale_return"]
        assert await _sql(env, "SELECT 1 FROM archived_documents WHERE id = :i AND ref_id = :r AND doc_type = 'sale_invoice'", i=uuid.UUID(returned), r=ret[0])
        assert (await c.get(f"/archive/{returned}", headers=headers)).json()["doc_type"] == "sale_return"
        refused = await c.delete(f"/archive/{returned}", headers=headers)
        assert refused.status_code == 400 and "(مرتجع بيع)" in refused.text and "sale_" not in refused.text
        gone = (await _sql(env, "SELECT id FROM archived_documents WHERE tenant_id = :t AND doc_number = 'RET-GONE'", t=t))[0][0]
        assert every[str(gone)] == "sale_invoice"

        token = _token(env["users"]["manager"], t, scope="print")
        for doc, kind in every.items():
            page = await c.get(f"/print/archive/{doc}", params={"token": token})
            assert page.status_code == 200 and NAMES[kind]["ar"] in words(page.text), kind
        paper = words((await c.get(f"/print/archive/{returned}", params={"token": token})).text)
        assert f"الفاتورة الأصلية {(await _sql(env, 'SELECT invoice_number FROM sales WHERE id = :i', i=env['returned_sale']))[0][0]}" in paper
        assert "original_invoice" not in paper and "return" not in paper
    assert await saved() == before


@on_postgres
async def test_the_paper_prints_no_word_of_the_software():
    """What a document was filed with is printed under its name; ids, states and keys nobody named are not."""
    env = await _scenario()
    t, at, doc = env["tenant_id"], uuid.uuid4(), uuid.uuid4()
    await _sql(env, "INSERT INTO archived_documents (id, tenant_id, doc_number, doc_type, amount, metadata) VALUES (:i, :t, 'DEP-7', 'safe_deposit', 5, CAST(:m AS jsonb))",
               i=doc, t=t, m=f'{{"safe_name": "الخزنة الكبيرة", "deposited_by": "منى", "from_id": "{at}", "status": "sent", "mode": "retail", "made_up": "زيادة"}}')
    async with _client() as c:
        page = words((await c.get(f"/print/archive/{doc}", params={"token": _token(env["users"]["manager"], t, scope="print")})).text)
    assert "إيداع في الخزنة DEP-7" in page and "الخزنة الخزنة الكبيرة" in page and "سلّم منى" in page
    assert not [x for x in ("safe_deposit", "safe_name", str(at), "sent", "retail", "made_up", "زيادة") if x in page]
