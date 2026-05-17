from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from app.config import AppConfig, load_config
from app.pipeline import run_pipeline


logger = logging.getLogger(__name__)


def run_scheduler(config: AppConfig, config_path: Path | None = None) -> None:
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.cron import CronTrigger
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError as exc:  # pragma: no cover - depends on runtime environment
        raise RuntimeError("APScheduler is required for scheduler mode") from exc

    logging.getLogger("apscheduler.executors.default").setLevel(logging.WARNING)

    active_schedule = {"time": config.schedule.time, "timezone": config.schedule.timezone}
    hour, minute = _parse_time(active_schedule["time"])
    scheduler = BlockingScheduler(timezone=config.schedule.timezone)
    scheduler.add_job(
        lambda: _run_scheduled_job(config, config_path),
        CronTrigger(hour=hour, minute=minute, timezone=active_schedule["timezone"]),
        id="daily-price-monitoring",
        name="daily price monitoring",
        replace_existing=True,
        max_instances=1,
    )
    if config_path is not None:
        scheduler.add_job(
            lambda: _refresh_schedule(scheduler, config_path, active_schedule),
            IntervalTrigger(seconds=30),
            id="config-reload",
            name="reload scheduler config",
            replace_existing=True,
            max_instances=1,
        )
    print(f"Scheduler started: daily at {active_schedule['time']} {active_schedule['timezone']}")
    scheduler.start()


def _run_scheduled_job(config: AppConfig, config_path: Path | None) -> None:
    try:
        run_config = load_config(config_path) if config_path is not None else config
        asyncio.run(run_pipeline(run_config))
    except Exception:
        logger.exception("Scheduled run failed")
        raise


def _refresh_schedule(scheduler: object, config_path: Path, active_schedule: dict[str, str]) -> None:
    try:
        config = load_config(config_path)
        new_time = config.schedule.time
        new_timezone = config.schedule.timezone
        if new_time == active_schedule["time"] and new_timezone == active_schedule["timezone"]:
            return
        hour, minute = _parse_time(new_time)
        from apscheduler.triggers.cron import CronTrigger

        scheduler.reschedule_job(
            "daily-price-monitoring",
            trigger=CronTrigger(hour=hour, minute=minute, timezone=new_timezone),
        )
        active_schedule["time"] = new_time
        active_schedule["timezone"] = new_timezone
        logger.info("Scheduler reloaded: daily at %s %s", new_time, new_timezone)
        print(f"Scheduler reloaded: daily at {new_time} {new_timezone}")
    except Exception:
        logger.exception("Failed to reload scheduler config")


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
