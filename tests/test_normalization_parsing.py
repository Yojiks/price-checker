from app.config import ProductConfig
from app.ingest import ChannelMessage
from app.normalization import ProductMatcher
from app.parsing import extract_prices, parse_messages


PRODUCTS = (
    ProductConfig(
        canonical="iPhone Pro 256 ГБ",
        aliases=("iPhone 17 Pro 256", "17 Pro 256gb", "Pro 256", "айфон про 256"),
    ),
    ProductConfig(
        canonical="iPhone Pro Max 256 ГБ",
        aliases=("iPhone 17 Pro Max 256", "17 Pro Max 256gb", "Pro Max 256", "айфон про макс 256"),
    ),
    ProductConfig(
        canonical="PS5",
        aliases=("PS5", "PlayStation 5"),
        exclude_aliases=("геймпад", "dualsense", "controller"),
    ),
)


def test_aliases_normalize_to_canonical_product():
    matcher = ProductMatcher(PRODUCTS)

    assert matcher.match_one("iPhone 17 Pro 256 — 120 000 ₽") == "iPhone Pro 256 ГБ"
    assert matcher.match_one("17 Pro 256gb 120000 руб") == "iPhone Pro 256 ГБ"
    assert matcher.match_one("Pro 256 / наличка") == "iPhone Pro 256 ГБ"
    assert matcher.match_one("айфон про 256") == "iPhone Pro 256 ГБ"


def test_pro_and_pro_max_are_not_confused():
    matcher = ProductMatcher(PRODUCTS)

    assert matcher.match_one("Pro Max 256 — 130 000 ₽") == "iPhone Pro Max 256 ГБ"


def test_price_extraction_supports_spaces_and_currency_words():
    assert extract_prices("цена 123 000 ₽") == [123000]
    assert extract_prices("цена 123000 руб") == [123000]
    assert extract_prices("17 Pro 256gb") == []


def test_parse_messages_returns_offers_per_line():
    matcher = ProductMatcher(PRODUCTS)
    messages = [
        ChannelMessage("@one", "iPhone 17 Pro 256 — 120 000 ₽\nPro Max 256 — 130 000 ₽"),
        ChannelMessage("@two", "айфон про 256 119000 руб"),
    ]

    offers = parse_messages(messages, matcher)

    assert [(offer.product, offer.price, offer.channel) for offer in offers] == [
        ("iPhone Pro 256 ГБ", 120000, "@one"),
        ("iPhone Pro Max 256 ГБ", 130000, "@one"),
        ("iPhone Pro 256 ГБ", 119000, "@two"),
    ]


def test_product_exclude_aliases_skip_wrong_product_context():
    matcher = ProductMatcher(PRODUCTS)
    messages = [
        ChannelMessage("@one", "геймпад PS5 — 7 000 ₽"),
        ChannelMessage("@one", "PS5 — 51 000 ₽"),
    ]

    offers = parse_messages(messages, matcher)

    assert [(offer.product, offer.price) for offer in offers] == [("PS5", 51000)]
