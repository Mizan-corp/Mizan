"""Studio side of the per-workspace public host: address and activation slug."""
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock

from fastapi import HTTPException

from app.core.config import settings
from app.platform.site import service
from app.platform.tenancy.context import current_tenant_id

SHAPES = [
    ("{slug}.c.example.test", "shop-one.c.example.test"),
    (".c.example.test", "shop-one.c.example.test"),
    ("*.c.example.test", "shop-one.c.example.test"),
    ("{slug}-c.example.test", "shop-one-c.example.test"),
    ("site-{slug}.example.test", "site-shop-one.example.test"),
]


class PublicSlugTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._saved = settings.PUBLIC_SITE_HOST
        self._tok = current_tenant_id.set(uuid.uuid4())

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved
        current_tenant_id.reset(self._tok)

    def db_with_slug(self, value):
        db = AsyncMock()
        res = MagicMock()
        res.scalar.return_value = value
        db.execute.return_value = res
        return db

    async def test_literal_host_keeps_the_fixed_studio_slug_and_never_reads_tenant(self):
        settings.PUBLIC_SITE_HOST = "c.example.test"
        db = self.db_with_slug("shop-one")
        self.assertEqual(await service._site_slug(db), "studio")
        self.assertEqual(service._public_host_for("studio"), "c.example.test")
        db.execute.assert_not_awaited()

    async def test_every_configured_shape_uses_the_tenant_slug(self):
        for configured, host in SHAPES:
            settings.PUBLIC_SITE_HOST = configured
            slug = await service._site_slug(self.db_with_slug("Shop-One"))
            self.assertEqual(slug, "shop-one", configured)
            self.assertEqual(service._public_host_for(slug), host, configured)

    async def test_workspace_without_a_slug_is_refused(self):
        settings.PUBLIC_SITE_HOST = "{slug}-c.example.test"
        with self.assertRaises(HTTPException):
            await service._site_slug(self.db_with_slug(None))
