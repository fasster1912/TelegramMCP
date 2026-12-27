"""Unit tests for pure helpers: no network, no Telegram account needed."""

from __future__ import annotations

import unittest
from datetime import datetime
from types import SimpleNamespace

from tg_mcp.core import _as_id_list, parse_bound
from tg_mcp.format import (
    display_name,
    format_dialog_line,
    format_message,
    format_user_line,
    human_size,
    normalize_parse_mode,
    normalize_peer_ref,
    peer_ref,
    split_text,
    truncate_text,
)
from tg_mcp.core import TgError


class NormalizePeerRefTests(unittest.TestCase):
    def test_me_aliases(self):
        for value in ("me", "self", "Saved Messages", "избранное", "Сохранённые"):
            self.assertEqual(normalize_peer_ref(value), ("me", None), value)

    def test_username_forms(self):
        for value in ("@example_user", "https://t.me/example_user", "t.me/example_user/123", "t.me/s/example_user", "http://telegram.me/example_user?x=1"):
            self.assertEqual(normalize_peer_ref(value), ("username", "example_user"), value)
        # A bare word may be a username or a short chat title; resolution tries both.
        self.assertEqual(normalize_peer_ref("example_user"), ("maybe_username", "example_user"))

    def test_numeric_ids_and_private_links(self):
        self.assertEqual(normalize_peer_ref("-1001234567890"), ("id", -1001234567890))
        self.assertEqual(normalize_peer_ref("12345"), ("id", 12345))
        self.assertEqual(normalize_peer_ref("https://t.me/c/123456789/55"), ("id", -100123456789))

    def test_invite_links(self):
        self.assertEqual(normalize_peer_ref("https://t.me/+Example_Invite_123"), ("invite", "Example_Invite_123"))
        self.assertEqual(normalize_peer_ref("t.me/joinchat/XYZ"), ("invite", "XYZ"))

    def test_titles(self):
        self.assertEqual(normalize_peer_ref("Иван Петров"), ("text", "Иван Петров"))
        self.assertEqual(normalize_peer_ref("Работа"), ("text", "Работа"))
        self.assertEqual(normalize_peer_ref("Vasya"), ("maybe_username", "Vasya"))

    def test_empty_is_invalid(self):
        self.assertEqual(normalize_peer_ref("   "), ("invalid", ""))


class TextHelperTests(unittest.TestCase):
    def test_split_text_respects_limit_and_keeps_content(self):
        text = "\n".join(f"Строка номер {i} " + "x" * 30 for i in range(20))
        parts = split_text(text, limit=120)
        self.assertGreater(len(parts), 1)
        for part in parts:
            self.assertLessEqual(len(part), 120)
            self.assertTrue(part)
        strip = lambda s: "".join(s.split())  # noqa: E731
        self.assertEqual(strip("".join(parts)), strip(text))

    def test_split_text_hard_cut_without_spaces(self):
        parts = split_text("a" * 250, limit=100)
        self.assertEqual([len(p) for p in parts], [100, 100, 50])

    def test_split_short_text_is_untouched(self):
        self.assertEqual(split_text("привет", limit=100), ["привет"])

    def test_truncate_marks_hidden_characters(self):
        text = "a" * 50
        result = truncate_text(text, limit=10)
        self.assertTrue(result.startswith("a" * 10))
        self.assertIn("+40 chars truncated", result)

    def test_human_size(self):
        self.assertEqual(human_size(0), "0 B")
        self.assertEqual(human_size(1536), "1.5 KB")
        self.assertEqual(human_size(5 * 1024 * 1024), "5.0 MB")

    def test_parse_mode(self):
        self.assertIsNone(normalize_parse_mode(None))
        self.assertIsNone(normalize_parse_mode("plain"))
        self.assertEqual(normalize_parse_mode("markdown"), "md")
        self.assertEqual(normalize_parse_mode("HTML"), "html")
        with self.assertRaises(ValueError):
            normalize_parse_mode("bbcode")


class IdListTests(unittest.TestCase):
    def test_accepts_int_list_and_hash_string(self):
        self.assertEqual(_as_id_list(5), [5])
        self.assertEqual(_as_id_list([3, 3, 1]), [3, 1])
        self.assertEqual(_as_id_list("#12, #13"), [12, 13])

    def test_rejects_empty(self):
        with self.assertRaises(TgError):
            _as_id_list([])
        with self.assertRaises(TgError):
            _as_id_list(0)


class ParseBoundTests(unittest.TestCase):
    def test_date_only_since_is_start_of_day(self):
        dt = parse_bound("2026-12-22")
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour, dt.minute), (2026, 12, 22, 0, 0))
        self.assertIsNotNone(dt.tzinfo)

    def test_date_only_until_is_end_of_day(self):
        dt = parse_bound("2026-12-22", end_of_day=True)
        self.assertEqual((dt.hour, dt.minute, dt.second), (23, 59, 59))

    def test_zulu_datetime(self):
        dt = parse_bound("2026-12-22T10:00:00Z")
        self.assertEqual(dt.astimezone().timestamp(), datetime.fromisoformat("2026-12-22T10:00:00+00:00").timestamp())

    def test_invalid_value(self):
        with self.assertRaises(TgError):
            parse_bound("not-a-date")

    def test_relative_words(self):
        start = parse_bound("today")
        self.assertEqual((start.hour, start.minute), (0, 0))


class MessageFormattingTests(unittest.TestCase):
    def _message(self, **overrides):
        base = dict(
            id=42,
            date=datetime(2026, 12, 22, 12, 0),
            out=True,
            message="Привет!\nКак дела?",
            media=None,
            reply_to_msg_id=None,
            forward=None,
            reactions=None,
            action=None,
            edit_date=None,
            post=False,
            sender=None,
            sender_id=None,
            views=None,
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    def test_outgoing_message_block(self):
        block = format_message(self._message())
        lines = block.splitlines()
        self.assertTrue(lines[0].startswith("#42 · "))
        self.assertIn(" · me", lines[0])
        self.assertEqual(lines[1:], ["Привет!", "Как дела?"])

    def test_incoming_with_author_reply_and_reactions(self):
        sender = SimpleNamespace(first_name="Иван", last_name="Петров", username="ivan")
        reactions = SimpleNamespace(
            results=[SimpleNamespace(reaction=SimpleNamespace(emoticon="👍"), count=2)]
        )
        msg = self._message(
            out=False, sender=sender, reply_to_msg_id=41, reactions=reactions, edit_date=datetime(2026, 12, 22, 12, 5)
        )
        block = format_message(msg)
        self.assertIn("Иван Петров (@ivan)", block.splitlines()[0])
        self.assertIn("edited", block.splitlines()[0])
        self.assertIn("↳ reply to #41", block)
        self.assertIn("reactions: 👍×2", block)

    def test_long_text_is_truncated(self):
        block = format_message(self._message(message="x" * 3000), max_text=100)
        self.assertIn("chars truncated", block)

    def test_service_message(self):
        action = type("MessageActionPinMessage", (), {})()
        block = format_message(self._message(message="", action=action))
        self.assertIn("[service: pinned a message]", block)

    def test_forwarded_message(self):
        forward = SimpleNamespace(from_name="Канал", from_id=None)
        block = format_message(self._message(forward=forward))
        self.assertIn("↪ forwarded from Канал", block)

    def test_display_name_and_peer_ref(self):
        user = SimpleNamespace(first_name="Анна", last_name="", username="anna", id=7)
        self.assertEqual(display_name(user), "Анна")
        self.assertEqual(peer_ref(user), "@anna")
        anon = SimpleNamespace(first_name="Без", last_name="Юзернейма", username=None, id=8)
        self.assertEqual(peer_ref(anon), "8")

    def test_format_dialog_line(self):
        entity = SimpleNamespace(title="Рабочий чат", username="work", id=99)
        last = SimpleNamespace(message="Последнее сообщение", media=None, out=False, date=datetime(2026, 12, 22, 9, 30))
        dialog = SimpleNamespace(
            entity=entity,
            dialog=SimpleNamespace(notify_settings=None),
            unread_count=3,
            unread_mentions_count=1,
            pinned=True,
            message=last,
        )
        line = format_dialog_line(dialog)
        self.assertIn("Рабочий чат · chat=@work", line)
        self.assertIn("unread 3", line)
        self.assertIn("mentions 1", line)
        self.assertIn("pinned", line)
        self.assertIn("Последнее сообщение", line)

    def test_format_user_line(self):
        user = SimpleNamespace(first_name="Бот", last_name="", username="my_bot", id=5, bot=True, deleted=False)
        self.assertEqual(format_user_line(user), "- Бот (@my_bot) · id=5 · bot")


if __name__ == "__main__":
    unittest.main()
