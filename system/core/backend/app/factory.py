"""Builds a Mizan FastAPI service.

Every deployable backend (system, website, admin) is assembled here so they
share identical middleware, CORS, CSRF, error handling and health checks, and
differ only in the routers they mount.
"""
import logging
import os
import tempfile
import time
import traceback
from collections.abc import Iterable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.core.exceptions import Refusal
from app.core.origins import SessionCORSMiddleware, cors_allows
from app.platform.tenancy.context import install_tenancy_events
from app.db.base import Base, engine
from app.framework.events import ModuleOff
from app.middleware import add_csrf_middleware
from app.framework.features import FeatureOff
from app.models.registry import load_all_models

logger = logging.getLogger("validation")

# SQLSTATE → (status, Arabic message) for input the database refuses; "22" is every data exception.
DB_INPUT_ERRORS = {
    "23503": (400, "أحد المعرّفات المرسلة غير موجود"),
    "23505": (409, "القيمة مستخدمة من قبل"),
    "23502": (400, "حقل مطلوب لم يُرسل"),
    "23514": (400, "قيمة غير مقبولة"),
    "22": (400, "قيمة غير صالحة (نص أطول من المسموح، أو رقم أو تاريخ خارج النطاق)"),
}


def _resolve_writable_dir(path: str) -> str:
    """Return the path if writable, else a writable mirror under /tmp."""
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".wprobe")
        with open(probe, "w") as f:
            f.write("")
        os.remove(probe)
        return path
    except OSError:
        alt = os.path.join(tempfile.gettempdir(), os.path.basename(path.strip(os.sep)))
        os.makedirs(alt, exist_ok=True)
        return alt


def create_all_needed(missing: int | None) -> bool:
    """Whether the metadata walk has anything to do.

    None means the question could not be answered, and being wrong in that direction only costs a
    slow boot; being wrong the other way leaves a database without tables it needs. So anything
    but a clean "nothing is missing" keeps the old behaviour.
    """
    return missing is None or missing > 0


async def missing_tables(conn, names) -> int | None:
    """How many of the tables the models declare are absent, or None when it cannot be answered.

    `create_all` walks the metadata and round-trips to the database once per table. This asks the
    same question in one query, with the names passed as an array: exact, so a database that holds
    other tables cannot fool it into skipping one of ours, and cheap enough to run on every boot.
    """
    try:
        stmt = text(
            "SELECT count(*) FROM unnest(:names) AS t(name) "
            "WHERE to_regclass(format('%I', t.name)) IS NULL"
        ).bindparams(bindparam("names", type_=ARRAY(String)))
        return int((await conn.execute(stmt, {"names": list(names)})).scalar_one())
    except Exception:  # noqa: BLE001 - no answer means create_all runs as before
        return None


class TablesMissing(RuntimeError):
    """A production boot found tables the models declare but the database lacks."""


async def missing_table_names(conn, names) -> list[str]:
    """The declared tables the database lacks, by name (for the refusal message)."""
    stmt = text(
        "SELECT t.name FROM unnest(:names) AS t(name) WHERE to_regclass(format('%I', t.name)) IS NULL ORDER BY 1"
    ).bindparams(bindparam("names", type_=ARRAY(String)))
    return list((await conn.execute(stmt, {"names": list(names)})).scalars())


async def prepare_tables() -> None:
    """The system API's schema check at startup.

    Production (APP_ENV=production, the server's API slots) never runs DDL at boot: migrations are
    the only DDL there (SYSTEM-REVIEW R4). A table that create_all made at boot had no row-level
    security, because the RLS migrations had already run. A missing table means the release lacks a
    migration, so the boot refuses: the release (deploy/server/deploy.sh) never moves traffic to a
    slot that did not start, and its migration step refuses first (app.db.migrate --check-drift).

    Elsewhere (local stacks, CI) create_all still makes what is missing, as a convenience; on-site
    installs build their schema in app.onprem.setup, not here.
    """
    declared = sorted(Base.metadata.tables)
    started = time.monotonic()
    try:
        async with engine.begin() as conn:
            # One query answers what the walk would: which of the tables the models declare are not
            # there. Outside production, a database with no schema at all is missing all of them, so
            # a first boot still builds everything; anything short of a clean "none missing"
            # (including a query that fails) runs create_all exactly as before.
            missing = await missing_tables(conn, declared)
            if settings.is_production:
                if missing:
                    absent = await missing_table_names(conn, declared)
                    raise TablesMissing(
                        f"startup: refused: {missing} of the {len(declared)} tables the models declare are not in the "
                        f"database ({', '.join(absent[:20])}{', ...' if len(absent) > 20 else ''}). Production never "
                        f"runs create_all: write the migration that creates them (docs/DATABASE_DESIGN.md)."
                    )
                print(
                    f"startup: no create_all in production: {len(declared)} tables checked, "
                    f"{'none' if missing == 0 else '?'} missing ({time.monotonic() - started:.2f} s)",
                    flush=True,
                )
                return
            if create_all_needed(missing):
                await conn.run_sync(Base.metadata.create_all)
                # Printed because this is the expensive part of a boot (deploy/server/asgi.py prints
                # the import cost and the total): a number here ends the guessing about what a start
                # spends its time on.
                print(
                    f"startup: create_all {time.monotonic() - started:.1f} s "
                    f"({len(declared)} tables checked, {missing if missing is not None else '?'} were missing)",
                    flush=True,
                )
            else:
                print(
                    f"startup: create_all skipped in {time.monotonic() - started:.2f} s: "
                    f"all {len(declared)} tables the models declare are in the database",
                    flush=True,
                )
            # Ensure safe_deposit exists in the doc_type_enum (added after initial creation)
            await conn.execute(text("ALTER TYPE doc_type_enum ADD VALUE IF NOT EXISTS 'safe_deposit'"))
    except TablesMissing:
        raise
    except Exception as e:
        logging.getLogger("startup").warning("Lifespan DB initialization notice: %s", e)


_NUMBER = ("اكتب المبلغ أو الكمية بالأرقام، 33.50 مثلًا.", "Write the amount or quantity in digits, for example 33.50.")
_WHOLE = ("اكتب رقم صحيح من غير كسور.", "Write a whole number.")
_LARGE = ("الرقم ده أكبر من المسموح.", "That number is too large.")
_REFUSED_NUMBER = {
    **dict.fromkeys(("decimal_parsing", "decimal_type", "float_parsing", "float_type", "finite_number"), _NUMBER),
    **dict.fromkeys(("int_parsing", "int_type", "int_from_float"), _WHOLE),
    **dict.fromkeys(("decimal_max_digits", "decimal_whole_digits", "int_parsing_size"), _LARGE),
}


def _in_plain_words(error: dict) -> dict:
    """A number the server can't read, said to whoever typed it (`msg`, and `msg_en` for a screen in English); the
    validator's own English stays for every other error."""
    if error.get("type") == "decimal_max_places":
        n = (error.get("ctx") or {}).get("decimal_places", 2)
        said = (f"بعد العلامة {'رقمين' if n == 2 else f'{n} أرقام'} بالكتير.", f"{n} decimals at most.")
    else:
        said = _REFUSED_NUMBER.get(error.get("type"))
    return {**error, "msg": said[0], "msg_en": said[1]} if said else error


def create_app(
    *,
    title: str,
    routers: Iterable[APIRouter | tuple[APIRouter, Iterable]],
    create_tables: bool = False,
    serve_files: bool = False,
) -> FastAPI:
    """Create a service app.

    routers: the routers to mount, in order. An entry is either an APIRouter, or a
        (router, dependencies) pair for a router that is mounted with dependencies of its own
        (the system API's activity modules, which carry require_activity). FastAPI copies every
        route into the app it is included into, so passing the routers straight in means each
        one is assembled once; gathering them into a single APIRouter first assembles all of
        them twice, which is what a boot used to do.
    create_tables: check the models' tables at startup and, outside production, create the
        missing ones (prepare_tables). Only the system service owns schema bootstrap.
    serve_files: mount /uploads and /updates static directories.
    """
    load_all_models()
    install_tenancy_events()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if create_tables and not os.environ.get("VERCEL"):
            await prepare_tables()
        from app.framework import package_activities

        package_activities.start()  # developers' activities (ADR-012), once per process
        yield

    app = FastAPI(title=title, version="1.0.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def log_validation_error(request: Request, exc: RequestValidationError):
        errors = exc.errors()
        # What was submitted (a customer's name, phone, address; a salary) stays out of the log.
        logger.error("Validation error on %s %s: %s", request.method, request.url.path,
                     [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in errors])
        safe_errors = []
        for e in map(_in_plain_words, errors):
            # Not sent back: a form sent instead of JSON arrives as bytes, which no JSON answer can hold (a 500), and it may be a password.
            e = {k: v for k, v in e.items() if k != "input"}
            ctx = e.get("ctx", {})
            clean_ctx = {}
            for k, v in ctx.items():
                clean_ctx[k] = str(v) if not isinstance(v, (str, int, float, bool, type(None))) else v
            safe_errors.append({**e, "ctx": clean_ctx})
        return JSONResponse(status_code=422, content={"detail": safe_errors})

    @app.exception_handler(FeatureOff)
    async def feature_off(request: Request, exc: FeatureOff):
        return JSONResponse(status_code=exc.status_code, content={
            "detail": exc.detail, "detail_en": exc.en, "code": "feature_off", "feature": exc.name})

    @app.exception_handler(ModuleOff)
    async def module_is_off(request: Request, exc: ModuleOff):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "detail_en": exc.en})

    @app.exception_handler(Refusal)
    async def refused_in_both_languages(request: Request, exc: Refusal):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "detail_en": exc.en, **({"field": exc.field} if exc.field else {}), **exc.more})

    @app.exception_handler(DBAPIError)
    async def database_refused_input(request: Request, exc: DBAPIError):
        """What the database refuses because of the request's input is a 4xx, not a 500: an id that
        doesn't exist (or is another workspace's), a duplicate, a text too long, a number out of range.
        Routes should check first; this is the safety net (the sweep found routes that didn't)."""
        code = str(getattr(exc.orig, "pgcode", None) or getattr(exc.orig, "sqlstate", None) or "")
        answer = DB_INPUT_ERRORS.get(code) or (DB_INPUT_ERRORS["22"] if code.startswith("22") else None)
        if answer is None:
            return await global_exception_handler(request, exc)
        logger.warning("Database refused the input on %s %s: SQLSTATE %s", request.method, request.url.path, code)
        return JSONResponse(status_code=answer[0], content={"detail": answer[1]})

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        tb = traceback.format_exc()
        logger.error("Unhandled error on %s %s: %s\n%s", request.method, request.url.path, exc, tb)
        origin = request.headers.get("origin")
        headers = {}
        if origin:
            if cors_allows(origin):  # never a public site host (app/core/origins.py)
                headers["Access-Control-Allow-Origin"] = origin
                headers["Access-Control-Allow-Credentials"] = "true"
                headers["Access-Control-Allow-Methods"] = "*"
                headers["Access-Control-Allow-Headers"] = "*"
        return JSONResponse(
            status_code=500,
            # Never the exception's text: a database error carries the SQL and its parameters.
            content={"detail": "حدث خطأ غير متوقع في الخادم. حاول مرة أخرى، وإن تكرر فتواصل مع الدعم."},
            headers=headers,
        )

    # CSRF protection (inner)
    add_csrf_middleware(app)

    # CORS (outermost — guarantees headers on all responses, including errors). A public site
    # host's origin never gets an answer: ADR-021 D10 "Origins" (app/core/origins.py).
    app.add_middleware(
        SessionCORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_origin_regex=settings.CORS_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Access"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        request.state.access = None
        response = await call_next(request)
        if request.state.access:  # what a signed-in person may do now (permissions/access.py `seal`)
            response.headers["X-Access"] = request.state.access
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
        return response

    if serve_files:
        upload_dir = _resolve_writable_dir(settings.UPLOAD_DIR)
        settings.UPLOAD_DIR = upload_dir
        # No blanket /uploads mount: every recorded file - including business
        # documents - was anonymously fetchable. Authenticated tenant readback
        # instead (framework.uploads_readback); the website origin serves its
        # own anonymous reference-policy router.
        from app.framework.uploads_readback import router as uploads_readback_router
        app.include_router(uploads_readback_router)
        updates_dir = _resolve_writable_dir(os.environ.get("UPDATES_DIR", "./updates"))
        app.mount("/updates", StaticFiles(directory=updates_dir), name="updates")

    for entry in routers:
        if isinstance(entry, tuple):
            router, dependencies = entry
            app.include_router(router, dependencies=list(dependencies))
        else:
            app.include_router(entry)

    @app.get("/")
    async def root():
        return {"name": title, "docs": "/docs", "health": "/health"}

    @app.get("/version")
    async def version():
        """The release this process is running, for verifying a deploy from outside.

        The deployment passes the image tag (the commit SHA) as MIZAN_COMMIT; a local
        run has none, so the field is null rather than a made-up value. Public on
        purpose: it says which commit is live and nothing about the workspace."""
        commit = (os.environ.get("MIZAN_COMMIT") or "").strip()
        return {"commit": commit or None, "commit_short": commit[:8] or None}

    @app.get("/health")
    async def health():
        """Readiness (app/db/readiness.py): 200 with "status": "ok" when the database answers, has
        every migration this code carries and the workspace role is usable; otherwise 503 with a
        body naming what is not ready. A release moves traffic only on a 200 (deploy/server/deploy.sh)."""
        from app.db.readiness import check

        ready, body = await check()
        return JSONResponse(status_code=200 if ready else 503, content=body)

    return app
