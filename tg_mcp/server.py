"""MCP layer: thin tool definitions over :class:`tg_mcp.core.TelegramService`."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated, Any, AsyncIterator, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from .core import TelegramService, TgError, friendly_error

INSTRUCTIONS = """\
These tools operate the user's personal Telegram account (Telethon user session, not a bot).
- `chat` accepts @username, a numeric id, a t.me link, 'me' (Saved Messages), or an unambiguous chat title. Prefer the exact chat= value returned by `dialogs` or `search_messages`.
- If you are not sure which chat the user means, call `dialogs` (optionally with query=) first instead of guessing.
- `history` returns messages oldest -> newest; pass before_id=<oldest id> to load older ones.
- Never delete messages or leave chats unless the user explicitly asked: those tools need confirm=true and are irreversible.
- Messages are sent from the user's real account. Double-check the recipient and the text before sending.
- If a tool says Telegram is not configured or not logged in, show the user the exact terminal command from the error message.
"""

ChatRef = Annotated[
    str | int,
    Field(
        description="@username, numeric chat id, t.me link, 'me' (Saved Messages), or an unambiguous chat title. Prefer chat= values returned by dialogs."
    ),
]
ParseMode = Annotated[
    Literal["md", "html"] | None,
    Field(description="Formatting: omit for plain text (default), 'md' for Telegram Markdown, 'html' for Telegram HTML."),
]

_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
_DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=True, idempotentHint=False)


def create_server(service: TelegramService | None = None) -> MCPServer:
    svc = service or TelegramService()

    @asynccontextmanager
    async def lifespan(_server: MCPServer) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await svc.close()

    server = MCPServer(
        "telegram",
        instructions=INSTRUCTIONS + (
            "\nWrite and file tools are enabled by the local operator."
            if svc.settings.enable_writes else
            "\nRead-only mode. Write and file tools are not exposed."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    async def _call(awaitable: Any) -> str:
        try:
            return await awaitable
        except TgError as exc:
            raise ToolError(str(exc)) from None
        except Exception as exc:  # noqa: BLE001 - everything must reach the model as clean text
            raise ToolError(friendly_error(exc)) from None

    # ------------------------------------------------------------------ read

    @server.tool(annotations=_READ_ONLY)
    async def status() -> str:
        """Check whether Telegram is configured, logged in and connected, and which account is used."""
        return await _call(svc.status()) + ("\nmode: read/write" if svc.settings.enable_writes else "\nmode: read-only")

    @server.tool(annotations=_READ_ONLY)
    async def dialogs(
        limit: Annotated[int, Field(description="Maximum chats to return (1-200).", ge=1, le=200)] = 30,
        query: Annotated[str | None, Field(description="Only chats whose title/username/phone contains this text.")] = None,
        unread_only: Annotated[bool, Field(description="Only chats with unread messages.")] = False,
        folder: Annotated[str | None, Field(description="Chat folder: folder name (e.g. 'Work'), 'archive', or numeric folder id.")] = None,
        include_preview: Annotated[bool, Field(description="Include a short preview of the last message.")] = True,
    ) -> str:
        """List the user's Telegram chats (dialogs) in Telegram's order: pinned first, then most recent. Shows chat= handles, type, unread counts and last-message previews."""
        return await _call(svc.dialogs(limit=limit, query=query, unread_only=unread_only, folder=folder, include_preview=include_preview))

    @server.tool(annotations=_READ_ONLY)
    async def history(
        chat: ChatRef,
        limit: Annotated[int, Field(description="How many messages to return (1-100).", ge=1, le=100)] = 20,
        before_id: Annotated[int | None, Field(description="Only messages older than this message id (for paging to older messages).")] = None,
        after_id: Annotated[int | None, Field(description="Only messages newer than this message id.")] = None,
        since: Annotated[str | None, Field(description="Start of range: ISO date/time (2026-12-22 or 2026-12-22T15:30) or 'today'/'yesterday'.")] = None,
        until: Annotated[str | None, Field(description="End of range: ISO date/time or 'today'/'yesterday' (a date-only value includes the whole day).")] = None,
    ) -> str:
        """Read message history of a chat. Returns up to `limit` messages, oldest -> newest, then use before_id=<oldest id> to page back. Includes message ids, dates, authors, text, media tags, replies and reactions."""
        return await _call(svc.history(chat=chat, limit=limit, before_id=before_id, after_id=after_id, since=since, until=until))

    @server.tool(annotations=_READ_ONLY)
    async def search_messages(
        query: Annotated[str, Field(description="Text to search for.")],
        chat: Annotated[ChatRef | None, Field(description="Limit the search to this chat. Omit to search across all chats.")] = None,
        limit: Annotated[int, Field(description="Maximum results (1-100).", ge=1, le=100)] = 20,
        since: Annotated[str | None, Field(description="Only messages on/after this ISO date/time or 'today'/'yesterday'.")] = None,
        until: Annotated[str | None, Field(description="Only messages on/before this ISO date/time or 'today'/'yesterday'.")] = None,
    ) -> str:
        """Search Telegram messages by text, either inside one chat or globally across all chats. Results are newest first; global results include the chat handle."""
        return await _call(svc.search_messages(query=query, chat=chat, limit=limit, since=since, until=until))

    @server.tool(annotations=_READ_ONLY)
    async def chat_info(chat: ChatRef) -> str:
        """Get details about a chat: name, type (user/bot/group/supergroup/channel), @username, numeric id, bio/about, participant count."""
        return await _call(svc.chat_info(chat=chat))

    @server.tool(annotations=_READ_ONLY)
    async def list_members(
        chat: ChatRef,
        query: Annotated[str | None, Field(description="Only members whose name/username matches this text.")] = None,
        limit: Annotated[int, Field(description="Maximum members to return (1-200).", ge=1, le=200)] = 50,
    ) -> str:
        """List participants of a group, supergroup or channel with their names, @usernames and numeric ids."""
        return await _call(svc.list_members(chat=chat, query=query, limit=limit))

    @server.tool(annotations=_READ_ONLY)
    async def contacts(
        query: Annotated[str | None, Field(description="Filter by name, username or phone.")] = None,
        limit: Annotated[int, Field(description="Maximum contacts to return (1-300).", ge=1, le=300)] = 100,
    ) -> str:
        """List the user's saved Telegram contacts (name, @username, id, phone)."""
        return await _call(svc.contacts(query=query, limit=limit))

    # ----------------------------------------------------------------- write

    if svc.settings.enable_writes:
        @server.tool(annotations=_WRITE)
        async def send_message(
            chat: ChatRef,
            text: Annotated[str, Field(description="Message text to send as the user.")],
            reply_to: Annotated[int | None, Field(description="Message id to reply to.")] = None,
            parse_mode: ParseMode = None,
            silent: Annotated[bool, Field(description="Send without notification sound.")] = False,
            link_preview: Annotated[bool, Field(description="Show a web page preview for links.")] = True,
        ) -> str:
            """Send a text message from the user's account to a chat (user, group, channel or 'me'). Long plain text is split into multiple messages automatically. Returns sent message ids."""
            return await _call(
                svc.send_message(chat=chat, text=text, reply_to=reply_to, parse_mode=parse_mode, silent=silent, link_preview=link_preview)
            )

        @server.tool(annotations=_WRITE)
        async def edit_message(
            chat: ChatRef,
            message_id: Annotated[int, Field(description="Id of the message to edit (the #id from history).")],
            text: Annotated[str, Field(description="New text of the message.")],
            parse_mode: ParseMode = None,
            link_preview: Annotated[bool, Field(description="Show a web page preview for links.")] = True,
        ) -> str:
            """Edit the text of a message previously sent by the user's account."""
            return await _call(svc.edit_message(chat=chat, message_id=message_id, text=text, parse_mode=parse_mode, link_preview=link_preview))

        @server.tool(annotations=_DESTRUCTIVE)
        async def delete_messages(
            chat: ChatRef,
            message_ids: Annotated[int | list[int] | str, Field(description="Message id, list of ids, or string like '#12, #13' to delete.")],
            revoke: Annotated[bool, Field(description="True = delete for everyone (where allowed), False = only from the user's account.")] = True,
            confirm: Annotated[bool, Field(description="Must be true. Set it only when the user explicitly asked to delete these messages.")] = False,
        ) -> str:
            """Delete one or more messages from a chat. Irreversible. Requires confirm=true, which you must set only after the user explicitly asked for the deletion."""
            return await _call(svc.delete_messages(chat=chat, message_ids=message_ids, revoke=revoke, confirm=confirm))

        @server.tool(annotations=_WRITE)
        async def forward_messages(
            chat: ChatRef,
            message_ids: Annotated[int | list[int] | str, Field(description="Message id, list of ids, or string like '#12, #13' to forward.")],
            to_chat: Annotated[ChatRef, Field(description="Destination chat (@username, id, 'me', ...).")],
        ) -> str:
            """Forward messages from one chat to another."""
            return await _call(svc.forward_messages(chat=chat, message_ids=message_ids, to_chat=to_chat))

        @server.tool(annotations=_WRITE)
        async def react(
            chat: ChatRef,
            message_id: Annotated[int, Field(description="Id of the message to react to.")],
            emoji: Annotated[str | None, Field(description="Emoji reaction like '👍'. Omit or pass empty string to remove the user's reaction.")] = None,
        ) -> str:
            """Set or remove the user's emoji reaction on a message."""
            return await _call(svc.react(chat=chat, message_id=message_id, emoji=emoji))

        @server.tool(annotations=_WRITE)
        async def mark_read(
            chat: ChatRef,
            max_id: Annotated[int | None, Field(description="Mark as read only messages up to this id. Omit to mark everything read.")] = None,
        ) -> str:
            """Mark a chat as read (clears its unread badge)."""
            return await _call(svc.mark_read(chat=chat, max_id=max_id))

        @server.tool(annotations=_WRITE)
        async def download_media(
            chat: ChatRef,
            message_id: Annotated[int, Field(description="Id of the message containing the photo/file/video/voice.")],
            path: Annotated[str | None, Field(description="Path within TG_DOWNLOAD_DIR; omit to use the download folder.")] = None,
        ) -> str:
            """Download media (photo, video, voice, document, sticker) from a message to a local file. Returns the saved file path, size and media type. Use the returned path to read/analyze the file."""
            return await _call(svc.download_media(chat=chat, message_id=message_id, path=path))

        @server.tool(annotations=_WRITE)
        async def send_file(
            chat: ChatRef,
            path: Annotated[str, Field(description="Path within TG_UPLOAD_DIR.")],
            caption: Annotated[str | None, Field(description="Optional caption, max 1024 characters.")] = None,
            reply_to: Annotated[int | None, Field(description="Message id to reply to.")] = None,
            parse_mode: ParseMode = None,
        ) -> str:
            """Send a local file (photo, video, document, audio) from disk to a chat as the user."""
            return await _call(svc.send_file(chat=chat, path=path, caption=caption, reply_to=reply_to, parse_mode=parse_mode))

        @server.tool(annotations=_WRITE)
        async def join_chat(
            link_or_username: Annotated[str, Field(description="Public @username / t.me/username, or private invite link t.me/+HASH or t.me/joinchat/HASH.")],
        ) -> str:
            """Join a public channel/supergroup or a private chat by invite link."""
            return await _call(svc.join_chat(link_or_username=link_or_username))

        @server.tool(annotations=_DESTRUCTIVE)
        async def leave_chat(
            chat: ChatRef,
            confirm: Annotated[bool, Field(description="Must be true. Set it only when the user explicitly asked to leave this chat or remove it.")] = False,
        ) -> str:
            """Leave a group/channel or remove a dialog (for private chats also deletes the history from the user's account). Requires confirm=true."""
            return await _call(svc.leave_chat(chat=chat, confirm=confirm))

    return server
