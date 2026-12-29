"""Telegram service layer: one persistent Telethon client, one tool = one method.

All user-facing problems raise :class:`TgError` with an actionable message;
the MCP layer turns those into tool errors without tracebacks.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from telethon import TelegramClient, errors, utils
from telethon.tl import functions, types

from .config import PROJECT_ROOT, Settings, get_settings, source_checkout
from .format import (
    author_of,
    describe_media,
    display_name,
    entity_kind,
    fmt_date,
    format_chat_header,
    format_dialog_line,
    format_message,
    format_user_line,
    human_size,
    normalize_parse_mode,
    normalize_peer_ref,
    peer_ref,
    split_text,
    text_of,
)


class TgError(Exception):
    """Anticipated, user-facing error. Message goes straight to the model."""


def _login_cmd() -> str:
    return f'uv run --directory "{PROJECT_ROOT}" tg-mcp login' if source_checkout() else 'tg-mcp login'


def _setup_cmd() -> str:
    return f'uv run --directory "{PROJECT_ROOT}" tg-mcp setup' if source_checkout() else 'tg-mcp setup'


def _not_configured_message() -> str:
    return (
        "Telegram MCP is not configured: TG_API_ID / TG_API_HASH are missing.\n"
        "1. Reuse your existing Telegram application API ID and hash via a private TG_HOME profile or environment. Telethon requires both even for an existing session.\n"
        f"2. To attach your own existing session, run in a terminal: {_login_cmd()} --session PATH.\n"
        f"For optional new-session phone login, the legacy command is: {_setup_cmd()}."
    )


def _not_logged_in_message(settings: Settings) -> str:
    return (
        f"Telegram is not logged in (no session file at {settings.session_path}).\n"
        f"Run in a terminal (it asks for phone, login code and 2FA password if set): {_login_cmd()}"
    )


_ERROR_HINTS: dict[str, str] = {
    "UsernameNotOccupiedError": "No Telegram user, group or channel has this username.",
    "UsernameInvalidError": "Invalid username.",
    "UsernamePurchaseAvailableError": "This username is not registered on Telegram.",
    "PeerIdInvalidError": "Cannot resolve this chat. Use the dialogs tool to get a valid chat= handle.",
    "ChatWriteForbiddenError": "You cannot write in this chat (not a member, or sending is forbidden).",
    "ChannelPrivateError": "This chat is private, or your account is not a member of it.",
    "ChatAdminRequiredError": "Admin rights are required for this action in this chat.",
    "UserBannedInChannelError": "Your account is banned in this chat.",
    "YouBlockedUserError": "You have blocked this user.",
    "UserPrivacyRestrictedError": "This user's privacy settings do not allow this action.",
    "UserIsBlockedError": "You have blocked this user.",
    "InputUserDeactivatedError": "This user account is deactivated.",
    "MessageIdInvalidError": "Message not found in this chat (wrong id or deleted).",
    "MessageEmptyError": "Message is empty.",
    "MessageNotModifiedError": "The message text is unchanged; nothing to edit.",
    "MediaCaptionTooLongError": "Caption is too long (Telegram allows 1024 characters).",
    "MediaEmptyError": "This message has no media to download.",
    "ChatSendPlainForbiddenError": "You cannot send plain text in this chat.",
    "ChatSendMediaForbiddenError": "You cannot send media in this chat.",
    "ChatSendStickersForbiddenError": "You cannot send stickers in this chat.",
    "InviteHashExpiredError": "The invite link is expired.",
    "InviteHashInvalidError": "The invite link is invalid.",
    "UserAlreadyParticipantError": "Your account is already a member of this chat.",
    "InviteRequestSentError": "Join request sent; waiting for an admin to approve it.",
    "ChannelsTooMuchError": "Your account has joined too many channels/supergroups.",
    "ReactionInvalidError": "This reaction is not allowed in this chat.",
    "ChatGuestSendForbiddenError": "You cannot send messages in this chat as a guest.",
    "FilePartMissingError": "File upload failed: part of the file is missing. Try again.",
    "FilePartsInvalidError": "Telegram rejected the file (invalid file parts).",
    "UserDeactivatedBanError": "Your Telegram account is banned/deactivated.",
    "AuthKeyUnregisteredError": "Telegram session is no longer valid.",
    "SessionRevokedError": "Telegram session was revoked from another device.",
    "SessionExpiredError": "Telegram session expired.",
}


def friendly_error(exc: BaseException) -> str:
    """Map a Telethon/OS exception to a short message for the model."""
    name = type(exc).__name__
    seconds = getattr(exc, "seconds", None)
    if name in ("FloodWaitError", "FloodPremiumWaitError", "SlowModeWaitError"):
        if seconds:
            return f"Telegram rate limit: retry after {seconds} seconds (flood wait)."
        return "Telegram rate limit: retry later."
    hint = _ERROR_HINTS.get(name)
    if hint:
        if name in ("AuthKeyUnregisteredError", "SessionRevokedError", "SessionExpiredError"):
            return f"{hint} Run in a terminal: {_login_cmd()}"
        return hint
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return "Telegram request timed out. Check the network connection and try again."
    if isinstance(exc, (ConnectionError, OSError)):
        return f"Network error talking to Telegram: {exc}"
    if isinstance(exc, errors.RPCError):
        return f"Telegram error {name}: {exc}"
    text = str(exc).strip()
    return f"{name}: {text}" if text else name


def parse_bound(value: str, *, end_of_day: bool = False) -> datetime:
    """Parse ISO date/datetime (or today/yesterday) into an aware datetime."""
    raw = str(value).strip()
    low = raw.lower()
    now = datetime.now().astimezone()
    if low in ("now", "сейчас"):
        return now
    if low in ("today", "сегодня", "yesterday", "вчера"):
        days = 1 if low in ("yesterday", "вчера") else 0
        base = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
        if end_of_day:
            base = base.replace(hour=23, minute=59, second=59, microsecond=999999)
        return base
    text = raw
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    date_only = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text))
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise TgError(
            f"Invalid date/time {raw!r}. Use ISO format like 2026-12-22, 2026-12-22T15:30, or 'today'/'yesterday'."
        ) from None
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    if date_only and end_of_day:
        parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
    return parsed


def _as_id_list(value: Any, *, limit: int = 100) -> list[int]:
    """Accept 12, '12', '#12, #13' or [12, 13] and return unique positive ids."""
    if isinstance(value, bool):
        raise TgError("message_ids must be an integer or a list of integers.")
    if isinstance(value, int):
        raw_items = [value]
    elif isinstance(value, str):
        raw_items = [int(x) for x in re.findall(r"\d+", value)]
    else:
        raw_items = []
        for item in value:
            if isinstance(item, bool):
                continue
            raw_items.append(int(item))
    out: list[int] = []
    for item in raw_items:
        if item > 0 and item not in out:
            out.append(item)
    if not out:
        raise TgError("message_ids is empty or invalid; pass a message id (e.g. 123) or a list of ids.")
    if len(out) > limit:
        raise TgError(f"Too many message ids ({len(out)}); max {limit} per call.")
    return out


def _within_dir(raw: str | None, directory: Path) -> Path:
    """Resolve relative/absolute paths and symlinks before checking containment."""
    root = directory.expanduser().resolve()
    target = Path(raw).expanduser() if raw else root
    if not target.is_absolute():
        target = root / target
    target = target.resolve()
    try:
        target.relative_to(root)
    except ValueError:
        raise TgError("File path must stay inside the configured media directory.") from None
    return target


def _safe_media_path(path: Path, settings: Settings) -> None:
    name = path.name.lower()
    session = settings.session_path.expanduser().resolve()
    if (
        path == session
        or name == ".env"
        or name.startswith(".env.")
        or name.startswith(".tg-mcp-env-")
        or ".session" in name
        or path.suffix.lower() in {".sqlite", ".sqlite3", ".db", ".pem", ".key"}
    ):
        raise TgError("Credential, session and database files are not allowed as media.")


class TelegramService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._client: TelegramClient | None = None
        self._me: Any = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ client
    async def _safe_disconnect(self, client: TelegramClient | None) -> None:
        if client is None:
            return
        try:
            await client.disconnect()
        except Exception:
            pass

    async def client(self) -> TelegramClient:
        if self._client is not None and self._client.is_connected():
            return self._client
        async with self._lock:
            if self._client is not None and self._client.is_connected():
                return self._client

            settings = self.settings
            if not settings.configured:
                raise TgError(_not_configured_message())
            if not settings.session_path.is_file():
                raise TgError(_not_logged_in_message(settings))

            settings.session_path.parent.mkdir(parents=True, exist_ok=True)
            client = TelegramClient(
                str(settings.session_path),
                settings.api_id,
                settings.api_hash,
                flood_sleep_threshold=3,
                connection_retries=3,
                retry_delay=1,
                timeout=15,
                auto_reconnect=True,
            )
            try:
                await client.connect()
            except Exception as exc:
                await self._safe_disconnect(client)
                raise TgError(f"Cannot connect to Telegram: {friendly_error(exc)}") from None

            try:
                authorized = await client.is_user_authorized()
            except errors.RPCError as exc:
                await self._safe_disconnect(client)
                raise TgError(
                    f"Telegram session could not be used ({friendly_error(exc)}).\n"
                    f"Run in a terminal to log in again: {_login_cmd()}"
                ) from None
            if not authorized:
                await self._safe_disconnect(client)
                raise TgError(
                    "Telegram session is not authorized anymore.\n"
                    f"Run in a terminal to log in again: {_login_cmd()}"
                )

            self._client = client
            self._me = await client.get_me()
            return client

    async def close(self) -> None:
        client = self._client
        self._client = None
        await self._safe_disconnect(client)

    async def me(self) -> Any:
        await self.client()
        return self._me

    # --------------------------------------------------------------- resolving
    async def _by_id(self, client: TelegramClient, peer_id: int) -> Any:
        try:
            return await client.get_entity(int(peer_id))
        except (ValueError, errors.PeerIdInvalidError):
            pass
        # Numeric ids need the access_hash that Telethon stores in the session
        # cache when it sees dialogs.
        try:
            async for _ in client.iter_dialogs(limit=300):
                pass
        except Exception:
            pass
        return await client.get_entity(int(peer_id))

    async def _find_dialogs_by_title(self, client: TelegramClient, query: str) -> list[Any]:
        q = query.strip().lower()
        if not q:
            return []
        exact: list[Any] = []
        partial: list[Any] = []
        async for dialog in client.iter_dialogs(limit=500):
            name = (dialog.name or "").lower()
            username = (getattr(dialog.entity, "username", None) or "").lower()
            if name == q or (username and username == q.lstrip("@")):
                exact.append(dialog.entity)
            elif q in name:
                partial.append(dialog.entity)
            if len(exact) + len(partial) > 30:
                break
        return exact if exact else partial

    async def resolve(self, ref: Any) -> Any:
        """Turn @username / id / t.me link / chat title into a Telethon entity."""
        client = await self.client()
        raw = str(ref).strip()
        if not raw:
            raise TgError("chat is required: pass @username, a numeric chat id from dialogs, or 'me'.")
        kind, value = normalize_peer_ref(raw)
        if kind == "me":
            return await self.me()
        if kind == "invalid":
            raise TgError(
                f"Cannot parse chat reference {raw!r}. Pass @username, numeric chat id, t.me link or 'me'."
            )
        if kind == "invite":
            raise TgError("That is an invite link. Use the join_chat tool to join it first.")
        if kind == "id":
            try:
                return await self._by_id(client, int(value))
            except Exception:
                raise TgError(
                    f"Chat id {value} was not found. Use the dialogs tool to list chats and pass the returned chat= value (prefer @username)."
                ) from None
        if kind in ("username", "maybe_username", "phone"):
            name = str(value).lstrip("@")
            try:
                return await client.get_entity(name)
            except Exception:
                pass
        matches = await self._find_dialogs_by_title(client, raw)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            shown = "\n".join(
                f"- {display_name(ent)} · chat={peer_ref(ent)} · {entity_kind(ent)}" for ent in matches[:8]
            )
            raise TgError(f"Chat name {raw!r} is ambiguous. Use one of these handles:\n{shown}")
        raise TgError(
            f"Chat {raw!r} was not found. Use the dialogs tool (optionally with query=...) to find the right chat= handle, or pass @username."
        )

    async def _resolve_folder(self, client: TelegramClient, folder: str) -> tuple[int, str]:
        text = str(folder).strip()
        try:
            folder_id = int(text)
            return folder_id, f"id={folder_id}"
        except ValueError:
            pass
        low = text.lower()
        if low in ("archive", "archived", "архив"):
            return 1, "archive"
        if low in ("main", "home", "основные", "основная"):
            return 0, "main"
        try:
            response = await client(functions.messages.GetDialogFiltersRequest())
            filters = list(getattr(response, "filters", None) or [])
        except Exception as exc:
            raise TgError(f"Could not load chat folders: {friendly_error(exc)}") from None
        names: list[str] = []
        for item in filters:
            if isinstance(item, types.DialogFilterDefault):
                continue
            title = text_of(getattr(item, "title", "")).strip()
            if title:
                names.append(title)
            if title.lower() == low:
                return int(item.id), title
        available = ", ".join(names) if names else "none"
        raise TgError(f"Unknown folder {folder!r}. Available folder names: {available} (plus: archive).")

    # ------------------------------------------------------------------- status
    async def status(self) -> str:
        settings = self.settings
        lines = [
            f"session file: {settings.session_path} ({'exists' if settings.session_path.is_file() else 'missing'})"
        ]
        if not settings.configured:
            lines.insert(0, "account: NOT configured")
            lines.append(f"next step: run in a terminal: {_setup_cmd()}")
            return "\n".join(lines)
        if not settings.session_path.is_file():
            lines.insert(0, "account: NOT logged in (API credentials are configured)")
            lines.append(f"next step: run in a terminal: {_login_cmd()}")
            return "\n".join(lines)
        try:
            me = await self.me()
        except TgError as exc:
            lines.insert(0, "account: not connected")
            lines.append(str(exc))
            return "\n".join(lines)
        username = f"@{me.username}" if me.username else "(no username)"
        lines.insert(0, f"account: {display_name(me)} {username} · id={me.id}")
        lines.append("state: connected")
        return "\n".join(lines)

    # ------------------------------------------------------------------ dialogs
    async def dialogs(
        self,
        limit: int = 30,
        query: str | None = None,
        unread_only: bool = False,
        folder: str | None = None,
        include_preview: bool = True,
    ) -> str:
        client = await self.client()
        limit = max(1, min(int(limit or 30), 200))
        folder_id: int | None = None
        folder_label = ""
        if folder not in (None, "", "all", "all chats"):
            folder_id, folder_label = await self._resolve_folder(client, str(folder))

        needle = (query or "").strip().lower()
        filtering = bool(needle) or bool(unread_only)
        out: list[str] = []
        unread_in_shown = 0
        scanned = 0
        scan_cap = 3000

        async for dialog in client.iter_dialogs(limit=None if filtering else limit, folder=folder_id):
            scanned += 1
            entity = dialog.entity
            if needle:
                haystack = " ".join(
                    str(x or "")
                    for x in (
                        dialog.name,
                        getattr(entity, "username", ""),
                        getattr(entity, "first_name", ""),
                        getattr(entity, "last_name", ""),
                        getattr(entity, "phone", ""),
                    )
                ).lower()
                if needle not in haystack:
                    if scanned >= scan_cap:
                        break
                    continue
            unread = getattr(dialog, "unread_count", 0) or 0
            if unread_only and unread <= 0:
                if scanned >= scan_cap:
                    break
                continue
            unread_in_shown += unread
            out.append(format_dialog_line(dialog, include_preview=bool(include_preview)))
            if len(out) >= limit:
                break

        bits = [f"{len(out)} chat(s) shown"]
        if folder_label:
            bits.append(f"folder={folder_label}")
        if needle:
            bits.append(f"query={query!r}")
        if unread_only:
            bits.append("unread only")
        header = ", ".join(bits) + f" · unread in shown: {unread_in_shown}"
        if not out:
            return header + "\nNo chats matched. Try without query/unread_only or another folder."
        return (
            header
            + "\nUse the chat= value (prefer @username) with the other tools. Order is Telegram's own (pinned, then most recent).\n"
            + "\n".join(out)
        )

    # ------------------------------------------------------------------ history
    async def history(
        self,
        chat: Any,
        limit: int = 20,
        before_id: int | None = None,
        after_id: int | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        limit = max(1, min(int(limit or 20), 100))
        before = int(before_id) if before_id else None
        after = int(after_id) if after_id else None
        since_dt = parse_bound(since, end_of_day=False) if since else None
        until_dt = parse_bound(until, end_of_day=True) if until else None

        collected: list[Any] = []
        scanned = 0
        scan_cap = 3000
        truncated = False

        if since_dt is not None:
            # Oldest -> newest starting at `since`, so we do not scan the whole chat.
            kwargs: dict[str, Any] = {"reverse": True, "max_id": before or 0, "min_id": after or 0}
            if after is None:
                kwargs["offset_date"] = since_dt
            async for msg in client.iter_messages(entity, limit=None, **kwargs):
                scanned += 1
                if scanned > scan_cap:
                    truncated = True
                    break
                msg_date = getattr(msg, "date", None)
                if msg_date is not None and msg_date < since_dt:
                    continue
                if until_dt is not None and msg_date is not None and msg_date > until_dt:
                    break
                if before is not None and msg.id >= before:
                    continue
                if after is not None and msg.id <= after:
                    continue
                collected.append(msg)
                if len(collected) >= limit:
                    break
        else:
            kwargs = {"max_id": before or 0, "min_id": after or 0}
            if until_dt is not None:
                kwargs["offset_date"] = until_dt
            async for msg in client.iter_messages(entity, limit=None, **kwargs):
                scanned += 1
                if scanned > scan_cap:
                    truncated = True
                    break
                msg_date = getattr(msg, "date", None)
                if until_dt is not None and msg_date is not None and msg_date > until_dt:
                    continue
                if before is not None and msg.id >= before:
                    continue
                if after is not None and msg.id <= after:
                    continue
                collected.append(msg)
                if len(collected) >= limit:
                    break
            collected.reverse()

        header = f"Chat: {format_chat_header(entity)}"
        if not collected:
            return header + "\nNo messages found for the given range."
        ids = [m.id for m in collected]
        lines = [header, f"Showing {len(collected)} message(s), oldest → newest (ids {min(ids)}–{max(ids)})."]
        if len(collected) >= limit:
            lines.append(f"Older messages: call history with chat={peer_ref(entity)} and before_id={min(ids)} (or narrow with since/until).")
        if truncated:
            lines.append("(Stopped after scanning many messages; narrow the range with since/until or ids.)")
        lines.append("")
        lines.append("\n\n".join(format_message(m) for m in collected))
        return "\n".join(lines)

    # ------------------------------------------------------------------- search
    async def _message_chat_label(self, client: TelegramClient, message: Any, cache: dict[int, str]) -> str:
        peer = getattr(message, "peer_id", None)
        if peer is None:
            return "chat=unknown"
        try:
            peer_id = utils.get_peer_id(peer)
        except Exception:
            return "chat=unknown"
        if peer_id in cache:
            return cache[peer_id]
        label = f"chat_id={peer_id}"
        try:
            entity = await client.get_entity(peer_id)
            label = f"{display_name(entity)} · chat={peer_ref(entity)}"
        except Exception:
            pass
        cache[peer_id] = label
        return label

    async def search_messages(
        self,
        query: str,
        chat: Any | None = None,
        limit: int = 20,
        since: str | None = None,
        until: str | None = None,
    ) -> str:
        client = await self.client()
        query = (query or "").strip()
        if not query:
            raise TgError("query is required for search_messages.")
        limit = max(1, min(int(limit or 20), 100))
        since_dt = parse_bound(since, end_of_day=False) if since else None
        until_dt = parse_bound(until, end_of_day=True) if until else None

        entity = await self.resolve(chat) if chat not in (None, "") else None
        results: list[Any] = []
        scanned = 0
        truncated = False
        scan_cap = 1500
        kwargs: dict[str, Any] = {"search": query}
        if until_dt is not None:
            kwargs["offset_date"] = until_dt
        async for msg in client.iter_messages(entity, limit=None, **kwargs):
            scanned += 1
            if scanned > scan_cap:
                truncated = True
                break
            msg_date = getattr(msg, "date", None)
            if until_dt is not None and msg_date is not None and msg_date > until_dt:
                continue
            if since_dt is not None and msg_date is not None and msg_date < since_dt:
                break
            results.append(msg)
            if len(results) >= limit:
                break

        scope = f"in {display_name(entity)} ({peer_ref(entity)})" if entity is not None else "across all chats"
        if not results:
            return f"No messages found for {query!r} {scope}."
        lines = [f"Found {len(results)} message(s) for {query!r} {scope} (newest first)."]
        if len(results) >= limit:
            lines.append("Raise limit or narrow the query/date range to see more.")
        if truncated:
            lines.append("(Search stopped after scanning many messages; narrow the date range or specify a chat.)")
        lines.append("")
        label_cache: dict[int, str] = {}
        for msg in results:
            block = format_message(msg)
            if entity is None:
                label = await self._message_chat_label(client, msg, label_cache)
                first, sep, rest = block.partition("\n")
                block = f"[{label}] {first}" + (f"{sep}{rest}" if sep else "")
            lines.append(block)
            lines.append("")
        return "\n".join(lines).rstrip()

    # -------------------------------------------------------------------- write
    async def send_message(
        self,
        chat: Any,
        text: str,
        reply_to: int | None = None,
        parse_mode: str | None = None,
        silent: bool = False,
        link_preview: bool = True,
    ) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        if not isinstance(text, str) or not text.strip():
            raise TgError("text is empty; nothing to send.")
        try:
            mode = normalize_parse_mode(parse_mode)
        except ValueError as exc:
            raise TgError(str(exc)) from None
        if mode is not None and len(text) > 4096:
            raise TgError(
                "Text with parse_mode is longer than 4096 characters. Send shorter parts or omit parse_mode so it can be split automatically."
            )
        parts = split_text(text, 4096)
        sent: list[Any] = []
        for index, part in enumerate(parts):
            msg = await client.send_message(
                entity,
                part,
                reply_to=int(reply_to) if (reply_to and index == 0) else None,
                parse_mode=mode,
                silent=bool(silent),
                link_preview=bool(link_preview),
            )
            sent.append(msg)
        ids = ", ".join(f"#{m.id}" for m in sent if m is not None)
        suffix = f" ({len(sent)} parts)" if len(sent) > 1 else ""
        return f"Sent to {display_name(entity)} ({peer_ref(entity)}): {ids}{suffix}"

    async def edit_message(
        self,
        chat: Any,
        message_id: int,
        text: str,
        parse_mode: str | None = None,
        link_preview: bool = True,
    ) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        if not isinstance(text, str) or not text:
            raise TgError("text is empty; nothing to edit.")
        if len(text) > 4096:
            raise TgError("Edited text is longer than 4096 characters (Telegram limit for edits).")
        try:
            mode = normalize_parse_mode(parse_mode)
        except ValueError as exc:
            raise TgError(str(exc)) from None
        msg = await client.edit_message(
            entity, int(message_id), text, parse_mode=mode, link_preview=bool(link_preview)
        )
        return f"Edited message #{getattr(msg, 'id', message_id)} in {display_name(entity)} ({peer_ref(entity)})."

    async def delete_messages(
        self,
        chat: Any,
        message_ids: Any,
        revoke: bool = True,
        confirm: bool = False,
    ) -> str:
        if not confirm:
            raise TgError(
                "Deleting messages is destructive. Ask the user to confirm, then call again with confirm=true."
            )
        client = await self.client()
        entity = await self.resolve(chat)
        ids = _as_id_list(message_ids)
        await client.delete_messages(entity, ids, revoke=bool(revoke))
        scope = "for everyone" if revoke else "for your account only"
        return f"Deleted {len(ids)} message(s) in {display_name(entity)} ({peer_ref(entity)}) {scope}: {', '.join(f'#{i}' for i in ids)}."

    async def forward_messages(self, chat: Any, message_ids: Any, to_chat: Any) -> str:
        client = await self.client()
        source = await self.resolve(chat)
        target = await self.resolve(to_chat)
        ids = _as_id_list(message_ids, limit=50)
        result = await client.forward_messages(target, ids, from_peer=source)
        messages = list(result) if isinstance(result, (list, tuple)) else [result]
        new_ids = [m.id for m in messages if m is not None and getattr(m, "id", None)]
        if not new_ids:
            return f"Forwarded {len(ids)} message(s) from {display_name(source)} to {display_name(target)}."
        return (
            f"Forwarded {len(new_ids)} message(s) from {display_name(source)} ({peer_ref(source)}) "
            f"to {display_name(target)} ({peer_ref(target)}): {', '.join(f'#{i}' for i in new_ids)}."
        )

    async def react(self, chat: Any, message_id: int, emoji: str | None = None) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        peer = await client.get_input_entity(entity)
        reaction_emoji = (emoji or "").strip()
        reaction = [types.ReactionEmoji(emoticon=reaction_emoji)] if reaction_emoji else []
        await client(
            functions.messages.SendReactionRequest(
                peer=peer, msg_id=int(message_id), reaction=reaction
            )
        )
        if reaction_emoji:
            return f"Set reaction {reaction_emoji} on message #{message_id} in {display_name(entity)} ({peer_ref(entity)})."
        return f"Removed reaction from message #{message_id} in {display_name(entity)} ({peer_ref(entity)})."

    async def mark_read(self, chat: Any, max_id: int | None = None) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        await client.send_read_acknowledge(entity, max_id=int(max_id) if max_id else None)
        suffix = f" up to message #{max_id}" if max_id else " (all unread)"
        return f"Marked {display_name(entity)} ({peer_ref(entity)}) as read{suffix}."

    # -------------------------------------------------------------------- files
    async def download_media(self, chat: Any, message_id: int, path: str | None = None) -> str:
        dest = _within_dir(path, self.settings.download_dir)
        _safe_media_path(dest, self.settings)
        if dest.exists() and not dest.is_dir():
            raise TgError("Download target already exists; choose a different file.")
        client = await self.client()
        entity = await self.resolve(chat)
        msg = await client.get_messages(entity, ids=int(message_id))
        if msg is None:
            raise TgError(f"Message #{message_id} was not found in {display_name(entity)} ({peer_ref(entity)}).")
        if getattr(msg, "media", None) is None and not getattr(msg, "document", None) and not getattr(msg, "photo", None):
            raise TgError(f"Message #{message_id} has no media/file to download.")
        # Telethon chooses a filename when given a directory.
        if not path or dest == self.settings.download_dir.expanduser().resolve() or dest.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
        result = await client.download_media(msg, file=str(dest))
        if not result:
            raise TgError("Telegram returned no file for this message.")
        saved = _within_dir(str(result), self.settings.download_dir)
        _safe_media_path(saved, self.settings)
        size = saved.stat().st_size if saved.is_file() else 0
        media = describe_media(msg) or "[file]"
        caption = (getattr(msg, "message", None) or "").strip().replace("\n", " ")
        if len(caption) > 200:
            caption = caption[:200].rstrip() + "…"
        lines = [f"Downloaded {media}" + (f" — {caption}" if caption else "")]
        lines.append(f"Saved to: {saved} ({human_size(size)})")
        return "\n".join(lines)

    async def send_file(
        self,
        chat: Any,
        path: str,
        caption: str | None = None,
        reply_to: int | None = None,
        parse_mode: str | None = None,
    ) -> str:
        upload_root = self.settings.upload_dir or self.settings.download_dir.parent / "uploads"
        file_path = _within_dir(path, upload_root)
        _safe_media_path(file_path, self.settings)
        if not file_path.is_file():
            raise TgError(f"File not found in the upload directory: {file_path.name}")
        client = await self.client()
        entity = await self.resolve(chat)
        if caption and len(caption) > 1024:
            raise TgError(
                "Caption is too long (Telegram allows 1024 characters). Send the file without a caption and put the text in a separate message."
            )
        try:
            mode = normalize_parse_mode(parse_mode)
        except ValueError as exc:
            raise TgError(str(exc)) from None
        result = await client.send_file(
            entity,
            str(file_path),
            caption=caption or None,
            reply_to=int(reply_to) if reply_to else None,
            parse_mode=mode,
        )
        first = result[0] if isinstance(result, (list, tuple)) else result
        msg_id = getattr(first, "id", None)
        suffix = f": #{msg_id}" if msg_id else ""
        return (
            f"Sent file {file_path.name} ({human_size(file_path.stat().st_size)}) "
            f"to {display_name(entity)} ({peer_ref(entity)}){suffix}"
        )

    # -------------------------------------------------------------- chat infos
    async def chat_info(self, chat: Any) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        lines = [
            f"name: {display_name(entity)}",
            f"chat: {peer_ref(entity)}",
            f"type: {entity_kind(entity)}",
            f"id: {getattr(entity, 'id', '?')}",
        ]
        username = getattr(entity, "username", None)
        if username:
            lines.append(f"username: @{username}")
        if isinstance(entity, types.User):
            lines.append(f"bot: {'yes' if entity.bot else 'no'}")
            if entity.verified:
                lines.append("verified: yes")
            if entity.deleted:
                lines.append("deleted: yes")
            if getattr(entity, "phone", None):
                lines.append(f"phone: {entity.phone}")
            try:
                full = await client(functions.users.GetFullUserRequest(entity))
                about = getattr(getattr(full, "full_user", None), "about", None)
                if about:
                    lines.append(f"bio: {about.strip()}")
                common = getattr(full, "common_chats_count", None)
                if common:
                    lines.append(f"common_chats: {common}")
            except Exception:
                pass
        elif isinstance(entity, types.Channel):
            count = getattr(entity, "participants_count", None)
            if count:
                lines.append(f"participants: {count}")
            if getattr(entity, "verified", False):
                lines.append("verified: yes")
            if getattr(entity, "left", False):
                lines.append("joined: no")
            try:
                full = await client(functions.channels.GetFullChannelRequest(entity))
                full_chat = getattr(full, "full_chat", None)
                about = getattr(full_chat, "about", None)
                if about:
                    lines.append(f"about: {about.strip()}")
                if getattr(full_chat, "participants_count", None):
                    lines.append(f"participants: {full_chat.participants_count}")
            except Exception:
                pass
        else:
            count = getattr(entity, "participants_count", None)
            if count:
                lines.append(f"participants: {count}")
            try:
                full = await client(functions.messages.GetFullChatRequest(entity.id))
                about = getattr(getattr(full, "full_chat", None), "about", None)
                if about:
                    lines.append(f"about: {about.strip()}")
            except Exception:
                pass
        return "\n".join(lines)

    async def list_members(self, chat: Any, query: str | None = None, limit: int = 50) -> str:
        client = await self.client()
        entity = await self.resolve(chat)
        if isinstance(entity, types.User):
            raise TgError("Private chats do not have a member list; use chat_info instead.")
        limit = max(1, min(int(limit or 50), 200))
        search = (query or "").strip()
        rows: list[str] = []
        async for user in client.iter_participants(entity, search=search, limit=limit):
            rows.append(format_user_line(user))
        header = f"Members of {format_chat_header(entity)}"
        if search:
            header += f" matching {search!r}"
        header += f" (showing {len(rows)}"
        header += f", limit {limit})" if len(rows) >= limit else ")"
        if not rows:
            return header + "\nNo members found."
        return header + "\n" + "\n".join(rows)

    async def contacts(self, query: str | None = None, limit: int = 100) -> str:
        client = await self.client()
        limit = max(1, min(int(limit or 100), 300))
        response = await client(functions.contacts.GetContactsRequest(hash=0))
        users: list[Any] = [u for u in (getattr(response, "users", None) or []) if not getattr(u, "deleted", False)]
        needle = (query or "").strip().lower()
        if needle:
            def haystack(user: Any) -> str:
                return " ".join(
                    str(x or "")
                    for x in (
                        getattr(user, "first_name", ""),
                        getattr(user, "last_name", ""),
                        getattr(user, "username", ""),
                        getattr(user, "phone", ""),
                    )
                ).lower()
            users = [u for u in users if needle in haystack(u)]
        users.sort(key=lambda u: display_name(u).lower())
        shown = users[:limit]
        header = f"Contacts: {len(shown)} shown"
        if needle:
            header += f" (query={query!r})"
        if len(users) > len(shown):
            header += f" of {len(users)} matches"
        header += ". Use @username or id as chat=."
        if not shown:
            return header + "\nNo contacts found."
        return header + "\n" + "\n".join(format_user_line(u) for u in shown)

    async def join_chat(self, link_or_username: str) -> str:
        client = await self.client()
        raw = (link_or_username or "").strip()
        if not raw:
            raise TgError("Pass a public @username / t.me/username link, or a private invite link t.me/+HASH.")
        kind, value = normalize_peer_ref(raw)
        if kind == "invite":
            try:
                response = await client(functions.messages.ImportChatInviteRequest(str(value)))
            except errors.UserAlreadyParticipantError:
                return "Your account is already a member of this chat."
            chats = list(getattr(response, "chats", None) or [])
            if chats:
                chat = chats[0]
                return f"Joined {display_name(chat)} (chat={peer_ref(chat)})."
            return "Joined the chat."
        if kind in ("username", "maybe_username"):
            username = str(value).lstrip("@")
            entity = await client.get_entity(username)
            if not isinstance(entity, types.Channel):
                raise TgError(
                    f"@{username} is not a public channel or supergroup that can be joined (it is a {entity_kind(entity)})."
                )
            try:
                await client(functions.channels.JoinChannelRequest(entity))
            except errors.UserAlreadyParticipantError:
                return f"Already a member of {display_name(entity)} ({peer_ref(entity)})."
            return f"Joined {display_name(entity)} ({peer_ref(entity)})."
        raise TgError("Pass a public @username / t.me/username link, or a private invite link t.me/+HASH.")

    async def leave_chat(self, chat: Any, confirm: bool = False) -> str:
        if not confirm:
            raise TgError(
                "Leaving removes the chat and its history from your account. Ask the user to confirm, then call again with confirm=true."
            )
        client = await self.client()
        entity = await self.resolve(chat)
        await client.delete_dialog(entity)
        return f"Left {display_name(entity)} ({peer_ref(entity)}) and removed it from your dialog list."
