"""Registers every SQLAlchemy model (core + modules) on Base.metadata.

A module's or a connector's models are found in its own folder, `models.py` or every file of `models/`:
adding or removing one changes nothing here (ADR-022 D13). Only the core's own are named.

Import this before relying on metadata-wide operations (create_all, mapper
configuration across modules). Each service calls it once at startup.
"""
import importlib

# The framework's and the platform parts'. A part of only .py files has no folder at all on an on-site
# server, so these can't be found the way the modules are (by their manifest.json).
CORE = (
    "app.framework.composition",  # module_retention
    "app.framework.features",  # workspace_choices
    "app.framework.fields",  # workspace_fields
    "app.framework.files",  # workspace_files
    "app.framework.idempotency",  # idempotency_keys
    "app.framework.layouts",  # workspace_layouts
    "app.framework.samples",  # sample_records
    "app.framework.stages",  # workspace_stages, record_stage_events
    "app.framework.storage",  # storage_usage
    "app.framework.tenant_secrets",  # tenant_secrets
    "app.models.schema_migration",
    "app.platform.archive.models",
    "app.platform.audit.models",
    "app.platform.auth.models.owner",
    "app.platform.auth.models.staff",
    "app.platform.auth.models.user",
    "app.platform.auth.services.owner_mail",
    "app.platform.automation_worker.models",
    "app.platform.billing.models",
    "app.platform.community.models",
    "app.platform.core.models",
    "app.platform.developers.models",
    "app.platform.imports.models",  # import_batches, import_jobs
    "app.platform.layout_studio.models",
    "app.platform.licensing.models",
    "app.platform.marketplace.listings",
    "app.platform.messaging.models",
    "app.platform.notifications.models.device_token",
    "app.platform.notifications.models.notification",
    "app.platform.permissions.models",
    "app.platform.printing.models",
    "app.platform.settings.models",
    "app.platform.site.models",
    "app.platform.site_analytics.models",
    "app.platform.tenancy.activity_change",
    "app.platform.tenancy.models",
    "app.platform.themes.models",
)


def model_files() -> list[str]:
    """The dotted name of every Python file that holds models. A module that is only `planned` counts: it is
    in no menu, but its tables are in every database."""
    from app.framework.loader import files_in, manifest_files

    return list(dict.fromkeys([*CORE, *(name for f in manifest_files() for name in files_in(f.parent, "models"))]))


def load_all_models() -> None:
    for dotted in model_files():
        importlib.import_module(dotted)
