"""A boot reads and parses each module manifest once, for the catalogue and the registry both.

`manifest_index()` (the catalogue: id → raw manifest, used by the admin API, dependency resolution
and the activity gate) and `discover_modules()` (the registry: validate, build ModuleManifest,
import the router) both need every manifest. Each used to walk the module folders and parse all 166
files itself, so a boot parsed the same catalogue twice. Now there is one read (`read_manifests`)
and both take their answer from it, with the same skips and the same errors as before.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.framework import loader
from app.framework.loader import ModuleRegistry, manifest_index, read_manifests


class ManifestReadOnceTest(unittest.TestCase):
    def setUp(self):
        loader.read_manifests.cache_clear()
        loader.manifest_index.cache_clear()
        self.addCleanup(loader.read_manifests.cache_clear)
        self.addCleanup(loader.manifest_index.cache_clear)

    def test_the_catalogue_and_the_registry_share_one_read(self):
        with patch.object(loader, "manifest_files", wraps=loader.manifest_files) as files:
            index = manifest_index()
            registry = ModuleRegistry()
            registry.discover_modules()
        self.assertEqual(files.call_count, 1)
        self.assertEqual(set(index), {m.id for m in registry.get_all_manifests()})

    def test_the_catalogue_still_carries_each_module_folder(self):
        for module_id, data in manifest_index().items():
            folder = Path(data["_dir"])
            self.assertTrue((folder / "manifest.json").exists(), module_id)
            on_disk = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(on_disk.get("id", folder.name), module_id)

    def test_a_manifest_that_does_not_parse_is_skipped_and_still_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "broken"
            folder.mkdir()
            (folder / "manifest.json").write_text("{not json", encoding="utf-8")
            with patch.object(loader, "manifest_files", return_value=[folder / "manifest.json"]):
                loader.read_manifests.cache_clear()
                loader.manifest_index.cache_clear()
                self.assertEqual(manifest_index(), {})
                registry = ModuleRegistry()
                registry.discover_modules()
        self.assertEqual(len(registry.errors), 1)
        self.assertIn("invalid manifest", registry.errors[0])

    def test_a_planned_module_is_in_neither(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "planned_one"
            folder.mkdir()
            (folder / "manifest.json").write_text(
                '{"id": "planned_one", "name": "Planned", "version": "1.0.0", "activity": "general",'
                ' "status": "planned"}',
                encoding="utf-8",
            )
            with patch.object(loader, "manifest_files", return_value=[folder / "manifest.json"]):
                loader.read_manifests.cache_clear()
                loader.manifest_index.cache_clear()
                self.assertEqual(manifest_index(), {})
                registry = ModuleRegistry()
                registry.discover_modules()
        self.assertEqual(registry.errors, [])
        self.assertEqual(registry.get_all_manifests(), [])

    def test_the_read_is_cached(self):
        first = read_manifests()
        self.assertIs(read_manifests(), first)
        app = Path(loader.__file__).parents[1]
        self.assertEqual({folder for folder, _, _ in first}, {f.parent for f in app.rglob("manifest.json")})
        self.assertTrue(first)


if __name__ == "__main__":
    unittest.main()
