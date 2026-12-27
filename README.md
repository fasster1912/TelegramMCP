<p align="center">
  <img src="docs/media/telegram-mcp-banner.png" alt="Telegram MCP — a local bridge between your tools and your Telegram account" width="100%">
</p>

# Telegram MCP

A small, local MCP server for using your own Telegram account from Codex, OpenCode, or another MCP client. It talks to Telegram through Telethon (MTProto), rather than a bot token.

I wanted to work with chats, search messages, and send files without constantly switching between apps. This is the Python implementation of that idea.

- Read your dialogs, messages, contacts and chat details.
- Search within a chat or across your account, with date filters.
- Optional sending, editing, forwarding, reactions, downloads and uploads.
- A standard stdio MCP server. No web dashboard, hosted relay, or extra service.

## Quick start

You'll need Python 3.11-3.14 and [uv](https://docs.astral.sh/uv/getting-started/installation/).

1. Clone this repository, then open a terminal in its directory.
2. Run:

   ```sh
   uv sync --locked
   uv run tg-mcp setup
   ```

3. Get an API ID and API hash from [my.telegram.org/apps](https://my.telegram.org/apps). The interactive setup asks for them, then your Telegram phone number, login code and 2FA password (if enabled).

Check the connection:

```sh
uv run tg-mcp status
```

The first run creates a local Telegram session. It is not included in the repository. Do not copy any account session, API hash or login code into a conversation.

## Connect an MCP client

Use the absolute path of your own clone. Replace the placeholder `/absolute/path/to/telegram-mcp` (on Windows, use an absolute Windows path with escaped backslashes in JSON). If your client does not inherit your PATH, use the absolute path to the `uv` executable.

### Codex CLI

Add a server to `~/.codex/config.toml`:

```toml
[mcp_servers.telegram]
command = "uv"
args = ["run", "--directory", "/absolute/path/to/telegram-mcp", "tg-mcp", "serve"]
```

### OpenCode

Add this server to the existing `mcp` object in `opencode.json`:

```json
{
  "mcp": {
    "telegram": {
      "type": "local",
      "command": ["uv", "run", "--directory", "/absolute/path/to/telegram-mcp", "tg-mcp", "serve"],
      "enabled": true
    }
  }
}
```

Other MCP clients: use the same command and arguments over stdio. This server does not listen on an HTTP port.

### Enable the full tool set

Read tools are available by default. To enable account changes and media tools, add `TG_ENABLE_WRITES=1` to your own local `.env`.

```dotenv
TG_ENABLE_WRITES=1
```

Restart the MCP client after changing the setting. The default upload directory is `data/uploads`; downloads are stored in `data/downloads`. These can be overridden with `TG_UPLOAD_DIR` and `TG_DOWNLOAD_DIR`. The client can work with files inside those directories. This keeps uploads separate from your login session.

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

## Configuration

Settings are loaded from the local `.env` file, or the environment (which takes precedence).

| Variable | Purpose | Default |
|---|---|---|
| `TG_API_ID`, `TG_API_HASH` | Your Telegram application credentials | Required |
| `TG_PHONE` | Optional phone number for interactive login | Prompt |
| `TG_SESSION` | Local Telethon session file | `data/telegram.session` |
| `TG_DOWNLOAD_DIR` | Media download directory | `data/downloads` |
| `TG_UPLOAD_DIR` | Directory containing files to upload | `data/uploads` |
| `TG_ENABLE_WRITES` | Expose mutating and media tools | Off |

Relative paths resolve from the project directory. Keep this server local and choose an MCP client you trust: after connecting, read tools can return your private chat content to that client. The application session file grants account access; keep it private and use Telegram's Devices settings to revoke a session if needed. No credentials, account/session files, private chat data, logs, or downloaded media are distributed with this project.

## Development

```sh
uv sync --locked
uv run python -m unittest discover -s tests -v
```

The test suite uses synthetic data and starts a real MCP stdio server with credentials and sessions deliberately absent. It does not connect to Telegram or send anything. Live-account behavior is not covered by the offline suite.

```text
tg_mcp/
  __main__.py  Interactive setup, login, status and stdio entry point
  config.py    Local configuration
  core.py      Telethon service
  format.py    Message formatting and chat reference parsing
  server.py    MCP tool registration
tests/         Offline unit and stdio integration tests
```

If something doesn't work or you have an idea for an improvement, open an issue or send a pull request.
