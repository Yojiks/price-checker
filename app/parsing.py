from __future__ import annotations

import re
from dataclasses import dataclass

from app.ingest import ChannelMessage
from app.normalization import ProductMatcher


CURRENCY_PRICE_RE = re.compile(
    r"(?<!\d)(\d{5,7}|\d{1,3}(?:[\s.,]\d{3})+)\s*(?:₽|руб\.?|rub|р\.?)",
    re.IGNORECASE,
)
BARE_CONTIGUOUS_PRICE_RE = re.compile(r"(?<!\d)(\d{5,7})(?!\d)")
BARE_SPACED_PRICE_RE = re.compile(r"(?=(?<!\d)(\d{1,3}(?:[\s.,]\d{3})+)(?!\d))")


@dataclass(frozen=True)
class ParsedOffer:
    product: str
    price: int
    channel: str
    raw_text: str
    source_url: str | None = None


def extract_prices(text: str, min_price: int = 5000, max_price: int = 2_000_000) -> list[int]:
    currency_prices = [
        _to_price(match.group(1))
        for match in CURRENCY_PRICE_RE.finditer(text)
    ]
    currency_prices = [price for price in currency_prices if min_price <= price <= max_price]
    if currency_prices:
        return currency_prices

    contiguous_prices = [
        _to_price(match.group(1))
        for match in BARE_CONTIGUOUS_PRICE_RE.finditer(text)
    ]
    contiguous_prices = [price for price in contiguous_prices if min_price <= price <= max_price]
    if contiguous_prices:
        return contiguous_prices

    spaced_candidates: list[tuple[int, int, int]] = []
    for match in BARE_SPACED_PRICE_RE.finditer(text):
        raw = match.group(1)
        start = match.start(1)
        end = start + len(raw)
        value = _to_price(raw)
        if min_price <= value <= max_price:
            spaced_candidates.append((start, end, value))

    prices: list[int] = []
    for start, end, value in spaced_candidates:
        is_nested = any(other_start <= start and end <= other_end and (other_start, other_end) != (start, end)
                        for other_start, other_end, _ in spaced_candidates)
        if not is_nested:
            prices.append(value)
    return prices


def _to_price(raw: str) -> int:
    return int(re.sub(r"\D", "", raw))


def parse_messages(messages: list[ChannelMessage], matcher: ProductMatcher) -> list[ParsedOffer]:
    offers: list[ParsedOffer] = []
    for message in messages:
        offers.extend(_parse_message(message, matcher))
    return offers


def _parse_message(message: ChannelMessage, matcher: ProductMatcher) -> list[ParsedOffer]:
    offers: list[ParsedOffer] = []
    for raw_line in message.text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        products = matcher.match_all(line)
        prices = extract_prices(line)
        if not products or not prices:
            continue
        price = prices[0]
        for product in products:
            offers.append(
                ParsedOffer(
                    product=product,
                    price=price,
                    channel=message.channel,
                    raw_text=line,
                    source_url=message.url,
                )
            )

    if offers:
        return offers

    products = matcher.match_all(message.text)
    prices = extract_prices(message.text)
    if len(products) == 1 and prices:
        return [
            ParsedOffer(
                product=products[0],
                price=prices[0],
                channel=message.channel,
                raw_text=message.text.strip(),
                source_url=message.url,
            )
        ]
    return []
