from __future__ import annotations

import asyncio
import logging

from app.config import AppConfig
from app.pipeline import run_pipeline


logger = logging.getLogger(__name__)


def run_scheduler(config: AppConfig) -> None:
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.cron import CronTrigger
    except ImportError as exc:  # pragma: no cover - depends on runtime environment
        raise RuntimeError("APScheduler is required for scheduler mode") from exc

    hour, minute = _parse_time(config.schedule.time)
    scheduler = BlockingScheduler(timezone=config.schedule.timezone)
    scheduler.add_job(
        lambda: _run_scheduled_job(config),
        CronTrigger(hour=hour, minute=minute, timezone=config.schedule.timezone),
        id="daily-price-monitoring",
        replace_existing=True,
        max_instances=1,
    )
    print(f"Scheduler started: daily at {config.schedule.time} {config.schedule.timezone}")
    scheduler.start()


def _run_scheduled_job(config: AppConfig) -> None:
    try:
        asyncio.run(run_pipeline(config))
    except Exception:
        logger.exception("Scheduled run failed")
        raise


def _parse_time(value: str) -> tuple[int, int]:
    try:
        hour_text, minute_text = value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except ValueError as exc:
        raise ValueError(f"Invalid schedule.time, expected HH:MM: {value}") from exc
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError(f"Invalid schedule.time, expected HH:MM: {value}")
    return hour, minute
