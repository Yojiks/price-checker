from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from app.pricing import ProductDecision


class PriceStorage:
    def __init__(self, path: Path) -> None:
        self.path = path

    def save_run(self, run_at: datetime, decisions: list[ProductDecision]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_at TEXT NOT NULL,
                    product TEXT NOT NULL,
                    old_price INTEGER,
                    competitor_min_price INTEGER,
                    final_price INTEGER,
                    found INTEGER NOT NULL,
                    sources_json TEXT NOT NULL,
                    large_change INTEGER NOT NULL
                )
                """
            )
            connection.executemany(
                """
                INSERT INTO price_history (
                    run_at, product, old_price, competitor_min_price, final_price,
                    found, sources_json, large_change
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_at.isoformat(),
                        decision.product,
                        decision.old_price,
                        decision.competitor_min_price,
                        decision.final_price,
                        int(decision.found),
                        decision.sources_json(),
                        int(decision.large_change),
                    )
                    for decision in decisions
                ],
            )
