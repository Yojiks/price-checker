from app.config import ProductConfig
from app.normalization import ProductMatcher
from app.parsing import ParsedOffer
from app.pricing import calculate_prices
from app.template import extract_template_prices, update_price_template


PRODUCTS = (
    ProductConfig("iPhone Pro 256 ГБ", ("Pro 256",), fallback_price=118500),
    ProductConfig("PS5", ("PS5", "PlayStation 5"), fallback_price=54500),
)


def test_calculate_prices_uses_min_competitor_minus_discount_and_warns_large_changes():
    offers = [
        ParsedOffer("iPhone Pro 256 ГБ", 120000, "@a", "Pro 256 — 120 000 ₽"),
        ParsedOffer("iPhone Pro 256 ГБ", 116000, "@b", "Pro 256 — 116 000 ₽"),
    ]

    decisions = calculate_prices(PRODUCTS, offers, {"iPhone Pro 256 ГБ": 120000, "PS5": 54500}, 500, 3000)

    iphone = decisions[0]
    ps5 = decisions[1]
    assert iphone.competitor_min_price == 116000
    assert iphone.final_price == 115500
    assert iphone.large_change is True
    assert ps5.final_price == 54500
    assert ps5.found is False


def test_template_prices_are_extracted_and_updated_only_on_price_lines():
    matcher = ProductMatcher(PRODUCTS)
    template = "📱 iPhone\n* Pro 256 ГБ — 118 500 ₽\n🎮 PS5 — ХХХ ₽\nДля заказа в ЛС: @svyat_001"
    old_prices = extract_template_prices(template, matcher)
    decisions = calculate_prices(PRODUCTS, [], old_prices | {"PS5": 54500}, 500, 3000)

    updated = update_price_template(template, decisions, matcher)

    assert old_prices["iPhone Pro 256 ГБ"] == 118500
    assert "* Pro 256 ГБ — 118 500 ₽" in updated
    assert "🎮 PS5 — 54 500 ₽" in updated
    assert "Для заказа в ЛС: @svyat_001" in updated
