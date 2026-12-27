---
name: telegram
description: Use a locally configured Telegram MCP server for Telegram dialogs, history, search, contacts and optional account or media operations.
---

# Telegram MCP

Use `status` to inspect connection state. `dialogs(query=...)` returns chat references. Pass the exact returned reference into `history`, `search_messages`, `chat_info` or `list_members`. Use `before_id` for older messages and ISO date/time bounds to filter history. `me` resolves Saved Messages.

In read/write mode the server additionally exposes message, reaction, membership and media tools. Media paths resolve within the configured upload and download directories. If the server is not configured, run `uv run tg-mcp setup` from its checkout in a normal terminal; if the session is missing or revoked, run `uv run tg-mcp login`.
