"""Audit service writes only columns the canonical model/migrations guarantee.

Fresh databases are provisioned from the model + migration suite, which carry
action_type / details / reason (never the legacy action / changes / note names
the raw SQL once targeted). These tests pin the repair: the INSERT must use
exactly the model-guaranteed columns, with the public log() arguments mapped
onto them, so every audited write (product deactivate, stock ops, ...) works
on any correctly provisioned database.
"""
import ast
import itertools
import json
import re
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

from app.platform.audit import service
from app.platform.audit.models import AuditLog
from app.platform.tenancy.context import current_tenant_id

A = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
UID = uuid.UUID('b2c075bd-43bd-5924-a645-d53079717d60')
EID = uuid.UUID('c3d186ce-54ce-6a35-b756-e64180828e71')

MODEL_COLUMNS = {c.name for c in AuditLog.__table__.columns}


def insert_columns(sql):
    m = re.search(r'INSERT INTO audit_log\s*\(([^)]*)\)', sql)
    assert m, sql
    return {c.strip() for c in m.group(1).split(',')}


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)
        self.db = AsyncMock()

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    async def test_write_uses_only_model_guaranteed_columns(self):
        await service.log(self.db, 'product', 'deactivate', UID, 'Owner', EID, {'name': 'X'}, 'note')
        sql = self.db.execute.call_args.args[0].text
        cols = insert_columns(sql)
        assert cols <= MODEL_COLUMNS, (cols - MODEL_COLUMNS)
        assert {'id', 'tenant_id', 'entity_type', 'entity_id', 'action_type', 'user_id', 'user_name', 'details', 'reason', 'branch_id'} == cols

    async def test_arguments_map_onto_canonical_columns(self):
        await service.log(self.db, 'product', 'deactivate', UID, 'Owner', EID, {'name': 'X'}, 'sp')
        params = self.db.execute.call_args.args[1]
        assert params['tenant_id'] == A and params['entity_type'] == 'product' and params['entity_id'] == EID
        assert uuid.UUID(params['id'])  # raw SQL bypasses the ORM default; id must be supplied
        assert params['action_type'] == 'deactivate' and params['user_id'] == UID and params['user_name'] == 'Owner'
        assert json.loads(params['details']) == {'name': 'X'} and params['reason'] == 'sp'

    async def test_empty_changes_write_null_details_not_json_null(self):
        for changes in (None, {}):
            self.db.reset_mock()
            await service.log(self.db, 'product', 'update')
            params = self.db.execute.call_args.args[1]
            assert params['details'] is None and params['reason'] is None

    async def test_without_tenant_writes_model_columns_only(self):
        current_tenant_id.reset(self.t)
        self.t = current_tenant_id.set(None)
        await service.log(self.db, 'product', 'deactivate', UID, 'Owner', EID)
        sql = self.db.execute.call_args.args[0].text
        cols = insert_columns(sql)
        assert cols <= MODEL_COLUMNS and 'tenant_id' not in cols
        assert 'id' in cols  # no server default on audit_log.id; omitting it breaks fresh DBs (23502)
        params = self.db.execute.call_args.args[1]
        assert 'tenant_id' not in params and params['action_type'] == 'deactivate'
        assert uuid.UUID(params['id'])

    def test_model_columns_match_migration_suite(self):
        from app.db import migrations
        src = '\n'.join(str(step) for _, step in migrations.MIGRATIONS)
        for col in ('action_type', 'reason', 'details'):
            assert f'ADD COLUMN IF NOT EXISTS {col} text' in src, col
        assert 'ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS branch_id uuid' in src


class WhatChanged(unittest.TestCase):
    def test_only_real_changes_are_kept(self):
        changed = service.changed
        assert changed({'price': Decimal('12.00'), 'name': 'X', 'id': A}, {'price': 12, 'name': 'X', 'id': str(A)}) == {}
        assert changed({'limit': None}, {'limit': 0}) == {'limit': {'from': None, 'to': 0}}  # no limit isn't a limit of 0
        assert changed({'on': None, 'note': None}, {'on': False, 'note': ''}) == {'on': {'from': None, 'to': False}}
        assert changed({'extra': {'a': 1, 'b': 2}}, {'extra': {'a': 1, 'b': 3}}) == {'extra': {'from': {'b': 2}, 'to': {'b': 3}}}

    def test_private_values_and_long_texts_stay_out(self):
        assert service.changed({'phone': '010'}, {'phone': '011'}, private=('phone',)) == {'phone': {'hidden': True}}
        assert service.changed({}, {'smtp_password': 'x', 'access_token': 'y'}) == {'smtp_password': {'hidden': True}, 'access_token': {'hidden': True}}
        assert len(service.changed({'about': ''}, {'about': 'x' * 5000})['about']['to']) < 250


def _names(entity, action) -> list[tuple[str, str]]:
    """The two names as they are written there; both ways of `one if … else other`, together when both turn on the same thing."""
    for arg in (entity, action):
        if isinstance(arg, ast.IfExp):
            ways = []
            for way in ('body', 'orelse'):
                pair = [getattr(a, way) if isinstance(a, ast.IfExp) and ast.dump(a.test) == ast.dump(arg.test) else a for a in (entity, action)]
                ways += _names(*pair)
            return ways
    written = [a.value for a in (entity, action) if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    return [tuple(written)] if len(written) == 2 else []


def _recorded():
    """(file, entity type, action) of every row the code writes whose two names are written out there."""
    from app.framework.loader import APP_DIR

    for path in APP_DIR.rglob('*.py'):
        source = path.read_text(encoding='utf8')
        if 'audit.service' not in source and 'audit import service' not in source and '_audit(' not in source:
            continue
        for call in ast.walk(ast.parse(source)):
            if not isinstance(call, ast.Call) or 'hr/' in path.as_posix():
                continue  # HR keeps its own log
            name = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, 'id', '')
            if name in ('log', 'audit_log', '_audit'):
                for entity, action in {names for two in itertools.combinations(call.args[1:4], 2) for names in _names(*two)}:
                    yield path.relative_to(APP_DIR).as_posix(), entity, action


def test_every_recorded_action_has_a_name_in_both_languages():
    from app.platform.audit.actions import action_of, by_owner

    calls = list(_recorded())
    assert len(calls) > 100
    unnamed = sorted({f'{entity}.{action} ({path})' for path, entity, action in calls if action_of(entity, action) is None})
    assert not unnamed, f'declare them in their owner\'s audited.py: {unnamed}'
    names = [name for actions in by_owner().values() for name in actions]
    assert len(names) == len(set(names)), 'two owners name the same action'
    for actions in by_owner().values():
        for name, action in actions.items():
            assert '.' in name and action.ar and action.en, name


def test_each_thing_done_to_a_repair_ticket_has_a_name_of_its_own():
    """Moving a device to another branch, and handing one over with no invoice, were both read as «تصحيح اسم أو رقم العميل»:
    they were kept under the action that had that name."""
    from app.framework.loader import APP_DIR
    from app.platform.audit.actions import declared

    done = []
    for path in sorted((APP_DIR / 'activities/general/modules/repairs').rglob('*.py')):
        for call in ast.walk(ast.parse(path.read_text(encoding='utf8'))):
            if isinstance(call, ast.Call) and getattr(call.func, 'id', getattr(call.func, 'attr', '')) in ('audit_log', 'log') and len(call.args) > 2:
                action = call.args[2]
                assert isinstance(action, ast.Constant), f'{path.name}:{call.lineno}: write the action out, so this can read it'
                done.append(f'repair_ticket.{action.value}')
    assert len(done) >= 3
    assert not (unnamed := set(done) - set(declared())), f'declare them in repairs/audited.py: {unnamed}'
    assert 'repair_ticket.update' not in done, 'say what was done, not that something was'
    assert not (twice := {a for a in done if done.count(a) > 1}), f'one name for two different things: {twice}'


def test_money_taken_before_an_invoice_has_a_name_for_each_thing_done_to_it():
    """`held.py` hands its actions to a helper of its own, so the check above doesn't see them."""
    from app.activities.general.modules.sales.services import held
    from app.platform.audit.actions import declared

    calls = [c for c in ast.walk(ast.parse(Path(held.__file__).read_text(encoding='utf8')))
             if isinstance(c, ast.Call) and getattr(c.func, 'id', '') == '_audit']
    done = {f'held_payment.{c.args[1].value}' for c in calls}
    assert len(done) >= 4 and not (unnamed := done - set(declared())), f'declare them in sales/audited.py: {unnamed}'


def test_every_platform_part_that_names_actions_is_read():
    from app.framework.loader import PLATFORM_DIR
    from app.platform.audit.actions import by_owner

    folders = {str(p.parent.name) for p in PLATFORM_DIR.glob('*/audited.py')}
    assert folders <= {owner.removeprefix('platform/') for owner in by_owner()}


if __name__ == '__main__':
    unittest.main()
