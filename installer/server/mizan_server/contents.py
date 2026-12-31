"""`mizan-server contents` (internal): what this build found of its modules, as one JSON line.

The same command runs from the source tree, so the smoke test (installer/ci_smoke.py) asks a built server
and the checkout and compares the two answers. Version 1.0.2 shipped every module's manifest and mounted
none of their routes; it answered its health check and signed people in, so nothing noticed.
"""
from __future__ import annotations


def contents() -> dict[str, list[str]]:
    from fastapi.routing import APIRoute

    from app.db.base import Base
    from app.framework import composition, hooks, messages, questions, samples, settings, shape, tracking, variants
    from app.framework.events import _listeners
    from app.framework.loader import manifest_index, registry
    from app.models.registry import load_all_models
    from app.platform.automation_worker.runner import JOB_REGISTRY
    from app.platform.printing.engine import print_engine
    from app.platform.site.runtime_files import stylesheets
    from app.platform.site.sections import registry as section_types
    from system_api.router import api_routers

    api_routers()  # refuses a build with no module routes
    load_all_models()
    types = section_types()
    templates = print_engine.list_templates()
    return {
        "modules": sorted(manifest_index()),
        "module_routes": sorted(f"{module} {method} {route.path}" for module, router in registry.get_routers().items()
                                for route in router.routes if isinstance(route, APIRoute) for method in route.methods),
        "listeners": sorted(f"{event} {module}" for event, found in _listeners().items() for module, _ in found),
        "hooks": sorted(f"{module} {variant}" for module, found in variants.all_variants().items() for variant in found
                        if hooks._hooks_module(module, variant)),
        "tracking": sorted(module for module, _ in tracking._sources()),
        "messages": sorted(module for module, _ in messages._sources()),
        "samples": sorted(samples.modules()),
        "answers": sorted(questions._answers()),
        "settings": sorted(owner.id for owner in settings.owners() if owner.code()),
        "open_work": list(composition.unfinished()),
        "switching": list(shape.switching()),
        "sections": sorted(types.types),
        "styles": sorted(stylesheets()),
        "templates": sorted(f"{module} {template}" for module, found in templates.items() for template in found),
        "jobs": sorted(JOB_REGISTRY),
        "tables": sorted(Base.metadata.tables),
        "errors": sorted([*registry.errors, *types.errors]),
    }
