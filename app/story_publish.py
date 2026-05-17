from __future__ import annotations

import asyncio
import logging
import os
import random
import secrets
from pathlib import Path

from app.config import StoryConfig, TelegramConfig
from app.ingest import _resolve_connection_class


logger = logging.getLogger(__name__)


async def publish_story_files(
    telegram: TelegramConfig,
    story: StoryConfig,
    story_paths: list[Path],
) -> list[str]:
    if not story.auto_post_enabled:
        return []
    if not story_paths:
        return ["автопостинг сторис пропущен: файлы сторис не были созданы"]
    selected_story_paths = _select_story_paths(story_paths, story.auto_post_order, story.auto_post_count)
    if not selected_story_paths:
        return ["автопостинг сторис пропущен: выбранная сторис не была создана"]

    api_id = os.getenv("TG_API_ID")
    api_hash = os.getenv("TG_API_HASH")
    if not api_id or not api_hash:
        return ["автопостинг сторис пропущен: не заполнены TG_API_ID или TG_API_HASH"]

    try:
        from telethon import TelegramClient, functions, types
        from telethon.errors import FloodWaitError
    except ImportError as exc:  # pragma: no cover - depends on runtime environment
        return [f"автопостинг сторис пропущен: Telethon не установлен ({exc})"]

    warnings: list[str] = []
    telegram.session_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        async with TelegramClient(
            str(telegram.session_path),
            int(api_id),
            api_hash,
            connection=_resolve_connection_class(telegram.connection_mode),
            connection_retries=telegram.connection_retries,
            request_retries=telegram.request_retries,
            timeout=telegram.timeout_seconds,
        ) as client:
            me = await client.get_me()
            if getattr(me, "bot", False):
                return [
                    "автопостинг сторис пропущен: Telethon-сессия авторизована как бот. "
                    "Нужно войти через личный Telegram-аккаунт."
                ]

            for index, story_path in enumerate(selected_story_paths):
                if not story_path.exists():
                    warnings.append(f"автопостинг сторис пропущен: файл не найден {story_path}")
                    continue

                if index > 0 and story.auto_post_delay_seconds:
                    logger.info(
                        "Waiting %s seconds before publishing next Telegram story",
                        story.auto_post_delay_seconds,
                    )
                    await asyncio.sleep(story.auto_post_delay_seconds)

                try:
                    await _send_story_file(client, functions, types, story, story_path)
                except FloodWaitError as exc:
                    wait_seconds = max(1, int(getattr(exc, "seconds", 0) or 0))
                    logger.warning("Telegram asked to wait %s seconds before publishing story", wait_seconds)
                    await asyncio.sleep(wait_seconds + 1)
                    try:
                        await _send_story_file(client, functions, types, story, story_path)
                    except Exception as retry_exc:
                        if _is_stories_too_much(retry_exc):
                            warning = (
                                "автопостинг сторис остановлен: Telegram не дал опубликовать еще одну сторис. "
                                "Для аккаунта без Premium поставь story.auto_post_count: 1."
                            )
                            logger.warning(warning)
                            warnings.append(warning)
                            break
                        raise
                except Exception as exc:
                    if _is_stories_too_much(exc):
                        warning = (
                            "автопостинг сторис остановлен: Telegram не дал опубликовать еще одну сторис. "
                            "Для аккаунта без Premium поставь story.auto_post_count: 1."
                        )
                        logger.warning(warning)
                        warnings.append(warning)
                        break
                    raise

                logger.info("Published Telegram story: %s", story_path)
    except Exception as exc:  # pragma: no cover - network dependent
        logger.exception("Telegram story auto-post failed")
        warnings.append(f"автопостинг сторис не удался: {type(exc).__name__}: {exc}")

    return warnings


def _select_story_paths(story_paths: list[Path], order: str, count: int) -> list[Path]:
    paths = list(story_paths)
    if not paths:
        return []

    normalized = _normalize_story_order(order)
    if normalized in {"1", "2", "3"}:
        index = int(normalized) - 1
        return [paths[index]] if index < len(paths) else []

    limited_count = max(1, min(int(count), len(paths)))
    if normalized == "random":
        shuffled = paths.copy()
        random.shuffle(shuffled)
        return shuffled[:limited_count]
    return paths[:limited_count]


def _normalize_story_order(order: str) -> str:
    normalized = str(order).strip().casefold().replace("-", "_").replace(" ", "_")
    aliases = {
        "1": "1",
        "story_1": "1",
        "story1": "1",
        "первая": "1",
        "первую": "1",
        "2": "2",
        "story_2": "2",
        "story2": "2",
        "вторая": "2",
        "вторую": "2",
        "3": "3",
        "story_3": "3",
        "story3": "3",
        "третья": "3",
        "третью": "3",
        "ordered": "ordered",
        "order": "ordered",
        "in_order": "ordered",
        "sequence": "ordered",
        "sequential": "ordered",
        "по_порядку": "ordered",
        "последовательно": "ordered",
        "random": "random",
        "rand": "random",
        "shuffle": "random",
        "рандомно": "random",
        "случайно": "random",
    }
    if normalized not in aliases:
        raise ValueError("story.auto_post_order must be one of: 1, 2, 3, ordered, random")
    return aliases[normalized]


def _is_stories_too_much(exc: Exception) -> bool:
    return "STORIES_TOO_MUCH" in str(exc)


async def _send_story_file(
    client: object,
    functions_module: object,
    types_module: object,
    story: StoryConfig,
    story_path: Path,
) -> None:
    uploaded = await client.upload_file(story_path)
    media = types_module.InputMediaUploadedPhoto(uploaded)
    await client(
        functions_module.stories.SendStoryRequest(
            peer=types_module.InputPeerSelf(),
            media=media,
            privacy_rules=_privacy_rules(story.auto_post_privacy, types_module),
            caption=story.auto_post_caption or None,
            noforwards=story.auto_post_noforwards,
            period=story.auto_post_period_hours * 60 * 60,
            random_id=secrets.randbits(63),
        )
    )


def _privacy_rules(mode: str, types_module: object) -> list[object]:
    normalized = mode.strip().casefold().replace("-", "_")
    if normalized in {"all", "public", "everyone", "все"}:
        return [types_module.InputPrivacyValueAllowAll()]
    if normalized in {"contacts", "my_contacts", "контакты"}:
        return [types_module.InputPrivacyValueAllowContacts()]
    if normalized in {"close_friends", "closefriends", "friends", "близкие"}:
        return [types_module.InputPrivacyValueAllowCloseFriends()]
    if normalized in {"none", "nobody", "private", "только_я"}:
        return [types_module.InputPrivacyValueDisallowAll()]
    raise ValueError("story.auto_post_privacy must be one of: all, contacts, close_friends, nobody")
