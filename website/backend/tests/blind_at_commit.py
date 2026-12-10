"""Make a mocked session go blind across a commit, the way the real one does.

The tenant binding is a transaction-local Postgres setting (`bind_tenant` runs
`set_config('app.tenant_id', ..., true)`), so any tenant-scoped statement that
runs after a commit sees no rows until the tenant is bound again. An AsyncMock
keeps answering after a commit, and that is how two real storefront defects
passed their tests (#359): a product address resolved after the commit always
came back empty, and the plaintext copy of a login code was never cleared once
a sender carried it.

Wrap the session with this: it answers every statement that runs while blind
empty, exactly like production, and records it, so a test can assert that the
code bound the tenant again before reading anything.
"""
import re
from unittest.mock import MagicMock

_BIND = re.compile(r"set_config\('app\.tenant_id'")


class BlindAtCommit:
    """`db.execute` / `db.commit` stay the same mocks; their behaviour changes."""

    def __init__(self, db):
        self.db = db
        self.blind = False
        self.violations: list[str] = []
        self._side = db.execute.side_effect
        db.execute.side_effect = self._execute
        db.commit.side_effect = self._commit

    def unblind(self) -> None:
        """The code bound the tenant again (a real or stubbed `bind_tenant`)."""
        self.blind = False

    async def _execute(self, stmt, params=None):
        text = str(getattr(stmt, "text", stmt))
        if _BIND.search(text):
            self.unblind()
            return await self._side(stmt, params)
        if self.blind:
            self.violations.append(text)
            empty = MagicMock()
            empty.first.return_value = None
            empty.all.return_value = []
            empty.rowcount = 0
            return empty
        return await self._side(stmt, params)

    async def _commit(self, *args, **kwargs):
        self.blind = True
