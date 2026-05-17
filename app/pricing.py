from __future__ import annotations

import json
from dataclasses import dataclass

from app.config import ProductConfig
from app.parsing import ParsedOffer


@dataclass(frozen=True)
class PriceSource:
    channel: str
    price: int
    url: str | None = None

    def to_json(self) -> dict[str, object]:
        return {"channel": self.channel, "price": self.price, "url": self.url}


@dataclass(frozen=True)
class ProductDecision:
    product: str
    old_price: int | None
    competitor_min_price: int | None
    final_price: int | None
    found: bool
    sources: tuple[PriceSource, ...]
    large_change: bool

    def sources_json(self) -> str:
        return json.dumps([source.to_json() for source in self.sources], ensure_ascii=False)


def calculate_prices(
    products: tuple[ProductConfig, ...],
    offers: list[ParsedOffer],
    old_prices: dict[str, int],
    discount_rub: int,
    large_change_threshold_rub: int,
) -> list[ProductDecision]:
    by_product: dict[str, list[ParsedOffer]] = {product.canonical: [] for product in products}
    for offer in offers:
        by_product.setdefault(offer.product, []).append(offer)

    decisions: list[ProductDecision] = []
    for product in products:
        product_offers = by_product.get(product.canonical, [])
        old_price = old_prices.get(product.canonical, product.fallback_price)
        if product_offers:
            min_price = min(offer.price for offer in product_offers)
            final_price = max(0, min_price - discount_rub)
            sources = tuple(
                PriceSource(channel=offer.channel, price=offer.price, url=offer.source_url)
                for offer in sorted(product_offers, key=lambda item: item.price)
            )
            large_change = old_price is not None and abs(final_price - old_price) > large_change_threshold_rub
            decisions.append(
                ProductDecision(
                    product=product.canonical,
                    old_price=old_price,
                    competitor_min_price=min_price,
                    final_price=final_price,
                    found=True,
                    sources=sources,
                    large_change=large_change,
                )
            )
        else:
            decisions.append(
                ProductDecision(
                    product=product.canonical,
                    old_price=old_price,
                    competitor_min_price=None,
                    final_price=old_price,
                    found=False,
                    sources=(),
                    large_change=False,
                )
            )
    return decisions


def format_price(price: int | None) -> str:
    if price is None:
        return "не найдена"
    return f"{price:,}".replace(",", " ") + " ₽"
