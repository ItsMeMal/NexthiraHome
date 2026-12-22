import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home import app_store


class AppStoreCatalogTests(unittest.TestCase):
    def test_catalog_contains_curated_apps(self):
        self.assertIn("uptime-kuma", app_store.APP_CATALOG)
        self.assertIn("syncthing", app_store.APP_CATALOG)
        self.assertIn("jellyfin", app_store.APP_CATALOG)
        self.assertIn("gitea", app_store.APP_CATALOG)
        self.assertIn("mealie", app_store.APP_CATALOG)
        self.assertIn("changedetection", app_store.APP_CATALOG)
        self.assertNotIn("custom-image", app_store.APP_CATALOG)

    def test_unknown_app_is_rejected(self):
        with self.assertRaises(HTTPException) as context:
            app_store.validate_app_id("not-in-catalog")
        self.assertEqual(context.exception.status_code, 404)

    def test_arm64_architecture_is_normalized_and_supported(self):
        self.assertEqual(app_store.normalize_architecture("aarch64"), "arm64")
        self.assertTrue(app_store.app_compatibility("uptime-kuma", "aarch64")["compatible"])
        self.assertFalse(app_store.app_compatibility("uptime-kuma", "armv7l")["compatible"])

    def test_host_port_validation(self):
        self.assertEqual(app_store.validate_port("18080", 8080), 18080)
        self.assertEqual(app_store.validate_port(None, 8080), 8080)
        for value in ("0", "80", "65536", "invalid"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                app_store.validate_port(value, 8080)

    def test_install_command_uses_curated_image_and_persistent_data(self):
        app_dir = Path("/mnt/test/nexthira-apps/vaultwarden")
        args = app_store.install_command("vaultwarden", 18080, app_dir)
        self.assertEqual(args[0:3], ["docker", "run", "--detach"])
        self.assertIn("vaultwarden/server:latest", args)
        self.assertIn("18080:80/tcp", args)
        self.assertIn(f"{app_dir / 'data'}:/data", args)
        self.assertIn("io.nexthira.managed=true", args)

    def test_media_folder_must_be_existing_and_in_allowed_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            media = root / "media"
            media.mkdir()
            with patch.object(app_store, "MEDIA_ALLOWED_ROOTS", (str(root),)):
                self.assertEqual(app_store.resolve_media_path(str(media)), media)
                with self.assertRaises(HTTPException):
                    app_store.resolve_media_path(str(root / "missing"))


if __name__ == "__main__":
    unittest.main()
