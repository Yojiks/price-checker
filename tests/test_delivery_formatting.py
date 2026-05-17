from urllib.parse import parse_qs

from app.delivery import TelegramBotDelivery, _html_escape_with_markdown_links, send_run_outputs


def test_report_markdown_links_are_sent_as_telegram_html_links():
    html = _html_escape_with_markdown_links("Источник: [@shop](https://t.me/shop/42) — 118 000 ₽")

    assert '<a href="https://t.me/shop/42">@shop</a>' in html
    assert "— 118 000 ₽" in html


def test_send_text_disables_link_preview():
    delivery = _FakeDelivery()

    delivery.send_text('Источник: <a href="https://t.me/shop/42">@shop</a>')
    payload = parse_qs(delivery.requests[0][1].decode("utf-8"))

    assert payload["disable_web_page_preview"] == ["true"]


def test_report_is_sent_without_duplicate_title():
    delivery = _FakeDelivery()

    send_run_outputs(delivery, "price", "💰 Отчет по ценам\n\ntext", [])

    assert delivery.texts[1].startswith("💰 Отчет по ценам")
    assert "<b>Отчет по ценам</b>" not in delivery.texts[1]


class _FakeDelivery(TelegramBotDelivery):
    def __init__(self):
        super().__init__(token="token", chat_id=123)
        self.requests = []
        self.texts = []

    def _request(self, method, data, content_type):
        self.requests.append((method, data, content_type))
        parsed = parse_qs(data.decode("utf-8"))
        if "text" in parsed:
            self.texts.append(parsed["text"][0])
        return {"ok": True}

    def _multipart_request(self, method, fields, file_field, path):
        return {"ok": True}
