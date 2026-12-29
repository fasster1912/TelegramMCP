"""End-to-end MCP stdio test: spawns the real server process and talks MCP to it.

No Telegram account is needed: only setup/logged-out paths are exercised.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

PROJECT_ROOT = Path(__file__).resolve().parent.parent
READ_ONLY_TOOLS = {"status", "dialogs", "history", "search_messages", "chat_info", "list_members", "contacts"}
EXPECTED_TOOLS = {
    "status", "dialogs", "history", "search_messages", "chat_info", "list_members",
    "contacts", "send_message", "edit_message", "delete_messages", "forward_messages",
    "react", "mark_read", "download_media", "send_file", "join_chat", "leave_chat",
}


def _env(**overrides: str) -> dict[str, str]:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("TG_"):
            del env[key]
    env.update(overrides)
    return env


class StdioServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.profile = profile.name

    async def test_not_configured_errors_are_clean_tool_errors(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tg_mcp", "serve"],
            env=_env(TG_HOME=self.profile, TG_API_ID="", TG_API_HASH="", TG_ENABLE_WRITES="1"),
            cwd=str(PROJECT_ROOT),
        )
        async with Client(params) as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools.tools}
            self.assertEqual(names, EXPECTED_TOOLS)
            self.assertTrue(client.instructions and "chat=" in client.instructions)

            status = await client.call_tool("status", {})
            self.assertFalse(status.is_error)
            self.assertIn("NOT configured", status.content[0].text)
            self.assertIn("tg-mcp setup", status.content[0].text)
            self.assertIn("mode: read/write", status.content[0].text)

            result = await client.call_tool("dialogs", {})
            self.assertTrue(result.is_error)
            self.assertIn("TG_API_ID", result.content[0].text)

            result = await client.call_tool("delete_messages", {"chat": "me", "message_ids": [1]})
            self.assertTrue(result.is_error)
            self.assertIn("confirm=true", result.content[0].text)

    async def test_logged_out_error_includes_login_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing_session = str(Path(tmp) / "nobody.session")
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "tg_mcp", "serve"],
                env=_env(TG_HOME=self.profile, TG_API_ID="12345", TG_API_HASH="a" * 32, TG_SESSION=missing_session),
                cwd=str(PROJECT_ROOT),
            )
            async with Client(params) as client:
                tools = await client.list_tools()
                self.assertEqual({tool.name for tool in tools.tools}, READ_ONLY_TOOLS)
                status = await client.call_tool("status", {})
                self.assertFalse(status.is_error)
                self.assertIn("NOT logged in", status.content[0].text)
                self.assertIn("mode: read-only", status.content[0].text)

                result = await client.call_tool("dialogs", {})
                self.assertTrue(result.is_error)
                self.assertIn("tg-mcp login", result.content[0].text)

    async def test_legacy_protocol_handshake(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tg_mcp", "serve"],
            env=_env(TG_HOME=self.profile, TG_API_ID="", TG_API_HASH=""),
            cwd=str(PROJECT_ROOT),
        )
        async with Client(params, mode="legacy") as client:
            tools = await client.list_tools()
            self.assertEqual({tool.name for tool in tools.tools}, READ_ONLY_TOOLS)
            result = await client.call_tool("status", {})
            self.assertIn("NOT configured", result.content[0].text)
            self.assertIn("mode: read-only", result.content[0].text)


if __name__ == "__main__":
    unittest.main()
