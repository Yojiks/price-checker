from __future__ import annotations

import yaml

from app.admin_bot import AdminConfigBot, ConfigStore, _main_keyboard, _pricing_keyboard, _story_keyboard, _telegram_keyboard


def test_config_store_updates_product_price_and_template(tmp_path):
    config_path = _write_config(tmp_path)
    store = ConfigStore(config_path)

    message = store.set_product_price(0, "118 500")
    raw = _load(config_path)

    assert "118 500" in message
    assert raw["products"][0]["fallback_price"] == 118500
    assert "* Pro 256 ГБ — 118 500 ₽" in raw["price_template"]


def test_config_store_adds_aliases_in_lowercase(tmp_path):
    config_path = _write_config(tmp_path)
    store = ConfigStore(config_path)

    store.add_product_alias(0, "Айфон Pro 256")
    store.add_product_exclude_alias(1, "DualSense")
    raw = _load(config_path)

    assert "айфон pro 256" in raw["products"][0]["aliases"]
    assert "dualsense" in raw["products"][1]["exclude_aliases"]


def test_config_store_updates_bot_editable_settings(tmp_path):
    config_path = _write_config(tmp_path)
    store = ConfigStore(config_path)

    store.set_pricing_value("discount_rub", "700")
    store.set_pricing_value("large_change_threshold_rub", "4500")
    store.set_telegram_value("lookback_days", "5")
    store.add_channel("new_shop")
    store.set_story_value("price_color", "244,210,138")
    store.set_story_value("dim", "0,42")
    store.set_story_value("auto_post_enabled", "да")
    store.set_story_value("auto_post_period_hours", "24")
    store.set_story_value("auto_post_privacy", "close_friends")
    store.set_story_value("auto_post_caption", "новый прайс")
    store.set_story_value("auto_post_noforwards", "нет")
    store.set_story_value("auto_post_count", "1")
    store.set_story_value("auto_post_order", "рандомно")
    store.set_story_value("auto_post_delay_seconds", "45")
    store.set_schedule_value("time", "9:05")
    store.set_schedule_value("timezone", "Europe/Moscow")
    raw = _load(config_path)

    assert raw["pricing"]["discount_rub"] == 700
    assert raw["pricing"]["large_change_threshold_rub"] == 4500
    assert raw["telegram"]["lookback_days"] == 5
    assert "@new_shop" in raw["telegram"]["channels"]
    assert raw["story"]["price_color"] == "#f4d28a"
    assert raw["story"]["dim"] == 0.42
    assert raw["story"]["auto_post_enabled"] is True
    assert raw["story"]["auto_post_period_hours"] == 24
    assert raw["story"]["auto_post_privacy"] == "close_friends"
    assert raw["story"]["auto_post_caption"] == "новый прайс"
    assert raw["story"]["auto_post_noforwards"] is False
    assert raw["story"]["auto_post_count"] == 1
    assert raw["story"]["auto_post_order"] == "random"
    assert raw["story"]["auto_post_delay_seconds"] == 45
    assert raw["schedule"]["time"] == "09:05"
    assert raw["schedule"]["timezone"] == "Europe/Moscow"


def test_admin_keyboards_use_clear_russian_labels():
    texts = _button_texts(_main_keyboard())
    texts += _button_texts(_pricing_keyboard())
    texts += _button_texts(_telegram_keyboard())
    texts += _button_texts(_story_keyboard())

    assert "Запустить поиск цен сейчас" in texts
    assert "Скидка от минимальной цены" in texts
    assert "Сколько дней искать цены" in texts
    assert "Размер текста" in texts
    assert "discount_rub" not in texts
    assert "lookback_days" not in texts
    assert "font_size" not in texts


def test_admin_bot_runs_manual_price_search(monkeypatch, tmp_path):
    config_path = _write_config(tmp_path)
    api = _FakeApi()
    called = []

    async def fake_run_pipeline(config):
        called.append(config.telegram.owner_chat_id)

    monkeypatch.setattr("app.admin_bot.run_pipeline", fake_run_pipeline)
    bot = AdminConfigBot(api, ConfigStore(config_path), owner_chat_id=123)

    bot.handle_update(
        {
            "callback_query": {
                "id": "callback-1",
                "from": {"id": 123},
                "data": "run-now",
                "message": {"message_id": 1, "chat": {"id": 123}},
            }
        }
    )

    sent_texts = [message["text"] for message in api.sent_messages]
    assert called == [123]
    assert any("Запускаю поиск цен" in text for text in sent_texts)
    assert any("Прайс, отчет и сторис отправлены" in text for text in sent_texts)


def _write_config(tmp_path):
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
telegram:
  channels:
    - "@old_shop"
  owner_chat_id: 123
  lookback_days: 1
pricing:
  discount_rub: 500
  large_change_threshold_rub: 3000
paths:
  backgrounds_dir: backgrounds
  output_dir: output
  sqlite_path: data/prices.sqlite
story:
  blur: 7
  dim: 0.48
  overlay_opacity: 188
  font_size: 42
  title_font_size: 56
  padding: 86
  price_color: "#f4d28a"
schedule:
  time: "10:00"
  timezone: Europe/Moscow
products:
  - canonical: iPhone Pro 256 ГБ
    aliases:
      - pro 256
    exclude_aliases: []
    fallback_price: 120000
  - canonical: PS5
    aliases:
      - ps5
    exclude_aliases: []
    fallback_price: 55000
price_template: |
  📱 iPhone
  * Pro 256 ГБ — 120 000 ₽
  🎮 PS5 — 55 000 ₽
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return config_path


def _load(config_path):
    return yaml.safe_load(config_path.read_text(encoding="utf-8"))


def _button_texts(keyboard):
    return [
        button["text"]
        for row in keyboard["inline_keyboard"]
        for button in row
    ]


class _FakeApi:
    def __init__(self):
        self.sent_messages = []
        self.callback_answers = []

    def send_message(self, chat_id, text, reply_markup=None):
        self.sent_messages.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})

    def edit_message(self, chat_id, message_id, text, reply_markup=None):
        self.sent_messages.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})

    def answer_callback(self, callback_query_id, text=None):
        self.callback_answers.append({"id": callback_query_id, "text": text})
