"""CLI entry point: ``tg-mcp [serve|login|setup|status]``."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import sys
import tempfile
from pathlib import Path

from telethon import TelegramClient, errors

from . import __version__
from .config import ENV_FILE, PROJECT_ROOT, Settings, get_settings
from .core import TelegramService, _login_cmd, _not_configured_message
from .format import display_name


def _console_safe() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


def _account_line(me) -> str:
    username = f"@{me.username}" if getattr(me, "username", None) else "(no username)"
    return f"{display_name(me)} {username} id={me.id}"


async def cmd_login(phone: str | None = None) -> int:
    settings = get_settings()
    if not settings.configured:
        print(_not_configured_message())
        return 1
    if not re.fullmatch(r"[0-9a-fA-F]{32}", settings.api_hash or ""):
        print("Warning: TG_API_HASH does not look like a Telegram api_hash (usually 32 hex characters).")

    settings.session_path.parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(
        str(settings.session_path),
        settings.api_id,
        settings.api_hash,
        flood_sleep_threshold=60,
        connection_retries=3,
        timeout=20,
    )
    print(f"Connecting to Telegram (session: {settings.session_path}) ...")
    await client.connect()
    try:
        if await client.is_user_authorized():
            me = await client.get_me()
            print(f"Already logged in as {_account_line(me)}")
            return 0

        number = (phone or settings.phone or "").strip()
        if not number:
            number = input("Phone number in international format: ").strip()
        if not number:
            print("Phone number is required.")
            return 1

        try:
            sent = await client.send_code_request(number)
        except errors.FloodWaitError as exc:
            print(f"Telegram rate limit: try again in {exc.seconds} seconds.")
            return 1
        except errors.ApiIdInvalidError:
            print("Telegram rejected TG_API_ID / TG_API_HASH. Check them at https://my.telegram.org/apps.")
            return 1
        print("Telegram sent a login code (in the app, or via SMS if no other session is active).")

        for attempt in range(1, 4):
            code = getpass.getpass("Login code (hidden): ").strip().replace(" ", "").replace("-", "")
            try:
                await client.sign_in(phone=number, code=code, phone_code_hash=sent.phone_code_hash)
                break
            except errors.SessionPasswordNeededError:
                password = getpass.getpass("Two-step verification password: ")
                try:
                    await client.sign_in(password=password)
                except errors.PasswordHashInvalidError:
                    print("Wrong two-step verification password.")
                    return 1
                break
            except errors.PhoneCodeInvalidError:
                print(f"Invalid code (attempt {attempt}/3).")
                continue
            except errors.PhoneCodeExpiredError:
                print("The login code expired. Run the login command again.")
                return 1
            except errors.PhoneCodeEmptyError:
                print("Code is empty.")
                continue
            except errors.FloodWaitError as exc:
                print(f"Telegram rate limit: try again in {exc.seconds} seconds.")
                return 1
        else:
            print("Too many invalid codes. Run the login command again.")
            return 1

        me = await client.get_me()
        if me is None:
            print("Login did not complete. Run the login command again.")
            return 1
        print(f"Logged in as {_account_line(me)}")
        print(f"Session saved to {settings.session_path}")
        print("The MCP server can now be used from Codex / OpenCode / any MCP client.")
        return 0
    finally:
        await client.disconnect()


def _upsert_env_file(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                if key in seen:
                    continue
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)
    for key, value in updates.items():
        if key not in seen:
            out.append(f"{key}={value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write through a private, same-directory temporary file, then replace atomically.
    fd, temp_name = tempfile.mkstemp(prefix=".tg-mcp-env-", dir=path.parent, text=True)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write("\n".join(out).rstrip() + "\n")
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


async def cmd_setup() -> int:
    existing = get_settings()
    print("Telegram MCP setup")
    print("Create an application at https://my.telegram.org/apps (API development tools) to get api_id and api_hash.")
    default_id = str(existing.api_id) if existing.api_id else ""
    default_hash = existing.api_hash or ""

    raw_id = input(f"TG_API_ID{(' [' + default_id + ']') if default_id else ''}: ").strip() or default_id
    if not re.fullmatch(r"\d{3,}", raw_id):
        print("api_id must be a number (it is shown next to api_hash on my.telegram.org).")
        return 1
    raw_hash = getpass.getpass(f"TG_API_HASH{(' [keep existing]') if default_hash else ''}: ").strip() or default_hash
    if not raw_hash:
        print("api_hash is required.")
        return 1

    _upsert_env_file(ENV_FILE, {"TG_API_ID": raw_id, "TG_API_HASH": raw_hash})
    print(f"Saved credentials to {ENV_FILE}")

    # Make the freshly written values visible to the login step.
    os.environ["TG_API_ID"] = raw_id
    os.environ["TG_API_HASH"] = raw_hash
    return await cmd_login()


async def cmd_status() -> int:
    service = TelegramService(get_settings())
    try:
        print(await service.status())
    finally:
        await service.close()
    return 0


def cmd_serve() -> int:
    import logging

    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="tg-mcp: %(levelname)s %(name)s: %(message)s")
    logging.getLogger("telethon").setLevel(logging.WARNING)
    from .server import create_server

    server = create_server()
    server.run(transport="stdio")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tg-mcp",
        description="Telegram user-account MCP server (Telethon) for Codex, OpenCode and other MCP clients.",
    )
    parser.add_argument("--version", action="version", version=f"tg-mcp {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("serve", help="Run the MCP server over stdio (default when no command is given).")

    login = sub.add_parser("login", help="Log in to Telegram interactively and save the session file.")
    login.add_argument("--phone", help="Phone number in international format (otherwise asked interactively or taken from TG_PHONE).")

    sub.add_parser("setup", help="Ask for TG_API_ID / TG_API_HASH, write .env and log in.")
    sub.add_parser("status", help="Show configuration, session and login state.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "serve"

    if command == "serve":
        return cmd_serve()

    _console_safe()
    try:
        if command == "login":
            return asyncio.run(cmd_login(phone=args.phone))
        if command == "setup":
            return asyncio.run(cmd_setup())
        if command == "status":
            return asyncio.run(cmd_status())
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130
    except Exception as exc:  # noqa: BLE001 - friendly CLI failure
        from .core import friendly_error

        print(f"Error: {friendly_error(exc)}")
        return 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
