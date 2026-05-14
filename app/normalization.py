from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import ProductConfig


TOKEN_REPLACEMENTS = {
    "айфон": "iphone",
    "афон": "iphone",
    "про": "pro",
    "макс": "max",
    "аир": "air",
    "эйр": "air",
    "макбук": "macbook",
    "нео": "neo",
    "аирподс": "airpods",
    "эйрподс": "airpods",
    "вуп": "whoop",
    "пс": "ps",
    "пс5": "ps5",
    "плейстейшен": "playstation",
    "эпл": "apple",
    "вотч": "watch",
    "руб": "rub",
    "рублей": "rub",
}


@dataclass(frozen=True)
class AliasEntry:
    canonical: str
    normalized_alias: str


@dataclass(frozen=True)
class ExcludeEntry:
    canonical: str
    normalized_alias: str


class ProductMatcher:
    def __init__(self, products: tuple[ProductConfig, ...]) -> None:
        entries: list[AliasEntry] = []
        excludes: list[ExcludeEntry] = []
        for product in products:
            aliases = set(product.aliases)
            aliases.add(product.canonical)
            for alias in aliases:
                normalized = normalize_text(alias)
                if normalized:
                    entries.append(AliasEntry(product.canonical, normalized))
            for alias in product.exclude_aliases:
                normalized = normalize_text(alias)
                if normalized:
                    excludes.append(ExcludeEntry(product.canonical, normalized))
        self._entries = sorted(entries, key=lambda item: len(item.normalized_alias), reverse=True)
        self._excludes = sorted(excludes, key=lambda item: len(item.normalized_alias), reverse=True)

    def match_all(self, text: str) -> list[str]:
        normalized = normalize_text(text)
        matches: list[str] = []
        for entry in self._entries:
            if (
                _contains_alias(normalized, entry.normalized_alias)
                and not self._is_excluded(entry.canonical, normalized)
                and entry.canonical not in matches
            ):
                matches.append(entry.canonical)
        return matches

    def match_one(self, text: str) -> str | None:
        matches = self.match_all(text)
        return matches[0] if matches else None

    def _is_excluded(self, canonical: str, normalized_text: str) -> bool:
        return any(
            entry.canonical == canonical and _contains_alias(normalized_text, entry.normalized_alias)
            for entry in self._excludes
        )


def normalize_text(text: str) -> str:
    normalized = text.casefold().replace("ё", "е")
    normalized = normalized.replace("₽", " rub ")
    normalized = re.sub(r"(?<=\d)\s*(?:gb|гб|г)\b", " gb", normalized)
    normalized = re.sub(r"(?<=\d)\s*(?:tb|тб)\b", " tb", normalized)
    normalized = re.sub(r"(?<=\d),(?=\d)", ".", normalized)
    normalized = re.sub(r"[^0-9a-zа-я.]+", " ", normalized)
    tokens = [TOKEN_REPLACEMENTS.get(token, token) for token in normalized.split()]
    return " ".join(tokens)


def _contains_alias(normalized_text: str, normalized_alias: str) -> bool:
    pattern = rf"(?<!\S){re.escape(normalized_alias)}(?!\S)"
    return re.search(pattern, normalized_text) is not None
