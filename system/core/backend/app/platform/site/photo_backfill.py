"""The widths of photos uploaded before their screen made any (`manage.py site photo-widths`).

One workspace at a time. Every Studio image, product photo and logo of it with no `site_media` row
is read from storage, prepared as an upload is (`images.prepare`) and recorded; the original and
its address are never touched. Each photo is its own transaction, so a run that stops half-way
keeps what it did, and a second run finds only what is left. `--dry-run` prepares every photo and
writes nothing: the bytes it reports are the bytes a real run stores.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time

KINDS_SQL = "f.kind = ANY(:kinds) AND f.content_type = ANY(:types)"


async def _workspace(db, tenant: str):
    from app.platform.site.versions import _workspaces

    found = await _workspaces(db, tenant)
    if len(found) != 1:
        raise LookupError(f"No single workspace is {tenant!r}.")
    return found[0]


async def backfill(sessionmaker, tenant: str, *, dry_run: bool = False, say=print) -> dict:
    """Make the missing widths of `tenant` (a slug or an id). Returns the counts and bytes."""
    from fastapi import HTTPException
    from sqlalchemy import select, text

    from app.framework import files
    from app.framework.files import WorkspaceFile
    from app.framework.storage import ensure_room
    from app.platform.site import images, photos
    from app.platform.tenancy.context import bind_tenant, current_tenant_id

    async with sessionmaker() as db:
        async with db.begin():
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            tid, slug = await _workspace(db, tenant)
    done = {"tenant": slug, "photos": 0, "already": 0, "made": 0, "files": 0, "bytes": 0, "originals": 0,
            "skipped": [], "stopped": None}
    try:
        async with sessionmaker() as db:
            await bind_tenant(db, tid)
            rows = (await db.execute(text(
                "SELECT f.id, m.id IS NOT NULL AS has FROM workspace_files f"
                " LEFT JOIN site_media m ON m.file_id = f.id AND m.tenant_id = f.tenant_id"
                f" WHERE f.tenant_id = :t AND {KINDS_SQL} ORDER BY f.created_at, f.id"
            ), {"t": tid, "kinds": list(photos.KINDS), "types": list(photos.TYPES)})).all()
        done["photos"] = len(rows)
        done["already"] = sum(1 for r in rows if r.has)
        for file_id in [r.id for r in rows if not r.has]:
            async with sessionmaker() as db:
                await bind_tenant(db, tid)
                row = (await db.execute(select(WorkspaceFile).where(
                    WorkspaceFile.tenant_id == tid, WorkspaceFile.id == file_id))).scalar_one_or_none()
                if row is None:
                    continue  # deleted since the list was read
                url, name = row.url, row.name
                data = await files.read_public(db, url)
                if data is None:
                    done["skipped"].append((url, "the file is not in the storage"))
                    continue
                try:
                    prepared = await asyncio.to_thread(images.prepare, data)
                except images.ImageRefused as err:
                    done["skipped"].append((url, str(err)))
                    continue
                widths = photos.useful(prepared, len(data))
                size = sum(len(w.data) for w in widths)
                await bind_tenant(db, tid)  # reading a file from the database backend ends the binding
                if not dry_run:
                    try:
                        await ensure_room(db, done["bytes"] + size)
                    except HTTPException:
                        done["stopped"] = "the workspace's storage is full"
                        break
                    try:
                        await photos.store_widths(db, row, prepared, widths, name)
                        await db.commit()
                    except Exception as err:
                        done["skipped"].append((url, f"could not store its widths: {type(err).__name__}"))
                        continue
                done["made"] += 1
                done["files"] += len(widths)
                done["bytes"] += size
                done["originals"] += len(data)
                say(f"  {url.rsplit('/', 1)[-1]}: {prepared.width} × {prepared.height}, {len(data) / 1024:.1f} KB; "
                    f"{len(widths)} widths, {size / 1024:.1f} KB")
    finally:
        current_tenant_id.set(None)
    return done


async def _main(args: argparse.Namespace) -> int:
    from app.db.base import AsyncSessionLocal, engine
    from app.models.registry import load_all_models
    from app.platform.tenancy.context import install_tenancy_events

    load_all_models()
    install_tenancy_events()
    print(f"Photo widths: {'checking (dry run, nothing is written)' if args.dry_run else 'making the missing ones'}")
    started = time.monotonic()
    try:
        done = await backfill(AsyncSessionLocal, args.tenant, dry_run=args.dry_run)
    except LookupError as err:
        print(f"✘ {err}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    for url, why in done["skipped"]:
        print(f"  left as it is: {url}: {why}")
    verb = "would be made" if args.dry_run else "made"
    print(f"{done['tenant']}: {done['photos']} photo(s), {done['already']} had widths; {verb} for {done['made']}: "
          f"{done['files']} file(s), {done['bytes'] / 1024 / 1024:.2f} MB next to originals of "
          f"{done['originals'] / 1024 / 1024:.2f} MB; {len(done['skipped'])} left as they are "
          f"({time.monotonic() - started:.0f} s).")
    if done["stopped"]:
        print(f"✘ Stopped: {done['stopped']}. What was made is kept; free some room and run it again.", file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.platform.site.photo_backfill", description=__doc__.splitlines()[0])
    p.add_argument("--tenant", required=True, help="the workspace, by slug or id")
    p.add_argument("--dry-run", action="store_true", help="prepare every photo and report; write nothing")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
