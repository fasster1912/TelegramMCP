"""Local CLI. Authentication is intentionally separate from MCP stdio."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import re
import sqlite3
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from telethon import TelegramClient, errors

from . import __version__
from .config import env_file, get_settings
from .core import TelegramService, _not_configured_message


def _console_safe() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()


class LoginInputError(ValueError):
    """Safe, actionable message without secret values."""


def _existing_session(raw: str) -> Path:
    """Explicit, local Telethon file only. Inspect schema, never an auth key."""
    try:
        path = Path(raw).expanduser().resolve(strict=True)
    except OSError:
        raise LoginInputError("The chosen session file does not exist or is inaccessible.") from None
    if path.suffix != ".session" or not path.is_file():
        raise LoginInputError("Choose an existing Telethon SQLite .session file.")
    # Do not let SQLite create a new database or silently initialize an unrelated file.
    try:
        from contextlib import closing
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            cols = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"dc_id", "server_address", "port", "auth_key"} <= cols or "version" not in tables:
            raise LoginInputError("Not a compatible Telethon SQLite session.")
    except sqlite3.Error:
        raise LoginInputError("Cannot open a compatible Telethon session. Close its other client first.") from None
    if "\r" in str(path) or "\n" in str(path):
        raise LoginInputError("Choose a path without line breaks.")
    return path


def _upsert_env_file(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip().removeprefix("export ").strip()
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
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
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


def _collect_credentials(settings, reconfigure: bool = False):
    if settings.configured and not reconfigure:
        return settings, {}
    if not _interactive():
        print(_not_configured_message())
        return settings, {}
    print("Enter the API ID and hash you already use with your Telegram application. Telethon requires both; an existing session file alone is not enough.")
    raw_id = input("API ID (Enter to keep existing value): " if settings.api_id else "API ID: ").strip() or str(settings.api_id or "")
    raw_hash = getpass.getpass("API hash (hidden; Enter to keep existing): " if settings.api_hash else "API hash (hidden): ").strip() or (settings.api_hash or "")
    if not raw_id.isascii() or not raw_id.isdecimal() or not 1 <= int(raw_id) <= 2147483647:
        raise LoginInputError("API ID must be a positive numeric application ID.")
    if not re.fullmatch(r"[a-fA-F0-9]{32}", raw_hash):
        raise LoginInputError("API hash must contain 32 hexadecimal characters.")
    if ("TG_API_ID" in os.environ and os.environ["TG_API_ID"].strip() != raw_id or
            "TG_API_HASH" in os.environ and os.environ["TG_API_HASH"].strip() != raw_hash):
        raise LoginInputError("Remove conflicting TG_API_ID / TG_API_HASH overrides before saving.")
    return replace(settings, api_id=int(raw_id), api_hash=raw_hash), {
        "TG_API_ID": raw_id, "TG_API_HASH": raw_hash,
    }


async def _two_factor(client) -> bool:
    password = getpass.getpass("Two-step verification password: ")
    try:
        await client.sign_in(password=password)
        return True
    except errors.PasswordHashInvalidError:
        print("Wrong two-step verification password. Run login again.")
        return False


async def _login_qr(client) -> bool:
    # Render locally; token URL is never printed as text, sent to a QR service,
    # written to disk or returned over MCP. This function requires a real terminal.
    import segno
    print("Open Telegram on your phone: Settings > Devices > Link Desktop Device.")
    print("Scan only this terminal's code. Do not share or record the QR.")
    for attempt in range(3):
        wait = None
        try:
            qr = await client.qr_login()
            # Telethon requires the event waiter to be registered BEFORE scanning.
            wait = asyncio.create_task(qr.wait())
            await asyncio.sleep(0)
            code = segno.make_qr(qr.url, error="m")
            code.terminal(out=sys.stdout, compact=True, border=4)
            sys.stdout.flush()
            await wait
            return True
        except errors.SessionPasswordNeededError:
            return await _two_factor(client)
        except (asyncio.TimeoutError, errors.AuthTokenExpiredError):
            if attempt < 2:
                print("QR expired. Scan the new code.")
            else:
                print("QR login timed out. Run login --qr again or use login for the phone-code flow.")
        finally:
            if wait is not None:
                if not wait.done():
                    wait.cancel()
                await asyncio.gather(wait, return_exceptions=True)
    return False


async def _login_phone(client, number: str) -> bool:
    if not number:
        number = input("Phone number in international format: ").strip()
    if not number:
        print("Phone number is required.")
        return False
    sent = await client.send_code_request(number)
    print("Telegram sent a login code. Check the delivery channel shown by Telegram.")
    for attempt in range(1, 4):
        code = getpass.getpass("Login code (hidden): ").strip().replace(" ", "").replace("-", "")
        try:
            await client.sign_in(phone=number, code=code, phone_code_hash=sent.phone_code_hash)
            return True
        except errors.SessionPasswordNeededError:
            return await _two_factor(client)
        except (errors.PhoneCodeInvalidError, errors.PhoneCodeEmptyError):
            print(f"Invalid or empty code (attempt {attempt}/3).")
        except errors.PhoneCodeExpiredError:
            print("The login code expired. Run login again.")
            return False
    print("Too many invalid codes. Run login again.")
    return False


async def cmd_login(phone: str | None = None, qr: bool = False, session: str | None = None, reconfigure: bool = False) -> int:
    if not _interactive():
        print("Login requires a local interactive terminal. Do not use an MCP chat or a redirected command.")
        return 1
    settings = get_settings()
    updates: dict[str, str] = {}
    if session is not None:
        selected = _existing_session(session)
        if os.environ.get("TG_SESSION") and settings.session_path.resolve() != selected:
            print("Remove the conflicting TG_SESSION environment override before binding this file.")
            return 1
        settings = replace(settings, session_path=selected)
        updates["TG_SESSION"] = str(selected)
        print("Using your selected Telethon session in place. Close its other client first.")
    settings, credentials = _collect_credentials(settings, reconfigure)
    updates.update(credentials)
    if not settings.configured:
        print(_not_configured_message())
        return 1
    if not re.fullmatch(r"[0-9a-fA-F]{32}", settings.api_hash or ""):
        print("TG_API_HASH must contain 32 hexadecimal characters. Check your local settings.")
        return 1
    if qr:
        try:
            import segno  # noqa: F401
        except ImportError:
            print("QR renderer missing; reinstall the package, or run login for the phone-code flow.")
            return 1

    settings.session_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    client = TelegramClient(
        str(settings.session_path),
        settings.api_id,
        settings.api_hash,
        flood_sleep_threshold=0,
        connection_retries=3,
        timeout=20,
    )
    print("Connecting to Telegram ...")
    try:
        await client.connect()
        already = await client.is_user_authorized()
        if not already:
            if session is not None:
                print("That session is not authorized. No new code requested or profile saved. Use login --qr for a new session.")
                return 1
            if not (await _login_qr(client) if qr else await _login_phone(client, (phone or settings.phone or "").strip())):
                return 1
        me = await client.get_me()
        if me is None:
            print("Login did not complete. Run login again.")
            return 1
        if updates:
            _upsert_env_file(env_file(), updates)
        print("Already signed in." if already else "Signed in.")
        print("Access: read/write (previously enabled)" if settings.enable_writes else "Access: read-only")
        print("Local profile ready. Connect your MCP client using the README command.")
        return 0
    except errors.FloodWaitError as exc:
        print(f"Telegram rate limit: try again in {exc.seconds} seconds.")
        return 1
    except errors.ApiIdInvalidError:
        print("Telegram rejected the API credentials. Use the valid API ID and hash belonging to your application.")
        return 1
    except sqlite3.OperationalError:
        print("Session database is unavailable or locked. Close the other process using it.")
        return 1
    finally:
        await client.disconnect()


async def cmd_setup() -> int:
    """Legacy credential reset; login handles ordinary first-time setup."""
    return await cmd_login(reconfigure=True)


async def cmd_status() -> int:
    service = TelegramService(get_settings())
    try:
        print(await service.status())
    finally:
        await service.close()
    return 0


def cmd_serve() -> int:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="tg-mcp: %(levelname)s %(name)s: %(message)s")
    logging.getLogger("telethon").setLevel(logging.WARNING)
    from .server import create_server
    create_server().run(transport="stdio")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tg-mcp", description="Unofficial Telegram user-account MCP server.")
    parser.add_argument("--version", action="version", version=f"tg-mcp {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="Run the MCP server over stdio (default).")
    login = sub.add_parser("login", help="Connect your own account in a local terminal.")
    method = login.add_mutually_exclusive_group()
    method.add_argument("--qr", action="store_true", help="Scan with your existing Telegram app.")
    method.add_argument("--session", metavar="PATH", help="Bind an existing, authorized Telethon SQLite .session file in place.")
    method.add_argument("--phone", help="Phone number (otherwise asked interactively or taken from TG_PHONE).")
    sub.add_parser("setup", help="Re-enter application credentials, then use phone-code login (legacy).")
    sub.add_parser("status", help="Show configuration and login state.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "serve"
    if command == "serve":
        return cmd_serve()
    _console_safe()
    try:
        if command in ("login", "setup"):
            # Avoid any third-party debug output containing short-lived login data.
            logging.getLogger("telethon").setLevel(logging.CRITICAL)
            if command == "setup":
                return asyncio.run(cmd_setup())
            return asyncio.run(cmd_login(phone=args.phone, qr=args.qr, session=args.session))
        if command == "status":
            return asyncio.run(cmd_status())
    except LoginInputError as exc:
        print(str(exc))
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130
    except Exception as exc:  # noqa: BLE001 - never echo login RPC response/token/path
        if command in ("login", "setup"):
            print(f"Login failed ({type(exc).__name__}). Check the selected file, credentials, or network; run login to use the phone-code flow.")
        else:
            from .core import friendly_error
            print(f"Error: {friendly_error(exc)}")
        return 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
