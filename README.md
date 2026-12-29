<p align="center">
  <img src="docs/media/telegram-mcp-motion.gif" alt="Unofficial Telegram MCP: a local stdio bridge between your MCP client and your own Telegram account" width="100%">
</p>

# Unofficial Telegram MCP

Use your own Telegram account in Codex, OpenCode or another local MCP client. Search and read chats through Telethon (MTProto), without a bot token or a hosted relay. Sign in once with a QR code or connect an existing authorized Telethon session. Read-only by default.

[Install](#install) · [Sign in](#connect-your-account) · [Connect an MCP client](#connect-your-mcp-client) · [Tools](#tools) · [Access and privacy](#access-and-privacy)

[![Offline tests](https://github.com/fasster1912/TelegramMCP/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/fasster1912/TelegramMCP/actions/workflows/ci.yml) · [Unlicense](LICENSE) · [Changelog](CHANGELOG.md)

Independent open-source project, not affiliated with Telegram. ([Static banner](docs/media/telegram-mcp-motion.png) · [Share card](docs/media/telegram-mcp-social.png))

## Quick start (Codex)

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git, then run:

```sh
uv tool install --from git+https://github.com/fasster1912/TelegramMCP.git tg-mcp
tg-mcp login --qr
codex mcp add telegram -- tg-mcp serve
```

First-time login requires your Telegram API ID and hash and may require 2FA. Use your existing authorized Telethon session instead of QR if you already have one. See the details below for OpenCode, other MCP clients, and troubleshooting.

## Install

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.

```sh
uv tool install --from git+https://github.com/fasster1912/TelegramMCP.git tg-mcp
```

This installs from the GitHub repository, not PyPI. If you already have this checkout, `uv tool install --from . tg-mcp` works too. Restart your terminal if uv installed the command in a new PATH directory.

## Connect your account

```sh
tg-mcp login --qr
```

On first login, enter your API ID and hash from [my.telegram.org/apps](https://my.telegram.org/apps) in the terminal. Scan the local QR in your already signed-in Telegram app (Settings → Devices → Link Desktop Device); confirm there. Telegram may also require your 2FA password. If the QR is hard to scan, try a dark terminal background or the phone-code flow. QR does not replace the required API application credentials. Do not copy QR codes, login codes or credentials into an AI conversation.

Already have your own authorized Telethon SQLite session, plus its API application credentials?

```sh
tg-mcp login --session "/absolute/path/to/your.session"
```

The file stays where it is; Telethon can update its own session database. Close any other program using that session before connecting. This does not convert other libraries' sessions or Telegram Desktop tdata. For a standard phone-code login, use `tg-mcp login` (`tg-mcp setup` remains available to re-enter application credentials). The command prompts for missing API credentials.

```sh
tg-mcp status
```

## Connect your MCP client

**Codex CLI**

```sh
codex mcp add telegram -- tg-mcp serve
```

**OpenCode v2** (current project's configuration; use `--global` before `--` only if you want it available in every project):

```sh
opencode mcp add telegram -- tg-mcp serve
opencode mcp list
```

If your MCP client cannot find `tg-mcp`, replace it with its absolute installed executable path. In PowerShell, `(Get-Command tg-mcp).Source` shows it; in a POSIX shell, `command -v tg-mcp`. Restart the client. For other local stdio clients, use the same executable and `serve` as its sole argument. No HTTP service. [Codex docs](https://developers.openai.com/codex/mcp/) · [OpenCode v2 docs](https://opencode.ai/docs/mcp-servers/).

### Access and privacy

Read-only tools (status, dialogs, history, search, chat details, members and contacts) are available by default. Write and media tools are opt-in: set `TG_ENABLE_WRITES=1` in your local profile's `.env`, then restart the client. This exposes send/edit/forward/react, mark read, download/upload, join/leave and delete; destructive delete/leave require explicit confirmation. Tools may disclose private material to your chosen MCP client and its model provider. A local server does not guarantee local model inference.

The [Telegram API terms](https://core.telegram.org/api/terms) and [content licensing terms](https://telegram.org/tos/content-licensing) restrict uses of Telegram data, especially with AI; make sure your intended use and all required permissions comply. Do not scrape, harvest, index or use Telegram data for AI in ways prohibited by those terms. Where the terms allow a consent-based exception, obtain the explicit, informed consent of every relevant participant for that specific content and context. Use only material you are entitled to use and share. Check the trusted client and authorize only the account access you intend. Never publish session files, API hashes, QR codes, login codes or private chat data.

## Tools

| Available by default | What it does |
|---|---|
| `status` | Configuration, login status and account |
| `dialogs` | List/filter chats by title, username, unread status or folder |
| `history` | Read messages, page by ID or filter by time |
| `search_messages` | Search one chat or the account |
| `chat_info` | Inspect a chat, user, group or channel |
| `list_members` | List/search group or channel members |
| `contacts` | List/search saved contacts |

| Available with `TG_ENABLE_WRITES=1` | What it does |
|---|---|
| `send_message`, `edit_message` | Send or edit text |
| `delete_messages` | Delete messages (explicit `confirm=true`) |
| `forward_messages` | Forward messages between chats |
| `react`, `mark_read` | Reactions and read acknowledgements |
| `download_media`, `send_file` | Download or upload media in configured folders |
| `join_chat`, `leave_chat` | Join or leave a chat (leaving requires `confirm=true`) |

Chat references can be a username, numeric ID, a t.me link, an unambiguous title, or `me` (Saved Messages). Use the exact reference from `dialogs` to avoid ambiguity. Time filters accept ISO dates/times, `today`, or `yesterday`.

### Example tool arguments

These are synthetic arguments, not real chats or messages:

```json
[
  {"tool": "dialogs", "arguments": {"query": "Project notes", "limit": 10}},
  {"tool": "history", "arguments": {"chat": "me", "limit": 10}},
  {"tool": "search_messages", "arguments": {"chat": "me", "query": "example", "limit": 5}}
]
```

### Local settings

Installed packages use a persistent user profile, not the uv cache:

- Windows: `%LOCALAPPDATA%/TgMcp`
- macOS: `~/Library/Application Support/TgMcp`
- Linux: `$XDG_DATA_HOME/tg-mcp` or `~/.local/share/tg-mcp`

A source checkout still uses its existing root `.env` and `data/` by default. No automatic migration or discovery of other sessions. To choose another profile, set **`TG_HOME` to an absolute path** before running login and in the environment of the MCP server. Keep it private, not in a synced/shared folder. Configured values can be overridden by environment variables.

| Setting | Meaning |
|---|---|
| `TG_API_ID`, `TG_API_HASH` | Telegram application details (required) |
| `TG_SESSION` | Telethon session path; default `data/telegram.session` |
| `TG_PHONE` | Optional phone number for standard login |
| `TG_ENABLE_WRITES` | Default off; opt-in writes and media |
| `TG_UPLOAD_DIR`, `TG_DOWNLOAD_DIR` | Separate exchange directories under `data/` by default |

Relative paths resolve from your profile. Keep the .session file private: it grants account access. Log out of the corresponding session under Telegram Settings → Devices to revoke access. Uninstalling the tool or disconnecting the MCP server does not revoke Telegram authorization or erase your profile. Remove the MCP registration separately. `uv tool uninstall tg-mcp` removes the installed tool.

### Development

```sh
uv sync --locked
uv run python -m unittest discover -s tests -v
uv build --wheel
```

The tests use synthetic sessions and mocked login (no Telegram network); stdio tests exercise a real subprocess. Real account authorization is not tested by the offline suite.

## Help and contributions

- [Report an issue or request a feature](https://github.com/fasster1912/TelegramMCP/issues). Include the version, OS, MCP client and a minimal synthetic example.
- [Contributing](CONTRIBUTING.md) explains the development and offline test workflow.
- [Security](SECURITY.md) explains what information must stay private and how to revoke access.

Report issues with synthetic examples, not your session or credentials.
