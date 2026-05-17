from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from app.config import load_config
from app.env import load_dotenv
from app.logging_setup import setup_logging
from app.pipeline import run_pipeline, run_render_demo
from app.scheduler import run_scheduler


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Telegram price monitoring MVP")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run one full monitoring cycle")
    run_parser.add_argument("--config", default="config.yaml", help="Path to config YAML/JSON")
    run_parser.add_argument("--fixture-messages", help="Read messages from a local fixture instead of Telegram")
    run_parser.add_argument("--skip-send", action="store_true", help="Do not send results to Telegram")
    run_parser.add_argument("--skip-story-post", action="store_true", help="Do not publish generated stories")

    demo_parser = subparsers.add_parser("render-demo", help="Render outputs from fixture/local data")
    demo_parser.add_argument("--config", default="config.yaml", help="Path to config YAML/JSON")

    scheduler_parser = subparsers.add_parser("scheduler", help="Run daily schedule from config")
    scheduler_parser.add_argument("--config", default="config.yaml", help="Path to config YAML/JSON")

    bot_parser = subparsers.add_parser("bot", help="Run admin Telegram bot for config editing")
    bot_parser.add_argument("--config", default="config.yaml", help="Path to config YAML/JSON")

    return parser


def main() -> None:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args()
    config = load_config(Path(args.config))
    setup_logging(config.paths.output_dir / "app.log")

    try:
        if args.command == "run":
            asyncio.run(
                run_pipeline(
                    config,
                    fixture_messages_path=Path(args.fixture_messages) if args.fixture_messages else None,
                    send_results=not args.skip_send,
                    publish_stories=False if args.skip_story_post else None,
                )
            )
            return

        if args.command == "render-demo":
            run_render_demo(config)
            return

        if args.command == "scheduler":
            run_scheduler(config, Path(args.config))
            return

        if args.command == "bot":
            from app.admin_bot import run_admin_bot

            run_admin_bot(Path(args.config))
            return
    except Exception:
        logging.exception("Command failed: %s", args.command)
        raise

    parser.error(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
