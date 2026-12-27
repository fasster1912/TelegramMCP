"""Offline checks for local configuration and media path handling."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tg_mcp.config import Settings, load_env_file
from tg_mcp.core import TelegramService, TgError, _within_dir


class ConfigurationTests(unittest.TestCase):
    def test_env_loader_only_reads_known_keys(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path = Path(tmp) / ".env"
            path.write_text("TG_API_ID=12345\nTG_ENABLE_WRITES=1\nUNRELATED=should-not-load\n")
            load_env_file(path)
            self.assertEqual(os.environ["TG_API_ID"], "12345")
            self.assertEqual(os.environ["TG_ENABLE_WRITES"], "1")
            self.assertNotIn("UNRELATED", os.environ)

    def test_environment_overrides_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"TG_API_ID": "54321"}, clear=True):
            path = Path(tmp) / ".env"
            path.write_text("TG_API_ID=12345\n")
            load_env_file(path)
            self.assertEqual(os.environ["TG_API_ID"], "54321")


class MediaPathTests(unittest.IsolatedAsyncioTestCase):
    def setup_service(self, parent: Path) -> TelegramService:
        return TelegramService(Settings(
            api_id=None,
            api_hash=None,
            session_path=parent / "telegram.session",
            download_dir=parent / "downloads",
            phone=None,
            enable_writes=True,
            upload_dir=parent / "uploads",
        ))

    def test_absolute_and_relative_paths_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            root.mkdir()
            self.assertEqual(_within_dir("example.txt", root), (root / "example.txt").resolve())
            self.assertEqual(_within_dir(str(root / "example.txt"), root), (root / "example.txt").resolve())
            with self.assertRaises(TgError):
                _within_dir("../outside.txt", root)

    async def test_external_upload_is_rejected_before_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svc = self.setup_service(root)
            with self.assertRaisesRegex(TgError, "configured media directory"):
                await svc.send_file("me", str(root / "outside.txt"))

    async def test_session_upload_is_rejected_before_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svc = self.setup_service(root)
            with self.assertRaisesRegex(TgError, "Credential, session"):
                await svc.send_file("me", "demo.session")

    async def test_download_traversal_is_rejected_before_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = self.setup_service(Path(tmp))
            with self.assertRaisesRegex(TgError, "configured media directory"):
                await svc.download_media("me", 1, "../outside.txt")

    async def test_download_does_not_overwrite_existing_explicit_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svc = self.setup_service(root)
            svc.settings.download_dir.mkdir()
            target = svc.settings.download_dir / "example.txt"
            target.write_text("old")
            with self.assertRaisesRegex(TgError, "already exists"):
                await svc.download_media("me", 1, "example.txt")
            self.assertEqual(target.read_text(), "old")
