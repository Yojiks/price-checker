from app.pricing import PriceSource, ProductDecision
from app.report import build_report


def test_report_is_human_readable_summary_with_post_link():
    report = build_report(
        decisions=[
            ProductDecision(
                product="iPhone Pro Max 512 ГБ",
                old_price=145500,
                competitor_min_price=118890,
                final_price=118390,
                found=True,
                sources=(PriceSource("@shop", 118890, "https://t.me/shop/123"),),
                large_change=True,
            ),
            ProductDecision(
                product="PS5",
                old_price=54500,
                competitor_min_price=None,
                final_price=54500,
                found=False,
                sources=(),
                large_change=False,
            ),
        ],
        warnings=[],
        source_messages_count=26,
        parsed_offers_count=3,
    )

    assert "📌 Коротко" in report
    assert "Обновлено позиций: 1 из 2" in report
    assert "- ⚠️ iPhone Pro Max 512 ГБ: 118 390 ₽ (-27 110 ₽)" in report
    assert "Источник: [@shop](https://t.me/shop/123) — 118 890 ₽" in report
    assert "крупное изменение" not in report
    assert "🔎 Не нашел цену" in report
    assert "PS5" in report
    assert "##" not in report
    assert "Технически" not in report
    assert "Проверь руками" not in report
    assert "конкурент:" not in report
    assert "competitor=" not in report
