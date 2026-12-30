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



    def test_catalog_includes_more_curated_apps_and_media_paths(self):
        self.assertGreaterEqual(len(app_store.APP_CATALOG), 19)
        for app_id in ("navidrome", "audiobookshelf", "freshrss", "komga", "it-tools", "stirling-pdf", "nginx-proxy-manager", "homebox", "ntfy", "memos", "pairdrop"):
            with self.subTest(app_id=app_id):
                self.assertIn(app_id, app_store.APP_CATALOG)
        with tempfile.TemporaryDirectory() as temporary:
            args = app_store.install_command("navidrome", 14533, Path(temporary), Path(temporary) / "music")
        self.assertIn(f"{Path(temporary) / 'music'}:/music:ro", args)

    def test_custom_app_is_persisted_and_uses_the_managed_install_flow(self):
        with tempfile.TemporaryDirectory() as temporary:
            registry = Path(temporary) / "custom-apps.json"
            with patch.object(app_store, "CUSTOM_APPS_FILE", registry):
                created = app_store.create_custom_app({
                    "name": "Demo Reader",
                    "description": "A custom reader service",
                    "image": "ghcr.io/example/demo-reader:latest",
                    "category": "Reading",
                    "icon": "📖",
                    "host_port": 18880,
                    "container_port": 8080,
                    "additional_ports": "18881:9000/udp",
                    "volumes": "config:/config\nlibrary:/library",
                    "environment": "PUID=1000\nAPI_ENDPOINT=https://example.test?a=b",
                })
                app_id = created["id"]
                self.assertEqual(app_id, "custom-demo-reader")
                saved = app_store.load_custom_apps()[app_id]
                self.assertTrue(saved["is_custom"])
                self.assertEqual(saved["environment"][1], "API_ENDPOINT=https://example.test?a=b")
                self.assertTrue(registry.exists())
                self.assertEqual(registry.stat().st_mode & 0o777, 0o600)
                self.assertTrue(app_store.app_compatibility(app_id, "armv7l")["compatible"])
                self.assertEqual(app_store.validate_app_id(app_id), app_id)
                install = app_store.install_command(app_id, 18882, Path(temporary) / "apps" / app_id)
                self.assertIn("ghcr.io/example/demo-reader:latest", install)
                self.assertIn("18882:8080/tcp", install)
                self.assertIn("18881:9000/udp", install)
                self.assertIn(f"{Path(temporary) / 'apps' / app_id / 'config'}:/config", install)
                self.assertIn("API_ENDPOINT=https://example.test?a=b", install)
                with patch("nexthira_home.app_store.shutil.which", return_value=None):
                    removed = app_store.remove_custom_app(app_id)
                self.assertTrue(removed["removed"])
                self.assertNotIn(app_id, app_store.load_custom_apps())

    def test_custom_app_rejects_unsafe_image_and_invalid_mounts(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(app_store, "CUSTOM_APPS_FILE", Path(temporary) / "custom-apps.json"):
            base = {"name": "Unsafe App", "host_port": 18890, "container_port": 80}
            for image in ("; touch /tmp/nope", "-option", "bad image"):
                with self.subTest(image=image), self.assertRaises(HTTPException):
                    app_store.create_custom_app({**base, "image": image})
            with self.assertRaises(HTTPException):
                app_store.create_custom_app({**base, "image": "example/app:latest", "volumes": "../escape:/data"})
            with self.assertRaises(HTTPException):
                app_store.create_custom_app({**base, "image": "example/app:latest", "environment": "not-a-valid-env"})
            self.assertEqual(app_store.load_custom_apps(), {})


    def test_catalog_commands_and_generated_environment_are_applied(self):
        ntfy_args = app_store.install_command("ntfy", 18088, Path("/tmp/ntfy"))
        image_index = ntfy_args.index("binwiederhier/ntfy:latest")
        self.assertEqual(ntfy_args[image_index + 1:], ["serve", "--cache-file", "/var/cache/ntfy/cache.db"])
        homebox_args = app_store.install_command("homebox", 17745, Path("/tmp/homebox"))
        generated = next(value for index, value in enumerate(homebox_args) if value.startswith("HBOX_AUTH_API_KEY_PEPPER="))
        self.assertGreaterEqual(len(generated.split("=", 1)[1]), 32)
        self.assertIn("HBOX_OPTIONS_ALLOW_ANALYTICS=false", homebox_args)

    def test_custom_app_accepts_a_container_command_without_a_shell(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(app_store, "CUSTOM_APPS_FILE", Path(temporary) / "custom-apps.json"):
            created = app_store.create_custom_app({
                "name": "Custom Worker",
                "image": "ghcr.io/example/worker:latest",
                "host_port": 18891,
                "container_port": 8080,
                "command": 'serve --config "/etc/my app/config.yml"',
            })
            command = app_store.install_command(created["id"], 18891, Path(temporary) / created["id"])
            image_index = command.index("ghcr.io/example/worker:latest")
            self.assertEqual(command[image_index + 1:], ["serve", "--config", "/etc/my app/config.yml"])
            self.assertNotIn("sh", command[image_index + 1:])

    def test_custom_volume_mapping_rejects_root_and_docker_syntax_breakout(self):
        for value in ("data:/", "data:/var/lib:ro", "data:/var\\lib"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                app_store._parse_custom_mounts(value)

if __name__ == "__main__":
    unittest.main()
