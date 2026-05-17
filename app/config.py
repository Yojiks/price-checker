from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProductConfig:
    canonical: str
    aliases: tuple[str, ...]
    exclude_aliases: tuple[str, ...] = ()
    fallback_price: int | None = None


@dataclass(frozen=True)
class TelegramConfig:
    channels: tuple[str, ...]
    owner_chat_id: str | int | None
    session_path: Path
    connection_mode: str
    connection_retries: int
    request_retries: int
    timeout_seconds: int
    lookback_days: int


@dataclass(frozen=True)
class PricingConfig:
    discount_rub: int
    large_change_threshold_rub: int


@dataclass(frozen=True)
class PathsConfig:
    backgrounds_dir: Path
    output_dir: Path
    sqlite_path: Path
    demo_messages_path: Path | None


@dataclass(frozen=True)
class StoryConfig:
    blur: float
    dim: float
    overlay_opacity: int
    font_size: int
    title_font_size: int
    padding: int
    font_path: Path | None
    price_color: tuple[int, int, int, int]
    auto_post_enabled: bool
    auto_post_period_hours: int
    auto_post_privacy: str
    auto_post_caption: str
    auto_post_noforwards: bool
    auto_post_count: int
    auto_post_order: str
    auto_post_delay_seconds: int


@dataclass(frozen=True)
class ScheduleConfig:
    time: str
    timezone: str


@dataclass(frozen=True)
class AppConfig:
    telegram: TelegramConfig
    products: tuple[ProductConfig, ...]
    pricing: PricingConfig
    paths: PathsConfig
    story: StoryConfig
    schedule: ScheduleConfig
    price_template: str


def load_config(path: Path) -> AppConfig:
    raw = _load_mapping(path)
    base_dir = path.resolve().parent

    telegram = raw.get("telegram", {})
    paths = raw.get("paths", {})
    pricing = raw.get("pricing", {})
    story = raw.get("story", {})
    schedule = raw.get("schedule", {})

    products = tuple(
        ProductConfig(
            canonical=str(item["canonical"]),
            aliases=_casefold_tuple(item.get("aliases", [])),
            exclude_aliases=_casefold_tuple(item.get("exclude_aliases", item.get("exclude_words", []))),
            fallback_price=_optional_int(item.get("fallback_price")),
        )
        for item in raw.get("products", [])
    )
    if not products:
        raise ValueError("Config must contain at least one product")

    return AppConfig(
        telegram=TelegramConfig(
            channels=tuple(str(channel) for channel in telegram.get("channels", [])),
            owner_chat_id=telegram.get("owner_chat_id"),
            session_path=_resolve(base_dir, telegram.get("session_path", "sessions/telegram.session")),
            connection_mode=str(telegram.get("connection_mode", "tcp_abridged")),
            connection_retries=int(telegram.get("connection_retries", 5)),
            request_retries=int(telegram.get("request_retries", 3)),
            timeout_seconds=int(telegram.get("timeout_seconds", 30)),
            lookback_days=max(1, int(telegram.get("lookback_days", 1))),
        ),
        products=products,
        pricing=PricingConfig(
            discount_rub=int(pricing.get("discount_rub", 500)),
            large_change_threshold_rub=int(pricing.get("large_change_threshold_rub", 3000)),
        ),
        paths=PathsConfig(
            backgrounds_dir=_resolve(base_dir, paths.get("backgrounds_dir", "backgrounds")),
            output_dir=_resolve(base_dir, paths.get("output_dir", "output")),
            sqlite_path=_resolve(base_dir, paths.get("sqlite_path", "data/prices.sqlite")),
            demo_messages_path=_optional_path(base_dir, paths.get("demo_messages_path")),
        ),
        story=StoryConfig(
            blur=float(story.get("blur", 7)),
            dim=float(story.get("dim", 0.48)),
            overlay_opacity=int(story.get("overlay_opacity", 188)),
            font_size=int(story.get("font_size", 42)),
            title_font_size=int(story.get("title_font_size", 56)),
            padding=int(story.get("padding", 86)),
            font_path=_optional_path(base_dir, story.get("font_path")),
            price_color=_parse_color(story.get("price_color", "#f4d28a")),
            auto_post_enabled=_parse_bool(story.get("auto_post_enabled", False)),
            auto_post_period_hours=_parse_story_period_hours(story.get("auto_post_period_hours", 24)),
            auto_post_privacy=_parse_story_privacy(story.get("auto_post_privacy", "contacts")),
            auto_post_caption=str(story.get("auto_post_caption", "")),
            auto_post_noforwards=_parse_bool(story.get("auto_post_noforwards", True)),
            auto_post_count=_parse_story_post_count(story.get("auto_post_count", 1)),
            auto_post_order=_parse_story_post_order(story.get("auto_post_order", "ordered")),
            auto_post_delay_seconds=_parse_non_negative_int(story.get("auto_post_delay_seconds", 20)),
        ),
        schedule=ScheduleConfig(
            time=str(schedule.get("time", "10:00")),
            timezone=str(schedule.get("timezone", "Europe/Moscow")),
        ),
        price_template=str(raw.get("price_template", "")),
    )


def _load_mapping(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(text)

    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - depends on runtime environment
        raise RuntimeError("PyYAML is required to load YAML config files") from exc

    loaded = yaml.safe_load(text)
    if not isinstance(loaded, dict):
        raise ValueError(f"Config must be a mapping: {path}")
    return loaded


def _resolve(base_dir: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base_dir / path


def _optional_path(base_dir: Path, value: str | Path | None) -> Path | None:
    if value in (None, ""):
        return None
    return _resolve(base_dir, value)


def _optional_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    normalized = str(value).strip().casefold()
    if normalized in {"1", "true", "yes", "y", "on", "да", "вкл", "включено"}:
        return True
    if normalized in {"0", "false", "no", "n", "off", "нет", "выкл", "выключено", ""}:
        return False
    raise ValueError(f"Expected boolean value, got: {value}")


def _parse_story_period_hours(value: object) -> int:
    hours = int(value)
    if hours not in {6, 12, 24, 48}:
        raise ValueError("story.auto_post_period_hours must be one of: 6, 12, 24, 48")
    return hours


def _parse_story_post_count(value: object) -> int:
    count = int(value)
    if count < 1 or count > 3:
        raise ValueError("story.auto_post_count must be between 1 and 3")
    return count


def _parse_story_post_order(value: object) -> str:
    normalized = str(value).strip().casefold().replace("-", "_").replace(" ", "_")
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


def _parse_non_negative_int(value: object) -> int:
    parsed = int(value)
    if parsed < 0:
        raise ValueError("Expected a non-negative integer")
    return parsed


def _parse_story_privacy(value: object) -> str:
    normalized = str(value).strip().casefold().replace("-", "_")
    aliases = {
        "all": "all",
        "public": "all",
        "everyone": "all",
        "все": "all",
        "contacts": "contacts",
        "my_contacts": "contacts",
        "контакты": "contacts",
        "close_friends": "close_friends",
        "closefriends": "close_friends",
        "friends": "close_friends",
        "близкие": "close_friends",
        "nobody": "nobody",
        "none": "nobody",
        "private": "nobody",
        "только_я": "nobody",
    }
    if normalized not in aliases:
        raise ValueError("story.auto_post_privacy must be one of: all, contacts, close_friends, nobody")
    return aliases[normalized]


def _casefold_tuple(values: object) -> tuple[str, ...]:
    if not values:
        return ()
    return tuple(str(value).casefold() for value in values)


def _parse_color(value: object) -> tuple[int, int, int, int]:
    if isinstance(value, str):
        color = value.strip()
        if color.startswith("#"):
            color = color[1:]
        if len(color) not in {6, 8}:
            raise ValueError("Color must be #RRGGBB or #RRGGBBAA")
        channels = tuple(int(color[index:index + 2], 16) for index in range(0, len(color), 2))
        if len(channels) == 3:
            return channels + (255,)
        return channels

    if isinstance(value, (list, tuple)) and len(value) in {3, 4}:
        channels = tuple(int(channel) for channel in value)
        if any(channel < 0 or channel > 255 for channel in channels):
            raise ValueError("Color channel values must be between 0 and 255")
        if len(channels) == 3:
            return channels + (255,)
        return channels

    raise ValueError("Color must be #RRGGBB, #RRGGBBAA, [r, g, b], or [r, g, b, a]")
