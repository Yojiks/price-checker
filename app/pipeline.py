from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import AppConfig
from app.delivery import TelegramBotDelivery, send_run_outputs
from app.ingest import ChannelMessage, collect_telegram_messages, read_fixture_messages
from app.normalization import ProductMatcher
from app.parsing import parse_messages
from app.pricing import ProductDecision, calculate_prices
from app.report import build_report
from app.storage import PriceStorage
from app.story import render_stories
from app.story_publish import publish_story_files
from app.template import extract_template_prices, update_price_template


logger = logging.getLogger(__name__)


async def run_pipeline(
    config: AppConfig,
    fixture_messages_path: Path | None = None,
    send_results: bool = True,
    publish_stories: bool | None = None,
) -> None:
    matcher = ProductMatcher(config.products)
    warnings: list[str] = []

    if fixture_messages_path:
        messages = read_fixture_messages(fixture_messages_path)
    else:
        ingest_result = await collect_telegram_messages(config.telegram, config.schedule.timezone)
        messages = ingest_result.messages
        warnings.extend(ingest_result.warnings)

    result = _produce_outputs(config, messages, matcher, warnings)
    should_publish_stories = config.story.auto_post_enabled if publish_stories is None else publish_stories
    if should_publish_stories:
        story_warnings = await publish_story_files(config.telegram, config.story, result.story_paths)
        if story_warnings:
            for warning in story_warnings:
                logger.warning(warning)
            result.report_text = _append_report_section(result.report_text, "⚠️ Автопостинг сторис", story_warnings)
            result.report_path.write_text(result.report_text, encoding="utf-8")

    if send_results:
        delivery = TelegramBotDelivery.from_env(config.telegram.owner_chat_id)
        delivery_warnings = send_run_outputs(delivery, result.price_text, result.report_text, result.story_paths)
        if delivery_warnings:
            for warning in delivery_warnings:
                logger.warning(warning)
            result.report_text = _append_report_section(result.report_text, "⚠️ Ошибка отправки", delivery_warnings)
            result.report_path.write_text(result.report_text, encoding="utf-8")


def run_render_demo(config: AppConfig) -> None:
    matcher = ProductMatcher(config.products)
    messages: list[ChannelMessage] = []
    warnings: list[str] = []
    if config.paths.demo_messages_path and config.paths.demo_messages_path.exists():
        messages = read_fixture_messages(config.paths.demo_messages_path)
    else:
        warnings.append("Demo messages file was not found; rendering stories from existing template prices")
    _produce_outputs(config, messages, matcher, warnings)


class PipelineResult:
    def __init__(self, price_text: str, report_text: str, story_paths: list[Path], report_path: Path) -> None:
        self.price_text = price_text
        self.report_text = report_text
        self.story_paths = story_paths
        self.report_path = report_path


def _produce_outputs(
    config: AppConfig,
    messages: list[ChannelMessage],
    matcher: ProductMatcher,
    warnings: list[str],
) -> PipelineResult:
    output_dir = config.paths.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    stories_dir = output_dir / "stories"
    stories_dir.mkdir(parents=True, exist_ok=True)

    offers = parse_messages(messages, matcher)
    if messages and not offers:
        warnings.append("Messages were collected, but no configured product prices were found")
    if not messages:
        warnings.append("No source messages were available; old prices were kept")
    for warning in warnings:
        logger.warning(warning)

    old_prices = extract_template_prices(config.price_template, matcher)
    for product in config.products:
        if product.canonical not in old_prices and product.fallback_price is not None:
            old_prices[product.canonical] = product.fallback_price

    decisions = calculate_prices(
        products=config.products,
        offers=offers,
        old_prices=old_prices,
        discount_rub=config.pricing.discount_rub,
        large_change_threshold_rub=config.pricing.large_change_threshold_rub,
    )

    price_text = update_price_template(config.price_template, decisions, matcher)
    unmatched_path = _write_unmatched_debug(output_dir, messages, offers)
    if unmatched_path:
        warnings.append(f"Unmatched source samples saved to {unmatched_path.as_posix()}")

    report_text = build_report(
        decisions,
        warnings,
        source_messages_count=len(messages),
        parsed_offers_count=len(offers),
    )

    price_path = output_dir / "price.txt"
    report_path = output_dir / "report.md"
    price_path.write_text(price_text, encoding="utf-8")
    report_path.write_text(report_text, encoding="utf-8")

    story_paths = render_stories(price_text, config.paths.backgrounds_dir, stories_dir, config.story)

    storage = PriceStorage(config.paths.sqlite_path)
    storage.save_run(datetime.now(ZoneInfo(config.schedule.timezone)), decisions)
    logger.info("Run finished: %s offers, %s story files", len(offers), len(story_paths))

    return PipelineResult(price_text, report_text, story_paths, report_path)


def _write_unmatched_debug(output_dir: Path, messages: list[ChannelMessage], offers: list) -> Path | None:
    if not messages or offers:
        return None

    debug_path = output_dir / "unmatched_messages.txt"
    chunks: list[str] = [
        "Messages were collected, but no configured product+price pairs matched.",
        "Use these samples to add aliases or adjust parsing rules.",
        "",
    ]
    for index, message in enumerate(messages[:20], start=1):
        text = _compact_message(message.text)
        chunks.append(f"--- message {index} | channel={message.channel} ---")
        chunks.append(text)
        chunks.append("")
    debug_path.write_text("\n".join(chunks).strip() + "\n", encoding="utf-8")
    return debug_path


def _compact_message(text: str, max_chars: int = 1200) -> str:
    compact = "\n".join(line.rstrip() for line in text.strip().splitlines() if line.strip())
    if len(compact) <= max_chars:
        return compact
    return compact[:max_chars].rstrip() + "\n... [trimmed]"


def _append_report_section(report_text: str, title: str, lines: list[str]) -> str:
    return report_text.rstrip() + f"\n\n{title}\n" + "\n".join(f"- {line}" for line in lines) + "\n"
