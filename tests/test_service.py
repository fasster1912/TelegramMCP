"""Service-level tests that need neither network nor a Telegram account."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tg_mcp.config import Settings
from tg_mcp.core import TelegramService, TgError, friendly_error


def _settings(tmp: Path, *, configured: bool, session_exists: bool = False) -> Settings:
    session = tmp / "telegram.session"
    if session_exists:
        session.write_bytes(b"")
    return Settings(
        api_id=12345 if configured else None,
        api_hash=("a" * 32) if configured else None,
        session_path=session,
        download_dir=tmp / "downloads",
        phone=None,
    )


class ServiceGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_when_not_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = TelegramService(_settings(Path(tmp), configured=False))
            text = await service.status()
            self.assertIn("NOT configured", text)
            self.assertIn("tg-mcp setup", text)
            with self.assertRaises(TgError) as ctx:
                await service.dialogs()
            self.assertIn("TG_API_ID", str(ctx.exception))
            self.assertIn("tg-mcp setup", str(ctx.exception))

    async def test_configured_but_not_logged_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = TelegramService(_settings(Path(tmp), configured=True))
            text = await service.status()
            self.assertIn("NOT logged in", text)
            self.assertIn("tg-mcp login", text)
            with self.assertRaises(TgError) as ctx:
                await service.history("me")
            self.assertIn("not logged in", str(ctx.exception).lower())
            self.assertIn("tg-mcp login", str(ctx.exception))

    async def test_delete_requires_confirm_before_any_network_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = TelegramService(_settings(Path(tmp), configured=False))
            with self.assertRaises(TgError) as ctx:
                await service.delete_messages("me", [1, 2])
            self.assertIn("confirm=true", str(ctx.exception))
            self.assertNotIn("not configured", str(ctx.exception).lower())

    async def test_leave_requires_confirm(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = TelegramService(_settings(Path(tmp), configured=False))
            with self.assertRaises(TgError) as ctx:
                await service.leave_chat("me")
            self.assertIn("confirm=true", str(ctx.exception))


class FriendlyErrorTests(unittest.TestCase):
    def test_flood_wait_reports_seconds(self):
        class FloodWaitError(Exception):
            seconds = 42

        self.assertEqual(
            friendly_error(FloodWaitError()),
            "Telegram rate limit: retry after 42 seconds (flood wait).",
        )

    def test_known_error_class_name(self):
        class ChatWriteForbiddenError(Exception):
            pass

        self.assertIn("cannot write", friendly_error(ChatWriteForbiddenError()).lower())

    def test_revoked_session_points_to_login(self):
        class AuthKeyUnregisteredError(Exception):
            pass

        self.assertIn("tg-mcp login", friendly_error(AuthKeyUnregisteredError()))

    def test_unknown_error_keeps_type_and_text(self):
        self.assertEqual(friendly_error(RuntimeError("boom")), "RuntimeError: boom")


if __name__ == "__main__":
    unittest.main()
