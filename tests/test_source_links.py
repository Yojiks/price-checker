from app.config import ProductConfig
from app.ingest import ChannelMessage, _build_message_url
from app.normalization import ProductMatcher
from app.parsing import parse_messages


class _Message:
    id = 42
    chat = None


def test_build_message_url_for_public_channel():
    assert _build_message_url("@newmobile72", _Message()) == "https://t.me/newmobile72/42"


def test_parsed_offer_keeps_source_url():
    matcher = ProductMatcher((ProductConfig(canonical="PS5", aliases=("ps5",)),))

    offers = parse_messages(
        [ChannelMessage("@shop", "PS5 — 51 000 ₽", url="https://t.me/shop/7")],
        matcher,
    )

    assert offers[0].source_url == "https://t.me/shop/7"
