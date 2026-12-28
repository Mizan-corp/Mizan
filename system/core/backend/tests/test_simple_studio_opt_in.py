"""The Simple Studio flag (ADR-017 D6): the server setting, unchanged, or the workspace's own
opt-in (`site.simple_studio` = {"enabled": true}), and PUT /site/simple/opt-in that records it.

Mocked session, like tests/test_simple_product_switches.py.
"""
import asyncio
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import get_db  # noqa: E402
from app.dependencies import get_current_user  # noqa: E402
from app.platform.settings.models import StoreSetting  # noqa: E402
from app.platform.site import simple_flag  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

T = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')


def run(coro):
    return asyncio.run(coro)


def session(slug='wirya', opt_in=None):
    """db.scalar answers the tenant slug query and the opt-in row query by what was asked."""
    db = MagicMock()
    asked = []

    async def scalar(query):
        text = str(query)
        asked.append(text)
        if 'tenants' in text:
            return slug
        if 'store_settings' in text:
            return opt_in
        raise AssertionError(text)
    db.scalar = scalar
    db.asked = asked
    return db


def enabled(env, **kw):
    with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', env):
        db = session(**kw)
        return run(simple_flag.simple_studio_enabled(db, T)), db


class EnvPathTests(unittest.TestCase):
    """The server setting behaves exactly as before the opt-in existed."""

    def test_star_turns_every_workspace_on_without_reading_the_opt_in(self):
        on, db = enabled('*')
        self.assertTrue(on)
        self.assertFalse(any('store_settings' in q for q in db.asked))

    def test_a_listed_slug_is_on(self):
        self.assertTrue(enabled(' Wirya , other', slug='wirya')[0])

    def test_an_unlisted_slug_without_opt_in_is_off(self):
        self.assertFalse(enabled('other', slug='wirya')[0])

    def test_empty_setting_without_opt_in_is_off(self):
        self.assertFalse(enabled('')[0])

    def test_no_workspace_is_off_even_with_star(self):
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', '*'):
            token = current_tenant_id.set(None)
            try:
                self.assertFalse(run(simple_flag.simple_studio_enabled(MagicMock())))
            finally:
                current_tenant_id.reset(token)


class OptInPathTests(unittest.TestCase):
    def test_the_opt_in_turns_it_on_with_no_server_setting(self):
        self.assertTrue(enabled('', opt_in='{"enabled": true}')[0])

    def test_the_opt_in_turns_on_a_workspace_the_setting_does_not_list(self):
        self.assertTrue(enabled('other', slug='wirya', opt_in='{"enabled": true}')[0])

    def test_only_exactly_enabled_true_counts(self):
        for raw in (None, '{"enabled": false}', '{"enabled": "true"}', '{"enabled": 1}', 'true', '[]', 'not json'):
            self.assertFalse(enabled('', opt_in=raw)[0], raw)

    def test_the_bound_workspace_is_read_when_none_is_given(self):
        token = current_tenant_id.set(T)
        try:
            with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', ''):
                self.assertTrue(run(simple_flag.simple_studio_enabled(session(opt_in='{"enabled": true}'))))
        finally:
            current_tenant_id.reset(token)


class NewWorkspaceDefaultTests(unittest.TestCase):
    """Workspaces created from now on start with the Simple Studio on (the opt-in row is written
    at creation); a workspace without the row is unchanged."""

    def _create(self, **kw):
        from app.platform.tenancy import service

        added = []
        db = MagicMock()
        db.add = added.append
        db.flush = AsyncMock()
        with patch.object(service, 'unique_slug', AsyncMock(return_value='new-shop')), \
                patch.object(service, 'bind_tenant', AsyncMock()), \
                patch('app.platform.permissions.access.set_access', AsyncMock()), \
                patch('app.activities.general.modules.finance.services.safes.ensure_default_safe', AsyncMock()), \
                patch('app.activities.general.modules.inventory.services.warehouses.ensure_main_branch', AsyncMock()), \
                patch.object(service, 'set_active_modules', AsyncMock()), \
                patch('app.platform.licensing.services.licences.ensure_licence', AsyncMock()):
            tenant, _ = run(service.create_workspace(
                db, name='New shop', sector='retail', scale='small', admin_username='owner',
                admin_full_name='Owner', admin_password_hash='x', demo_data=False, **kw))
        return tenant, [r for r in added if isinstance(r, StoreSetting) and r.key == simple_flag.OPT_IN_KEY]

    def test_a_new_workspace_gets_the_opt_in(self):
        tenant, rows = self._create()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].tenant_id, json.loads(rows[0].value)), (tenant.id, {'enabled': True}))
        self.assertTrue(simple_flag.opted_in(rows[0].value))

    def test_an_on_premise_registration_writes_nothing(self):
        self.assertEqual(self._create(deployment_mode='desktop')[1], [])

    def test_a_workspace_without_the_row_is_unchanged(self):
        self.assertFalse(enabled('', opt_in=None)[0])
        self.assertFalse(enabled('', opt_in='{"enabled": false}')[0])


class KitFollowsTheFlagTests(unittest.TestCase):
    """The kit's state and endpoints read the same rule (server setting or opt-in)."""

    def test_state_enabled_reads_the_opt_in_row(self):
        from app.platform.site.simple import service
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', ''):
            self.assertTrue(service.is_enabled_for('wirya', '{"enabled": true}'))
            self.assertFalse(service.is_enabled_for('wirya', '{"enabled": false}'))
            self.assertFalse(service.is_enabled_for('wirya'))
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', 'wirya'):
            self.assertTrue(service.is_enabled_for('wirya', None))

    def test_build_endpoints_answer_404_until_the_flag_or_opt_in(self):
        from app.platform.site.simple import router as kit_router, service
        app = FastAPI()

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=T, effective_permissions=frozenset({'site.design'}))

        async def db():
            yield MagicMock()
        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(kit_router.router)
        client = TestClient(app)
        body = {'state_token': 'a' * 64, 'name': {'ar': 'وريا'}, 'whatsapp': None, 'logo': {'kind': 'none'},
                'colors': {'primary': '#B3412A', 'dark': '#2B1712'}, 'languages': ['ar'], 'activity': 'retail',
                'sells': {'products': False, 'services': False, 'track': False, 'accounts': False}}
        flag = {'on': False}

        async def enabled(*_):
            return flag['on']
        with patch('app.platform.site.simple_flag.simple_studio_enabled', enabled), \
                patch.object(service, 'preview', AsyncMock(return_value={'plan': []})):
            self.assertEqual(client.post('/site/simple/build/preview', json=body).status_code, 404)
            flag['on'] = True
            r = client.post('/site/simple/build/preview', json=body)
            self.assertEqual((r.status_code, r.json()), (200, {'plan': []}))


class OptInRouteTests(unittest.TestCase):
    def setUp(self):
        from app.platform.site.simple_opt_in import router

        self.perms = {'site.design'}
        self.row = None
        self.added = []
        self.db = MagicMock()
        self.db.execute = AsyncMock()
        self.db.commit = AsyncMock()
        self.db.add = lambda row: self.added.append(row)

        async def scalar(query):
            if 'tenants' in str(query):
                return 'wirya'
            return self.row
        self.db.scalar = scalar
        app = FastAPI()

        @app.middleware('http')
        async def bind(request, call_next):
            token = current_tenant_id.set(T)
            try:
                return await call_next(request)
            finally:
                current_tenant_id.reset(token)

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=T, effective_permissions=frozenset(self.perms))

        async def db():
            yield self.db

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(router)
        self.client = TestClient(app)
        self.audit = AsyncMock()
        self.patches = [patch('app.platform.audit.service.log', self.audit),
                        patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', '')]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def test_turning_it_on_records_the_opt_in_and_audits(self):
        r = self.client.put('/site/simple/opt-in', json={'enabled': True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'opted_in': True, 'env': False, 'enabled': True})
        self.assertEqual(len(self.added), 1)
        self.assertIsInstance(self.added[0], StoreSetting)
        self.assertEqual((self.added[0].key, json.loads(self.added[0].value)), ('site.simple_studio', {'enabled': True}))
        self.assertEqual(self.added[0].tenant_id, T)
        self.audit.assert_awaited_once()
        args, kwargs = self.audit.call_args
        self.assertEqual(args[1:3], ('site_simple_studio_opt_in', 'enable'))
        self.assertEqual(kwargs['changes'], {'enabled': True, 'previous': False})
        self.db.commit.assert_awaited_once()

    def test_turning_it_off_returns_the_workspace_to_todays_studio(self):
        self.row = StoreSetting(tenant_id=T, key='site.simple_studio', value='{"enabled": true}')
        r = self.client.put('/site/simple/opt-in', json={'enabled': False})
        self.assertEqual(r.json(), {'opted_in': False, 'env': False, 'enabled': False})
        self.assertEqual(json.loads(self.row.value), {'enabled': False})
        self.assertEqual(self.audit.call_args[0][2], 'disable')

    def test_the_server_setting_still_wins_when_the_opt_in_is_off(self):
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', 'wirya'):
            r = self.client.put('/site/simple/opt-in', json={'enabled': False})
        self.assertEqual(r.json(), {'opted_in': False, 'env': True, 'enabled': True})

    def test_the_same_value_again_writes_no_audit_row(self):
        self.row = StoreSetting(tenant_id=T, key='site.simple_studio', value='{"enabled": true}')
        self.assertEqual(self.client.put('/site/simple/opt-in', json={'enabled': True}).status_code, 200)
        self.audit.assert_not_awaited()

    def test_it_needs_site_design(self):
        self.perms = {'inventory'}
        self.assertEqual(self.client.put('/site/simple/opt-in', json={'enabled': True}).status_code, 403)
        self.assertEqual(self.added, [])

    def test_the_body_is_strict(self):
        self.assertEqual(self.client.put('/site/simple/opt-in', json={'enabled': 'yes'}).status_code, 422)
        self.assertEqual(self.client.put('/site/simple/opt-in', json={'enabled': True, 'x': 1}).status_code, 422)


if __name__ == '__main__':
    unittest.main()
