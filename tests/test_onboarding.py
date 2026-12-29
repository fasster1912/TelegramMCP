"""Offline v0.2 tests: fake credentials, fake SQLite, fake client and fake QR."""
from __future__ import annotations

import asyncio
import contextlib
import io
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from telethon import errors

from tg_mcp import config
from tg_mcp.__main__ import _existing_session, build_parser, cmd_login, _login_qr
from tg_mcp.core import TelegramService, _not_configured_message


def _fake_session(path: Path) -> None:
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE version (version INTEGER)")
        db.execute("CREATE TABLE sessions (dc_id INTEGER, server_address TEXT, port INTEGER, auth_key BLOB)")
        db.commit()


class ProfileTests(unittest.TestCase):
    def test_explicit_profile_and_precedence_without_mutating_environment(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"TG_HOME": tmp, "TG_API_ID": "54321"}, clear=True):
            root = Path(tmp)
            (root / ".env").write_text("TG_API_ID=12345\nTG_API_HASH=" + "a" * 32 + "\nTG_SESSION=existing.session\n")
            s = config.get_settings()
            self.assertEqual(s.api_id, 54321)
            # TG_HOME is canonicalized; Windows CI may supply an 8.3 alias for TEMP.
            self.assertEqual(s.session_path, root.resolve() / "existing.session")
            self.assertFalse(s.enable_writes)
            self.assertNotIn("TG_API_HASH", os.environ)

    def test_home_override_normalizes_directory_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "child").mkdir()
            # A lexical alias exercises the same raw-vs-canonical path boundary
            # even on systems without Windows 8.3 short names.
            alias = root / "child" / ".."
            with patch.dict(os.environ, {"TG_HOME": str(alias)}, clear=True):
                s = config.get_settings()
                self.assertEqual(config.profile_dir(), root)
                self.assertEqual(s.session_path, root / "data" / "telegram.session")

    def test_packaged_paths_are_outside_package(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "source_checkout", return_value=False), patch.object(config.sys, "platform", "win32"), patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=True):
            self.assertEqual(config.get_settings().session_path, Path(tmp) / "TgMcp" / "data" / "telegram.session")
            self.assertFalse((Path(tmp) / "TgMcp").exists())

    def test_legacy_checkout_without_override(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "PROJECT_ROOT", Path(tmp)), patch.object(config, "source_checkout", return_value=True), patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.get_settings().session_path, Path(tmp) / "data" / "telegram.session")

    def test_relative_home_rejected(self):
        with patch.dict(os.environ, {"TG_HOME": "unsafe-relative"}, clear=True):
            with self.assertRaises(ValueError):
                config.get_settings()

    def test_synthetic_session_schema_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            valid = Path(tmp) / "valid.session"
            _fake_session(valid)
            before = valid.read_bytes()
            self.assertEqual(_existing_session(str(valid)), valid.resolve())
            self.assertEqual(valid.read_bytes(), before)
            wrong = Path(tmp) / "wrong.session"
            wrong.write_text("not a database")
            with self.assertRaises(ValueError):
                _existing_session(str(wrong))
            with self.assertRaises(ValueError):
                _existing_session(str(Path(tmp) / "missing.session"))

    def test_login_flags_mutually_exclusive(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            build_parser().parse_args(["login", "--qr", "--session", "synthetic.session"])


class LoginTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_existing_profile_serves_without_new_login(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"TG_HOME": tmp}, clear=True), patch("tg_mcp.core.TelegramClient") as ctor:
            root = Path(tmp).resolve()
            path = root / "existing.session"
            _fake_session(path)
            profile = root / ".env"
            profile.write_text("TG_API_ID=12345\nTG_API_HASH=" + "a" * 32 + "\nTG_SESSION=existing.session\n")
            before = profile.read_bytes()
            client = AsyncMock()
            ctor.return_value = client
            client.is_user_authorized.return_value = True
            client.get_me.return_value = object()
            service = TelegramService(config.get_settings())
            try:
                self.assertIs(await service.client(), client)
                self.assertEqual(ctor.call_args.args, (str(path), 12345, "a" * 32))
                client.send_code_request.assert_not_awaited()
                client.qr_login.assert_not_awaited()
                client.start.assert_not_awaited()
                self.assertFalse(service.settings.enable_writes)
                self.assertEqual(profile.read_bytes(), before)
            finally:
                await service.close()
            client.disconnect.assert_awaited_once()

    def test_missing_credentials_hint_prioritizes_existing_session(self):
        hint = _not_configured_message()
        self.assertIn("Reuse your existing", hint)
        self.assertIn("login --session PATH", hint)
        self.assertNotIn("Create an application", hint)

    async def test_no_interactive_terminal_never_starts_client(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"TG_HOME": tmp}, clear=True), patch("tg_mcp.__main__._interactive", return_value=False), patch("tg_mcp.__main__.TelegramClient") as ctor, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(await cmd_login(qr=True), 1)
            ctor.assert_not_called()
            self.assertFalse((Path(tmp) / ".env").exists())

    async def test_existing_valid_session_binds_without_new_login_or_copy(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"TG_HOME": tmp, "TG_API_ID": "12345", "TG_API_HASH": "a" * 32}, clear=True), patch("tg_mcp.__main__._interactive", return_value=True), patch("tg_mcp.__main__.TelegramClient") as ctor, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp) / "selected.session"
            _fake_session(path)
            before = path.read_bytes()
            client = AsyncMock()
            ctor.return_value = client
            client.is_user_authorized.return_value = True
            client.get_me.return_value = object()
            self.assertEqual(await cmd_login(session=str(path)), 0)
            client.send_code_request.assert_not_awaited()
            client.qr_login.assert_not_awaited()
            client.disconnect.assert_awaited_once()
            self.assertEqual(config.get_settings().session_path, path.resolve())
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse((Path(tmp) / "data").exists())
            self.assertFalse(config.get_settings().enable_writes)

    async def test_unauthorized_selected_file_does_not_save_profile(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"TG_HOME": tmp, "TG_API_ID": "12345", "TG_API_HASH": "a" * 32}, clear=True), patch("tg_mcp.__main__._interactive", return_value=True), patch("tg_mcp.__main__.TelegramClient") as ctor, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp) / "selected.session"
            _fake_session(path)
            client = AsyncMock()
            ctor.return_value = client
            client.is_user_authorized.return_value = False
            self.assertEqual(await cmd_login(session=str(path)), 1)
            self.assertFalse((Path(tmp) / ".env").exists())
            client.send_code_request.assert_not_awaited()
            client.qr_login.assert_not_awaited()
            client.disconnect.assert_awaited_once()

    async def test_qr_waiter_starts_before_render_and_does_not_print_token_url(self):
        client = AsyncMock()
        waiting = asyncio.Event()
        async def wait():
            waiting.set()
            await asyncio.sleep(0)
        qr = MagicMock(url="tg://login?token=synthetic_not_real")
        qr.wait = wait
        client.qr_login.return_value = qr
        out = io.StringIO()
        with patch("segno.make_qr") as render, contextlib.redirect_stdout(out):
            render.side_effect = lambda *a, **k: self._check_waiter(waiting)
            self.assertTrue(await _login_qr(client))
        self.assertNotIn(qr.url, out.getvalue())

    def _check_waiter(self, waiting):
        self.assertTrue(waiting.is_set())
        return MagicMock()

    async def test_qr_expiry_is_bounded_and_no_automatic_phone_request(self):
        client = AsyncMock()
        qr = MagicMock(url="tg://login?token=synthetic_not_real")
        qr.wait = AsyncMock(side_effect=asyncio.TimeoutError())
        client.qr_login.return_value = qr
        with patch("segno.make_qr"), contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(await _login_qr(client))
        self.assertEqual(client.qr_login.await_count, 3)
        client.send_code_request.assert_not_awaited()

    async def test_qr_2fa_prompt(self):
        client = AsyncMock()
        qr = MagicMock(url="tg://login?token=synthetic_not_real")
        qr.wait = AsyncMock(side_effect=errors.SessionPasswordNeededError(request=None))
        client.qr_login.return_value = qr
        with patch("segno.make_qr"), patch("tg_mcp.__main__.getpass.getpass", return_value="not-a-real-password"), contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(await _login_qr(client))
        client.sign_in.assert_awaited_once_with(password="not-a-real-password")

    def test_real_qr_renderer_on_synthetic_string(self):
        import segno
        out = io.StringIO()
        segno.make_qr("tg://login?token=synthetic-not-real", error="m").terminal(out=out, compact=True, border=4)
        matrix = out.getvalue()
        self.assertGreater(len(matrix), 100)
        self.assertNotIn("synthetic-not-real", matrix)


if __name__ == "__main__":
    unittest.main()
