"""Pure formatting / parsing helpers. Kept free of network and client state so
they can be unit-tested without Telegram."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

MAX_MESSAGE_CHARS = 1500
MAX_PREVIEW_CHARS = 100

_ME_ALIASES = {
    "me", "self", "saved", "saved messages", "saved message",
    "избранное", "сохранённое", "сохраненные", "сохранённые", "сохраненное",
}

_TELEGRAM_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/(.*)$",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"^-?\d+$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
_PHONE_RE = re.compile(r"^\+\d{6,15}$")


def text_of(value: Any) -> str:
    """Telegram text is either a str or a TextWithEntities-like object."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    inner = getattr(value, "text", None)
    return str(inner) if inner is not None else str(value)


def human_size(size: Any) -> str:
    try:
        n = float(size or 0)
    except (TypeError, ValueError):
        return "?"
    if n < 1024:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
    return f"{n:.1f} TB"


def fmt_date(value: datetime | None) -> str:
    if value is None:
        return "?"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone().strftime("%Y-%m-%d %H:%M")


def fmt_short_date(value: datetime | None) -> str:
    if value is None:
        return "?"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone().strftime("%m-%d %H:%M")


def display_name(entity: Any) -> str:
    if entity is None:
        return "?"
    title = getattr(entity, "title", None)
    if title:
        return str(title)
    first = getattr(entity, "first_name", None) or ""
    last = getattr(entity, "last_name", None) or ""
    name = f"{first} {last}".strip()
    if name:
        return name
    username = getattr(entity, "username", None)
    if username:
        return f"@{username}"
    entity_id = getattr(entity, "id", None)
    return f"id{entity_id}" if entity_id is not None else "?"


def entity_kind(entity: Any) -> str:
    from telethon.tl import types as tl

    if isinstance(entity, tl.User):
        return "bot" if getattr(entity, "bot", False) else "user"
    if isinstance(entity, tl.Chat):
        return "group"
    if isinstance(entity, tl.Channel):
        return "supergroup" if getattr(entity, "megagroup", False) else "channel"
    return "chat"


def peer_ref(entity: Any) -> str:
    """Short handle accepted by all tools: @username when available, else marked id."""
    username = getattr(entity, "username", None)
    if username:
        return f"@{username}"
    try:
        from telethon import utils

        return str(utils.get_peer_id(entity))
    except Exception:
        return str(getattr(entity, "id", "?"))


def normalize_peer_ref(ref: str) -> tuple[str, Any]:
    """Parse user-supplied chat reference into ``(kind, value)``.

    Kinds: me, username, maybe_username, id, invite, text, invalid.
    """
    raw = (ref or "").strip()
    if not raw:
        return ("invalid", raw)
    low = raw.lower()
    if low in _ME_ALIASES:
        return ("me", None)

    match = _TELEGRAM_URL_RE.match(raw)
    if match:
        path = match.group(1).split("?", 1)[0].strip("/")
        parts = [part for part in path.split("/") if part]
        if not parts:
            return ("invalid", raw)
        head = parts[0]
        if head == "c" and len(parts) >= 2 and parts[1].isdigit():
            return ("id", int("-100" + parts[1]))
        if head in ("joinchat", "addlist") and len(parts) >= 2:
            return ("invite", parts[1])
        if head == "s" and len(parts) >= 2:
            return ("username", parts[1])
        if head.startswith("+") and len(head) > 1:
            return ("invite", head[1:])
        if _USERNAME_RE.match(head):
            return ("username", head)
        return ("invalid", raw)

    if raw.startswith("@"):
        name = raw[1:].strip()
        return ("username", name) if name else ("invalid", raw)

    if _NUMBER_RE.match(raw):
        return ("id", int(raw))

    if _PHONE_RE.match(raw):
        return ("maybe_username", raw)

    if _USERNAME_RE.match(raw) and any(ch.isalpha() for ch in raw):
        # Could be a username, or a short chat title like "Vasya".
        return ("maybe_username", raw)

    return ("text", raw)


def normalize_parse_mode(mode: str | None) -> str | None:
    if mode is None:
        return None
    value = str(mode).strip().lower()
    if value in ("", "none", "plain", "text"):
        return None
    if value in ("md", "markdown"):
        return "md"
    if value == "html":
        return "html"
    raise ValueError("parse_mode must be 'md', 'html' or omitted for plain text")


def split_text(text: str, limit: int = 4096) -> list[str]:
    """Split plain text into Telegram-sized chunks, preferring line/word breaks."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    rest = text
    while len(rest) > limit:
        cut = rest.rfind("\n", 0, limit + 1)
        if cut < limit // 2:
            cut = rest.rfind(" ", 0, limit + 1)
        if cut < limit // 2:
            cut = limit
        part = rest[:cut].rstrip()
        if not part:
            cut = limit
            part = rest[:cut]
        parts.append(part)
        rest = rest[cut:].lstrip("\n")
    if rest:
        parts.append(rest)
    return parts


def truncate_text(text: str, limit: int = MAX_MESSAGE_CHARS) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) <= limit:
        return text
    hidden = len(text) - limit
    return text[:limit].rstrip() + f"\n… [+{hidden} chars truncated]"


def _size_of_document(document: Any) -> int:
    size = getattr(document, "size", 0) or 0
    # Older layers (and photos) may not expose .size; fall back to attributes.
    if not size:
        for attr in getattr(document, "attributes", None) or []:
            size = max(size, getattr(attr, "size", 0) or 0)
    return int(size)


def describe_media(message: Any) -> str:
    """Compact one-line description like ``[photo 1280x720]`` or ``[file a.pdf, 12.0 KB]``."""
    media = getattr(message, "media", None)
    if media is None:
        return ""
    from telethon.tl import types as tl

    try:
        if isinstance(media, tl.MessageMediaEmpty):
            return ""
        if isinstance(media, tl.MessageMediaPhoto):
            width = height = size = 0
            photo = getattr(media, "photo", None)
            for item in getattr(photo, "sizes", None) or []:
                w = getattr(item, "w", 0) or 0
                h = getattr(item, "h", 0) or 0
                if w * h >= width * height and (w or h):
                    width, height = w, h
                size = max(size, getattr(item, "size", 0) or 0)
            bits = ["photo"]
            if width and height:
                bits.append(f"{width}x{height}")
            if size:
                bits.append(human_size(size))
            return "[" + " ".join(bits) + "]"

        if isinstance(media, tl.MessageMediaDocument):
            document = getattr(media, "document", None)
            if not isinstance(document, tl.Document):
                return "[document]"
            attrs = list(getattr(document, "attributes", None) or [])
            find = lambda cls: next((a for a in attrs if isinstance(a, cls)), None)  # noqa: E731
            size = human_size(_size_of_document(document))
            file_attr = find(tl.DocumentAttributeFilename)
            filename = getattr(file_attr, "file_name", None) if file_attr else None

            sticker = find(tl.DocumentAttributeSticker)
            if sticker:
                alt = getattr(sticker, "alt", "") or ""
                return f"[sticker {alt}]" if alt else "[sticker]"
            if find(tl.DocumentAttributeAnimated):
                return "[gif]"
            audio = find(tl.DocumentAttributeAudio)
            if audio:
                duration = int(getattr(audio, "duration", 0) or 0)
                if getattr(audio, "voice", False):
                    return f"[voice {duration}s]"
                title = getattr(audio, "title", None) or filename or "audio"
                performer = getattr(audio, "performer", None)
                label = f"{performer} - {title}" if performer else title
                return f"[audio {label}, {duration}s]"
            video = find(tl.DocumentAttributeVideo)
            if video:
                duration = int(getattr(video, "duration", 0) or 0)
                width = getattr(video, "w", 0) or 0
                height = getattr(video, "h", 0) or 0
                if getattr(video, "round_message", False):
                    return f"[video note {duration}s]"
                dims = f" {width}x{height}" if width and height else ""
                return f"[video {duration}s{dims}, {size}]"
            if filename:
                return f"[file {filename}, {size}]"
            mime = getattr(document, "mime_type", None) or "document"
            return f"[document {mime}, {size}]"

        if isinstance(media, tl.MessageMediaWebPage):
            page = getattr(media, "webpage", None)
            if isinstance(page, tl.WebPage):
                title = getattr(page, "title", None) or ""
                url = getattr(page, "url", None) or getattr(page, "display_url", None) or ""
                if title and url:
                    return f"[link: {title} — {url}]"
                if title:
                    return f"[link: {title}]"
            return ""

        if isinstance(media, tl.MessageMediaPoll):
            question = text_of(getattr(getattr(media, "poll", None), "question", ""))
            return f"[poll: {question}]" if question else "[poll]"

        if isinstance(media, (tl.MessageMediaGeo, tl.MessageMediaGeoLive)):
            geo = getattr(media, "geo", None)
            lat = getattr(geo, "lat", None)
            lon = getattr(geo, "long", None)
            if lat is not None and lon is not None:
                return f"[location {lat}, {lon}]"
            return "[location]"

        if isinstance(media, tl.MessageMediaContact):
            parts = [getattr(media, "first_name", "") or "", getattr(media, "last_name", "") or ""]
            name = " ".join(p for p in parts if p).strip()
            phone = getattr(media, "phone_number", "") or ""
            return f"[contact {name} {phone}]".replace("  ", " ").strip()

        if isinstance(media, tl.MessageMediaDice):
            return f"[dice {getattr(media, 'value', '')}]".replace(" ]", "]")

        if isinstance(media, tl.MessageMediaGame):
            game = getattr(media, "game", None)
            title = getattr(game, "title", None)
            return f"[game: {title}]" if title else "[game]"

        if isinstance(media, tl.MessageMediaUnsupported):
            return "[unsupported media]"
    except Exception:
        pass
    return f"[{type(media).__name__.replace('MessageMedia', '').lower() or 'media'}]"


_SERVICE_ACTIONS = {
    "MessageActionChatAddUser": "added a user",
    "MessageActionChatJoinedByLink": "joined via invite link",
    "MessageActionChatJoinedByRequest": "joined by request",
    "MessageActionChatDeleteUser": "removed a user",
    "MessageActionChatEditTitle": "changed chat title",
    "MessageActionChatEditPhoto": "changed chat photo",
    "MessageActionChatDeletePhoto": "removed chat photo",
    "MessageActionPinMessage": "pinned a message",
    "MessageActionHistoryClear": "cleared history",
    "MessageActionChatCreate": "created the group",
    "MessageActionChannelCreate": "created the channel",
    "MessageActionChannelMigrateFrom": "migrated the chat",
    "MessageActionChatMigrateTo": "migrated to a supergroup",
    "MessageActionPhoneCall": "phone call",
    "MessageActionGroupCall": "started a group call",
    "MessageActionInviteToGroupCall": "invited to a group call",
    "MessageActionScreenshotTaken": "took a screenshot",
    "MessageActionContactSignUp": "joined Telegram",
    "MessageActionSetMessagesTTL": "changed auto-delete timer",
    "MessageActionTopicCreate": "created a topic",
    "MessageActionTopicEdit": "edited a topic",
    "MessageActionBotAllowed": "allowed a bot",
    "MessageActionPaymentSentMe": "made a payment",
    "MessageActionGiftCode": "sent a gift code",
    "MessageActionGiveawayLaunch": "launched a giveaway",
    "MessageActionGeoProximityReached": "came online nearby",
}


def describe_service_action(action: Any) -> str:
    if action is None:
        return ""
    name = type(action).__name__
    label = _SERVICE_ACTIONS.get(name, name.replace("MessageAction", "").lower() or "service")
    if name == "MessageActionChatEditTitle":
        title = getattr(action, "title", None)
        if title:
            label += f" to {title!r}"
    return label


def author_of(message: Any) -> str:
    if getattr(message, "out", False):
        return "me"
    try:
        sender = message.sender
    except Exception:
        sender = None
    if sender is None:
        sender_id = getattr(message, "sender_id", None)
        return f"id{sender_id}" if sender_id is not None else "unknown"
    name = display_name(sender)
    username = getattr(sender, "username", None)
    if username and not name.startswith("@"):
        return f"{name} (@{username})"
    return name


def format_reactions(message: Any) -> str:
    reactions = getattr(message, "reactions", None)
    if not reactions:
        return ""
    parts: list[str] = []
    for item in getattr(reactions, "results", None) or []:
        reaction = getattr(item, "reaction", None)
        emoji = getattr(reaction, "emoticon", None)
        if not emoji:
            emoji = "custom" if getattr(reaction, "document_id", None) is not None else "?"
        count = getattr(item, "count", 1) or 1
        parts.append(f"{emoji}×{count}")
    return " ".join(parts)


def format_message(message: Any, max_text: int = MAX_MESSAGE_CHARS) -> str:
    """Render one message as a compact block for an LLM."""
    lines: list[str] = []
    head = f"#{message.id} · {fmt_date(getattr(message, 'date', None))} · {author_of(message)}"
    flags: list[str] = []
    if getattr(message, "edit_date", None):
        flags.append("edited")
    if getattr(message, "post", False) and getattr(message, "views", None) is not None:
        flags.append(f"views {message.views}")
    if flags:
        head += " · " + " · ".join(flags)
    lines.append(head)

    forward = getattr(message, "forward", None)
    if forward is not None:
        source = getattr(forward, "from_name", None)
        if not source:
            from_id = getattr(forward, "from_id", None)
            source = display_name(from_id) if from_id is not None else None
            if source in ("?", None):
                source = getattr(forward, "chat", None)
                source = getattr(source, "title", None) if source is not None else None
        lines.append(f"↪ forwarded from {source or 'unknown'}")

    reply_to = getattr(message, "reply_to_msg_id", None)
    if reply_to:
        lines.append(f"↳ reply to #{reply_to}")

    body = truncate_text(getattr(message, "message", None) or "", max_text)
    media = describe_media(message)
    if body:
        lines.append(body)
    if media:
        lines.append(media)
    elif getattr(message, "media", None) is not None and not body:
        lines.append("[media]")

    reactions = format_reactions(message)
    if reactions:
        lines.append(f"reactions: {reactions}")

    action = getattr(message, "action", None)
    if action is not None:
        lines.append(f"[service: {describe_service_action(action)}]")
    return "\n".join(lines)


def format_messages(messages: list[Any], empty: str = "No messages.") -> str:
    if not messages:
        return empty
    return "\n\n".join(format_message(m) for m in messages)


def format_chat_header(entity: Any) -> str:
    parts = [display_name(entity)]
    username = getattr(entity, "username", None)
    if username and not parts[0].startswith("@"):
        parts.append(f"@{username}")
    parts.append(f"chat={peer_ref(entity)}")
    parts.append(entity_kind(entity))
    entity_id = getattr(entity, "id", None)
    if entity_id is not None:
        parts.append(f"id={entity_id}")
    return " · ".join(parts)


def format_dialog_line(dialog: Any, include_preview: bool = True) -> str:
    entity = dialog.entity
    flags: list[str] = []
    unread = getattr(dialog, "unread_count", 0) or 0
    if unread:
        flags.append(f"unread {unread}")
    mentions = getattr(dialog, "unread_mentions_count", 0) or 0
    if mentions:
        flags.append(f"mentions {mentions}")
    if getattr(dialog, "pinned", False):
        flags.append("pinned")
    try:
        mute_until = getattr(getattr(dialog.dialog, "notify_settings", None), "mute_until", None)
        if mute_until:
            flags.append("muted")
    except Exception:
        pass
    line = f"- {display_name(entity)} · chat={peer_ref(entity)} · {entity_kind(entity)}"
    if flags:
        line += " · " + ", ".join(flags)
    if include_preview:
        last = getattr(dialog, "message", None)
        if last is not None:
            preview = (getattr(last, "message", None) or describe_media(last) or "").replace("\n", " ").strip()
            if preview:
                if len(preview) > MAX_PREVIEW_CHARS:
                    preview = preview[:MAX_PREVIEW_CHARS].rstrip() + "…"
                who = "me: " if getattr(last, "out", False) else ""
                line += f" · last {fmt_short_date(getattr(last, 'date', None))} {who}{preview}"
    return line


def format_user_line(user: Any) -> str:
    line = f"- {display_name(user)}"
    username = getattr(user, "username", None)
    if username:
        line += f" (@{username})"
    line += f" · id={getattr(user, 'id', '?')}"
    if getattr(user, "bot", False):
        line += " · bot"
    if getattr(user, "deleted", False):
        line += " · deleted"
    return line
