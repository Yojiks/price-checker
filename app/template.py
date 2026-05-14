from __future__ import annotations

import re

from app.normalization import ProductMatcher
from app.pricing import ProductDecision, format_price


PRICE_OR_PLACEHOLDER_RE = re.compile(
    r"([—-]\s*)(?:\d[\d\s.,]*|[XxХх]{2,})\s*(?:₽|руб\.?)",
    re.IGNORECASE,
)


def extract_template_prices(template: str, matcher: ProductMatcher) -> dict[str, int]:
    prices: dict[str, int] = {}
    for line in template.splitlines():
        product = matcher.match_one(line)
        if not product:
            continue
        match = PRICE_OR_PLACEHOLDER_RE.search(line)
        if not match:
            continue
        digits = re.sub(r"\D", "", match.group(0))
        if digits:
            prices[product] = int(digits)
    return prices


def update_price_template(
    template: str,
    decisions: list[ProductDecision],
    matcher: ProductMatcher,
) -> str:
    decision_by_product = {decision.product: decision for decision in decisions}
    updated_lines: list[str] = []
    for line in template.splitlines():
        product = matcher.match_one(line)
        decision = decision_by_product.get(product) if product else None
        if decision and decision.final_price is not None and PRICE_OR_PLACEHOLDER_RE.search(line):
            replacement = rf"\g<1>{format_price(decision.final_price)}"
            updated_lines.append(PRICE_OR_PLACEHOLDER_RE.sub(replacement, line, count=1))
        else:
            updated_lines.append(line)
    return "\n".join(updated_lines).strip() + "\n"
