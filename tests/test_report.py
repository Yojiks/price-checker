from app.pricing import ProductDecision
from app.report import build_report


def test_report_is_human_readable_summary():
    report = build_report(
        decisions=[
            ProductDecision(
                product="iPhone Pro Max 512 ГБ",
                old_price=145500,
                competitor_min_price=118890,
                final_price=118390,
                found=True,
                sources=("@shop: 118 890 ₽",),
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

    assert "## Коротко" in report
    assert "Обновлено позиций: 1 из 2" in report
    assert "iPhone Pro Max 512 ГБ: 118 390 ₽" in report
    assert "Проверь руками" in report
    assert "PS5" in report
    assert "competitor=" not in report
