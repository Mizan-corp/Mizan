"""Section types with variants (ADR-021 D2, D3, D5): the registry, the content kinds, the checks
on one section and the JSON Schema the editor reads. See README.md for adding a type."""
from .declare import DataSlot, SectionType, Slots, Variant, declaration_problems
from .kinds import Check, Problem
from .registry import Registry, registry
from .schema import registry_schema, type_schema
from .validate import clean_section, hidden_fields, section_problems, switch_variant, upgrade_section

__all__ = [
    "Check", "DataSlot", "Problem", "Registry", "SectionType", "Slots", "Variant", "clean_section",
    "declaration_problems", "hidden_fields", "registry", "registry_schema", "section_problems",
    "switch_variant", "type_schema", "upgrade_section",
]
