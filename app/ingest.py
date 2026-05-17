from __future__ import annotations

import os
import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import TelegramConfig


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChannelMessage:
    channel: str
    text: str
    date: datetime | None = None
    url: str | None = None


@dataclass(frozen=True)
class IngestResult:
    messages: list[ChannelMessage]
    warnings: list[str]


async def collect_telegram_messages(config: TelegramConfig, tz_name: str) -> IngestResult:
    api_id = os.getenv("TG_API_ID")
    api_hash = os.getenv("TG_API_HASH")
    if not api_id or not api_hash:
        return IngestResult([], ["Telegram ingest skipped: TG_API_ID or TG_API_HASH is missing"])
    if not config.channels:
        return IngestResult([], ["Telegram ingest skipped: no channels configured"])

    try:
        from telethon import TelegramClient
    except ImportError as exc:  # pragma: no cover - depends on runtime environment
        return IngestResult([], [f"Telegram ingest skipped: Telethon is not installed ({exc})"])

    tz = ZoneInfo(tz_name)
    now = datetime.now(tz)
    start_date = now.date() - timedelta(days=config.lookback_days - 1)
    start = datetime.combine(start_date, time.min, tzinfo=tz)
    messages: list[ChannelMessage] = []
    warnings: list[str] = []
    config.session_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        async with TelegramClient(
            str(config.session_path),
            int(api_id),
            api_hash,
            connection=_resolve_connection_class(config.connection_mode),
            connection_retries=config.connection_retries,
            request_retries=config.request_retries,
            timeout=config.timeout_seconds,
        ) as client:
            me = await client.get_me()
            if getattr(me, "bot", False):
                return IngestResult(
                    [],
                    [
                        "Telethon is authorized as a bot, but bots cannot read channel history. "
                        "Delete the .session file and log in with your personal Telegram phone number. "
                        "Keep TG_BOT_TOKEN only in .env for sending results via Bot API."
                    ],
                )
            for channel in config.channels:
                try:
                    async for message in client.iter_messages(channel, limit=250):
                        message_date = message.date
                        if message_date is None:
                            continue
                        if message_date.tzinfo is None:
                            message_date = message_date.replace(tzinfo=timezone.utc)
                        local_date = message_date.astimezone(tz)
                        if local_date < start:
                            break
                        text = message.message or ""
                        if text.strip():
                            messages.append(
                                ChannelMessage(
                                    channel=str(channel),
                                    text=text,
                                    date=local_date,
                                    url=_build_message_url(str(channel), message),
                                )
                            )
                except Exception as exc:  # pragma: no cover - network dependent
                    logger.exception("Failed to read channel %s", channel)
                    warnings.append(f"Channel unavailable or unreadable: {channel}: {exc}")
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Telegram connection failed")
        return IngestResult(
            [],
            [
                "Telegram connection failed before reading channels: "
                f"{type(exc).__name__}: {exc}. "
                "If this happens in Docker, try another telegram.connection_mode, VPN, or run once outside Docker."
            ],
        )

    if not messages:
        warnings.append("No Telegram messages were collected for today")
    return IngestResult(messages, warnings)


def _resolve_connection_class(mode: str):
    normalized = mode.strip().casefold().replace("-", "_")
    if normalized in {"tcp_abridged", "abridged"}:
        from telethon.network.connection.tcpabridged import ConnectionTcpAbridged

        return ConnectionTcpAbridged
    if normalized in {"tcp_intermediate", "intermediate"}:
        from telethon.network.connection.tcpintermediate import ConnectionTcpIntermediate

        return ConnectionTcpIntermediate
    if normalized in {"tcp_full", "full"}:
        from telethon.network.connection.tcpfull import ConnectionTcpFull

        return ConnectionTcpFull
    raise ValueError(
        "Unsupported telegram.connection_mode. "
        "Use one of: tcp_abridged, tcp_intermediate, tcp_full"
    )


def _build_message_url(channel: str, message: object) -> str | None:
    message_id = getattr(message, "id", None)
    if message_id is None:
        return None

    username = getattr(getattr(message, "chat", None), "username", None)
    if username:
        return f"https://t.me/{username}/{message_id}"

    normalized = channel.strip()
    if normalized.startswith("@"):
        return f"https://t.me/{normalized[1:]}/{message_id}"

    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if normalized.startswith(prefix):
            path = normalized.removeprefix(prefix).strip("/")
            if not path or path.startswith(("+", "joinchat/")):
                return None
            username = path.split("/", 1)[0]
            return f"https://t.me/{username}/{message_id}"

    return None


def read_fixture_messages(path: Path) -> list[ChannelMessage]:
    if not path.exists():
        raise FileNotFoundError(f"Fixture messages file not found: {path}")

    messages: list[ChannelMessage] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        channel = "fixture"
        text = line
        if "|" in line:
            maybe_channel, maybe_text = line.split("|", 1)
            if maybe_channel.strip():
                channel = maybe_channel.strip()
                text = maybe_text.strip()
        messages.append(ChannelMessage(channel=channel or f"fixture:{line_number}", text=text))
    return messages
