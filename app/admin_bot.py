from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib import request
from urllib.parse import urlencode

from app.config import ProductConfig, load_config
from app.normalization import ProductMatcher
from app.pipeline import run_pipeline
from app.pricing import ProductDecision
from app.template import update_price_template


logger = logging.getLogger(__name__)


CallbackData = str

PRICING_FIELD_LABELS = {
    "discount_rub": "Скидка от минимальной цены",
    "large_change_threshold_rub": "Порог крупного изменения",
}

STORY_FIELD_LABELS = {
    "blur": "Размытие фона",
    "dim": "Затемнение фона",
    "overlay_opacity": "Прозрачность плашки",
    "font_size": "Размер текста",
    "title_font_size": "Размер заголовка",
    "padding": "Отступы",
    "price_color": "Цвет цены",
    "font_path": "Шрифт",
    "auto_post_enabled": "Автопостинг сторис",
    "auto_post_period_hours": "Срок сторис",
    "auto_post_privacy": "Видимость сторис",
    "auto_post_caption": "Подпись сторис",
    "auto_post_noforwards": "Запрет пересылки",
    "auto_post_count": "Сколько сторис публиковать",
    "auto_post_order": "Какие сторис публиковать",
    "auto_post_delay_seconds": "Пауза между сторис",
}

SCHEDULE_FIELD_LABELS = {
    "time": "Время запуска",
    "timezone": "Часовой пояс",
}


@dataclass(frozen=True)
class PendingAction:
    action: str
    field: str | None = None
    product_index: int | None = None


class BotApi:
    def __init__(self, token: str) -> None:
        self.token = token

    def get_updates(self, offset: int | None, timeout: int = 30) -> list[dict[str, Any]]:
        payload: dict[str, object] = {"timeout": timeout, "allowed_updates": json.dumps(["message", "callback_query"])}
        if offset is not None:
            payload["offset"] = offset
        return self._post("getUpdates", payload).get("result", [])

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, object] = {"chat_id": chat_id, "text": text}
        if reply_markup:
            payload["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
        self._post("sendMessage", payload)

    def edit_message(
        self,
        chat_id: str | int,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, object] = {"chat_id": chat_id, "message_id": message_id, "text": text}
        if reply_markup:
            payload["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
        self._post("editMessageText", payload)

    def answer_callback(self, callback_query_id: str, text: str | None = None) -> None:
        payload: dict[str, object] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        self._post("answerCallbackQuery", payload)

    def _post(self, method: str, payload: dict[str, object]) -> dict[str, Any]:
        url = f"https://api.telegram.org/bot{self.token}/{method}"
        data = urlencode(payload).encode("utf-8")
        req = request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with request.urlopen(req, timeout=45) as response:  # nosec - URL is Telegram API endpoint
            body = response.read().decode("utf-8")
        parsed = json.loads(body)
        if not parsed.get("ok"):
            raise RuntimeError(f"Telegram API error: {parsed}")
        return parsed


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load_raw(self) -> dict[str, Any]:
        if not self.path.exists():
            raise FileNotFoundError(f"Config file not found: {self.path}")
        if self.path.suffix.lower() == ".json":
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            import yaml

            loaded = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Config must be a mapping: {self.path}")
        return loaded

    def save_raw(self, raw: dict[str, Any]) -> None:
        if self.path.suffix.lower() == ".json":
            text = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
        else:
            import yaml

            class LiteralString(str):
                pass

            class LiteralDumper(yaml.SafeDumper):
                pass

            def represent_literal(dumper: yaml.Dumper, data: LiteralString) -> yaml.nodes.ScalarNode:
                return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")

            LiteralDumper.add_representer(LiteralString, represent_literal)
            dumpable = dict(raw)
            if isinstance(dumpable.get("price_template"), str):
                dumpable["price_template"] = LiteralString(dumpable["price_template"])
            text = yaml.dump(
                dumpable,
                Dumper=LiteralDumper,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
                width=120,
            )
        self.path.write_text(text, encoding="utf-8")

    def product_labels(self) -> list[str]:
        raw = self.load_raw()
        return [str(product.get("canonical", f"Товар {index + 1}")) for index, product in enumerate(_products(raw))]

    def product_summary(self, index: int) -> str:
        raw = self.load_raw()
        product = _product(raw, index)
        aliases = _normalized_list(product.get("aliases", []))
        excludes = _normalized_list(product.get("exclude_aliases", product.get("exclude_words", [])))
        fallback = _format_rub(product.get("fallback_price"))
        aliases_text = ", ".join(aliases) if aliases else "пусто"
        excludes_text = ", ".join(excludes) if excludes else "пусто"
        return (
            f"{product.get('canonical', f'Товар {index + 1}')}\n"
            f"Ручная цена: {fallback}\n\n"
            f"Слова для поиска: {aliases_text}\n\n"
            f"Стоп-слова для исключения: {excludes_text}"
        )

    def main_summary(self) -> str:
        raw = self.load_raw()
        pricing = raw.get("pricing", {}) if isinstance(raw.get("pricing"), dict) else {}
        telegram = raw.get("telegram", {}) if isinstance(raw.get("telegram"), dict) else {}
        story = raw.get("story", {}) if isinstance(raw.get("story"), dict) else {}
        schedule = raw.get("schedule", {}) if isinstance(raw.get("schedule"), dict) else {}
        channels = telegram.get("channels", [])
        channel_count = len(channels) if isinstance(channels, list) else 0
        return (
            "Админ-панель прайса\n\n"
            f"Товаров: {len(_products(raw))}\n"
            f"Каналов: {channel_count}\n"
            f"Искать цены за: {telegram.get('lookback_days', 1)} дн.\n"
            f"Скидка от конкурента: {_format_rub(pricing.get('discount_rub', 500))}\n"
            f"Порог предупреждения: {_format_rub(pricing.get('large_change_threshold_rub', 3000))}\n"
            f"Автоотправка: {schedule.get('time', '10:00')} {schedule.get('timezone', 'Europe/Moscow')}\n"
            f"Цвет цены: {story.get('price_color', '#f4d28a')}"
        )

    def pricing_summary(self) -> str:
        raw = self.load_raw()
        pricing = _section(raw, "pricing")
        return (
            "Цены и правила\n\n"
            f"Скидка от минимальной цены: {_format_rub(pricing.get('discount_rub', 500))}\n"
            f"Порог крупного изменения: {_format_rub(pricing.get('large_change_threshold_rub', 3000))}"
        )

    def telegram_summary(self) -> str:
        raw = self.load_raw()
        telegram = _section(raw, "telegram")
        channels = telegram.get("channels", [])
        if not isinstance(channels, list):
            channels = []
        channel_text = "\n".join(f"- {channel}" for channel in channels) if channels else "пока пусто"
        return (
            "Каналы и период поиска\n\n"
            f"Искать цены за последние дни: {telegram.get('lookback_days', 1)}\n\n"
            f"Каналы:\n{channel_text}"
        )

    def story_summary(self) -> str:
        raw = self.load_raw()
        story = _section(raw, "story")
        return "Настройки сторис\n\n" + "\n".join(
            f"{label}: {story.get(field, 'не задано')}"
            for field, label in STORY_FIELD_LABELS.items()
        )

    def schedule_summary(self) -> str:
        raw = self.load_raw()
        schedule = _section(raw, "schedule")
        return (
            "Автоотправка\n\n"
            f"Время запуска: {schedule.get('time', '10:00')}\n"
            f"Часовой пояс: {schedule.get('timezone', 'Europe/Moscow')}"
        )

    def set_pricing_value(self, field: str, text: str) -> str:
        if field not in PRICING_FIELD_LABELS:
            raise ValueError(f"Unknown pricing field: {field}")
        value = _parse_money_int(text, min_value=0)
        raw = self.load_raw()
        _section(raw, "pricing")[field] = value
        self.save_raw(raw)
        return f"{PRICING_FIELD_LABELS[field]} теперь {_format_rub(value)}"

    def set_telegram_value(self, field: str, text: str) -> str:
        if field != "lookback_days":
            raise ValueError(f"Unknown telegram field: {field}")
        value = _parse_money_int(text, min_value=1, max_value=30)
        raw = self.load_raw()
        _section(raw, "telegram")[field] = value
        self.save_raw(raw)
        return f"Период поиска теперь {value} дн."

    def add_channel(self, text: str) -> str:
        channel = _normalize_channel(text)
        raw = self.load_raw()
        telegram = _section(raw, "telegram")
        channels = telegram.setdefault("channels", [])
        if not isinstance(channels, list):
            channels = []
            telegram["channels"] = channels
        if channel.casefold() in {str(existing).casefold() for existing in channels}:
            return f"Канал уже есть: {channel}"
        channels.append(channel)
        self.save_raw(raw)
        return f"Канал добавлен: {channel}"

    def set_story_value(self, field: str, text: str) -> str:
        parsers = {
            "blur": lambda value: _parse_float(value, min_value=0, max_value=40),
            "dim": lambda value: _parse_float(value, min_value=0, max_value=1),
            "overlay_opacity": lambda value: _parse_money_int(value, min_value=0, max_value=255),
            "font_size": lambda value: _parse_money_int(value, min_value=8, max_value=180),
            "title_font_size": lambda value: _parse_money_int(value, min_value=8, max_value=220),
            "padding": lambda value: _parse_money_int(value, min_value=0, max_value=360),
            "price_color": _normalize_color,
            "font_path": _normalize_optional_text,
            "auto_post_enabled": _parse_bool,
            "auto_post_period_hours": _normalize_story_period_hours,
            "auto_post_privacy": _normalize_story_privacy,
            "auto_post_caption": _normalize_optional_text,
            "auto_post_noforwards": _parse_bool,
            "auto_post_count": _normalize_story_post_count,
            "auto_post_order": _normalize_story_order,
            "auto_post_delay_seconds": lambda value: _parse_money_int(value, min_value=0, max_value=3600),
        }
        if field not in parsers:
            raise ValueError(f"Unknown story field: {field}")
        value = parsers[field](text)
        raw = self.load_raw()
        _section(raw, "story")[field] = value
        self.save_raw(raw)
        shown_value = value if value is not None else "системный шрифт"
        return f"{STORY_FIELD_LABELS[field]} теперь {shown_value}"

    def set_schedule_value(self, field: str, text: str) -> str:
        if field == "time":
            value = _normalize_time(text)
        elif field == "timezone":
            value = _normalize_required_text(text)
        else:
            raise ValueError(f"Unknown schedule field: {field}")
        raw = self.load_raw()
        _section(raw, "schedule")[field] = value
        self.save_raw(raw)
        return f"{SCHEDULE_FIELD_LABELS[field]} теперь {value}"

    def add_product_alias(self, index: int, text: str) -> str:
        alias = _normalize_alias(text)
        raw = self.load_raw()
        product = _product(raw, index)
        aliases = _lower_list_field(product, "aliases")
        if alias in aliases:
            return f"Слово для поиска уже есть: {alias}"
        aliases.append(alias)
        self.save_raw(raw)
        return f"Слово для поиска добавлено: {alias}"

    def add_product_exclude_alias(self, index: int, text: str) -> str:
        alias = _normalize_alias(text)
        raw = self.load_raw()
        product = _product(raw, index)
        excludes = _lower_list_field(product, "exclude_aliases")
        if alias in excludes:
            return f"Стоп-слово уже есть: {alias}"
        excludes.append(alias)
        self.save_raw(raw)
        return f"Стоп-слово добавлено: {alias}"

    def set_product_price(self, index: int, text: str) -> str:
        price = _parse_money_int(text, min_value=0)
        raw = self.load_raw()
        product = _product(raw, index)
        canonical = str(product.get("canonical", f"Товар {index + 1}"))
        product["fallback_price"] = price
        if isinstance(raw.get("price_template"), str) and raw["price_template"].strip():
            matcher = ProductMatcher(_product_configs(raw))
            decision = ProductDecision(
                product=canonical,
                old_price=None,
                competitor_min_price=None,
                final_price=price,
                found=False,
                sources=(),
                large_change=False,
            )
            raw["price_template"] = update_price_template(raw["price_template"], [decision], matcher)
        self.save_raw(raw)
        return f"Ручная цена для {canonical} теперь {_format_rub(price)}"


class AdminConfigBot:
    def __init__(self, api: BotApi, store: ConfigStore, owner_chat_id: str | int) -> None:
        self.api = api
        self.store = store
        self.owner_chat_id = str(owner_chat_id)
        self.pending: dict[str, PendingAction] = {}
        self.run_in_progress = False

    def run(self) -> None:
        logger.info("Admin config bot started for owner_chat_id=%s", self.owner_chat_id)
        print("Admin config bot started")
        offset: int | None = None
        while True:
            try:
                updates = self.api.get_updates(offset=offset, timeout=30)
            except Exception:
                logger.exception("Failed to poll Telegram updates")
                time.sleep(5)
                continue

            for update in updates:
                offset = int(update["update_id"]) + 1
                try:
                    self.handle_update(update)
                except Exception:
                    logger.exception("Failed to handle Telegram update")

    def handle_update(self, update: dict[str, Any]) -> None:
        if "callback_query" in update:
            self._handle_callback(update["callback_query"])
            return
        if "message" in update:
            self._handle_message(update["message"])

    def _handle_message(self, message: dict[str, Any]) -> None:
        chat_id = _message_chat_id(message)
        user_id = _message_user_id(message)
        if chat_id is None:
            return
        if not self._is_admin(chat_id, user_id):
            self.api.send_message(chat_id, "Нет доступа.")
            return

        text = str(message.get("text", "")).strip()
        state_key = str(user_id or chat_id)
        pending = self.pending.pop(state_key, None)
        if pending and text:
            self._apply_pending(chat_id, pending, text)
            return

        if text.casefold() in {"/start", "/menu", "меню", "menu"}:
            self._send_main(chat_id)
            return

        self.api.send_message(chat_id, "Открой меню кнопками ниже.", _main_keyboard())

    def _handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = str(callback.get("id", ""))
        message = callback.get("message", {})
        chat_id = _message_chat_id(message)
        message_id = message.get("message_id")
        user_id = _callback_user_id(callback)
        if chat_id is None or message_id is None:
            return
        if not self._is_admin(chat_id, user_id):
            self.api.answer_callback(callback_id, "Нет доступа")
            return

        data = str(callback.get("data", ""))
        self.api.answer_callback(callback_id)
        if data == "main":
            self._edit_main(chat_id, int(message_id))
        elif data == "run-now":
            self.pending.pop(str(user_id or chat_id), None)
            self._run_price_search_now(chat_id)
        elif data == "pricing":
            self.api.edit_message(chat_id, int(message_id), self.store.pricing_summary(), _pricing_keyboard())
        elif data.startswith("set-pricing:"):
            field = data.split(":", 1)[1]
            self._request_value(chat_id, user_id, PendingAction("pricing", field=field), _prompt_for_pricing(field))
        elif data == "products":
            self.api.edit_message(chat_id, int(message_id), "Выбери товар.", _products_keyboard(self.store.product_labels()))
        elif data.startswith("product:"):
            index = int(data.split(":", 1)[1])
            self.api.edit_message(chat_id, int(message_id), self.store.product_summary(index), _product_keyboard(index))
        elif data.startswith("set-price:"):
            index = int(data.split(":", 1)[1])
            self._request_value(chat_id, user_id, PendingAction("price", product_index=index), "Пришли новую цену числом, например 118500.")
        elif data.startswith("add-alias:"):
            index = int(data.split(":", 1)[1])
            self._request_value(chat_id, user_id, PendingAction("alias", product_index=index), "Пришли слово или фразу, по которой надо узнавать этот товар.")
        elif data.startswith("add-exclude:"):
            index = int(data.split(":", 1)[1])
            self._request_value(chat_id, user_id, PendingAction("exclude", product_index=index), "Пришли стоп-слово или фразу, чтобы отбрасывать ложные совпадения.")
        elif data == "telegram":
            self.api.edit_message(chat_id, int(message_id), self.store.telegram_summary(), _telegram_keyboard())
        elif data == "add-channel":
            self._request_value(chat_id, user_id, PendingAction("channel"), "Пришли канал: @name или ссылку t.me/name.")
        elif data == "set-lookback":
            self._request_value(chat_id, user_id, PendingAction("telegram", field="lookback_days"), "Пришли количество дней для поиска цен, от 1 до 30.")
        elif data == "story":
            self.api.edit_message(chat_id, int(message_id), self.store.story_summary(), _story_keyboard())
        elif data.startswith("set-story:"):
            field = data.split(":", 1)[1]
            self._request_value(chat_id, user_id, PendingAction("story", field=field), _prompt_for_story(field))
        elif data == "schedule":
            self.api.edit_message(chat_id, int(message_id), self.store.schedule_summary(), _schedule_keyboard())
        elif data.startswith("set-schedule:"):
            field = data.split(":", 1)[1]
            self._request_value(chat_id, user_id, PendingAction("schedule", field=field), _prompt_for_schedule(field))
        else:
            self.api.send_message(chat_id, "Неизвестная кнопка. Открой меню заново.", _main_keyboard())

    def _apply_pending(self, chat_id: str | int, pending: PendingAction, text: str) -> None:
        try:
            if pending.action == "pricing" and pending.field:
                message = self.store.set_pricing_value(pending.field, text)
                keyboard = _pricing_keyboard()
                summary = self.store.pricing_summary()
            elif pending.action == "telegram" and pending.field:
                message = self.store.set_telegram_value(pending.field, text)
                keyboard = _telegram_keyboard()
                summary = self.store.telegram_summary()
            elif pending.action == "channel":
                message = self.store.add_channel(text)
                keyboard = _telegram_keyboard()
                summary = self.store.telegram_summary()
            elif pending.action == "story" and pending.field:
                message = self.store.set_story_value(pending.field, text)
                keyboard = _story_keyboard()
                summary = self.store.story_summary()
            elif pending.action == "schedule" and pending.field:
                message = self.store.set_schedule_value(pending.field, text)
                keyboard = _schedule_keyboard()
                summary = self.store.schedule_summary()
            elif pending.action == "alias" and pending.product_index is not None:
                message = self.store.add_product_alias(pending.product_index, text)
                keyboard = _product_keyboard(pending.product_index)
                summary = self.store.product_summary(pending.product_index)
            elif pending.action == "exclude" and pending.product_index is not None:
                message = self.store.add_product_exclude_alias(pending.product_index, text)
                keyboard = _product_keyboard(pending.product_index)
                summary = self.store.product_summary(pending.product_index)
            elif pending.action == "price" and pending.product_index is not None:
                message = self.store.set_product_price(pending.product_index, text)
                keyboard = _product_keyboard(pending.product_index)
                summary = self.store.product_summary(pending.product_index)
            else:
                raise ValueError("Unknown pending action")
        except Exception as exc:
            self.api.send_message(chat_id, f"Не получилось сохранить: {exc}")
            return

        self.api.send_message(chat_id, f"Готово. {message}\n\n{summary}", keyboard)

    def _run_price_search_now(self, chat_id: str | int) -> None:
        if self.run_in_progress:
            self.api.send_message(chat_id, "Поиск цен уже идет. Дождись текущего запуска.")
            return

        self.run_in_progress = True
        self.api.send_message(chat_id, "Запускаю поиск цен. Сейчас прочитаю каналы, обновлю прайс и пришлю результат.")
        try:
            config = load_config(self.store.path)
            asyncio.run(run_pipeline(config))
        except Exception as exc:
            logger.exception("Manual price search failed")
            self.api.send_message(chat_id, f"Поиск цен упал с ошибкой: {exc}", _main_keyboard())
        else:
            self.api.send_message(chat_id, "Готово. Прайс, отчет и сторис отправлены выше.", _main_keyboard())
        finally:
            self.run_in_progress = False

    def _request_value(self, chat_id: str | int, user_id: int | None, pending: PendingAction, prompt: str) -> None:
        state_key = str(user_id or chat_id)
        self.pending[state_key] = pending
        self.api.send_message(chat_id, prompt)

    def _send_main(self, chat_id: str | int) -> None:
        self.api.send_message(chat_id, self.store.main_summary(), _main_keyboard())

    def _edit_main(self, chat_id: str | int, message_id: int) -> None:
        self.api.edit_message(chat_id, message_id, self.store.main_summary(), _main_keyboard())

    def _is_admin(self, chat_id: str | int, user_id: int | None) -> bool:
        return str(chat_id) == self.owner_chat_id or (user_id is not None and str(user_id) == self.owner_chat_id)


def run_admin_bot(config_path: Path) -> None:
    token = os.getenv("TG_BOT_TOKEN")
    if not token:
        raise RuntimeError("TG_BOT_TOKEN is required for admin bot mode")
    config = load_config(config_path)
    if config.telegram.owner_chat_id in (None, ""):
        raise RuntimeError("telegram.owner_chat_id is required for admin bot mode")
    api = BotApi(token)
    store = ConfigStore(config_path)
    AdminConfigBot(api, store, config.telegram.owner_chat_id).run()


def _main_keyboard() -> dict[str, Any]:
    return _keyboard(
        [
            [("Запустить поиск цен сейчас", "run-now")],
            [("Цены и правила", "pricing")],
            [("Товары и слова для поиска", "products")],
            [("Каналы и период поиска", "telegram")],
            [("Вид сторис", "story")],
            [("Время автоотправки", "schedule")],
        ]
    )


def _pricing_keyboard() -> dict[str, Any]:
    return _keyboard(
        [
            [(PRICING_FIELD_LABELS["discount_rub"], "set-pricing:discount_rub")],
            [(PRICING_FIELD_LABELS["large_change_threshold_rub"], "set-pricing:large_change_threshold_rub")],
            [("Назад в меню", "main")],
        ]
    )


def _products_keyboard(labels: list[str]) -> dict[str, Any]:
    rows = [[(_shorten(label), f"product:{index}")] for index, label in enumerate(labels)]
    rows.append([("Назад в меню", "main")])
    return _keyboard(rows)


def _product_keyboard(index: int) -> dict[str, Any]:
    return _keyboard(
        [
            [("Изменить ручную цену", f"set-price:{index}")],
            [("Добавить слово для поиска", f"add-alias:{index}")],
            [("Добавить стоп-слово", f"add-exclude:{index}")],
            [("К списку товаров", "products")],
            [("Главное меню", "main")],
        ]
    )


def _telegram_keyboard() -> dict[str, Any]:
    return _keyboard(
        [
            [("Добавить канал", "add-channel")],
            [("Сколько дней искать цены", "set-lookback")],
            [("Назад в меню", "main")],
        ]
    )


def _story_keyboard() -> dict[str, Any]:
    return _keyboard(
        [
            [(STORY_FIELD_LABELS["blur"], "set-story:blur"), (STORY_FIELD_LABELS["dim"], "set-story:dim")],
            [(STORY_FIELD_LABELS["overlay_opacity"], "set-story:overlay_opacity")],
            [(STORY_FIELD_LABELS["font_size"], "set-story:font_size"), (STORY_FIELD_LABELS["title_font_size"], "set-story:title_font_size")],
            [(STORY_FIELD_LABELS["padding"], "set-story:padding"), (STORY_FIELD_LABELS["price_color"], "set-story:price_color")],
            [(STORY_FIELD_LABELS["font_path"], "set-story:font_path")],
            [(STORY_FIELD_LABELS["auto_post_enabled"], "set-story:auto_post_enabled")],
            [(STORY_FIELD_LABELS["auto_post_period_hours"], "set-story:auto_post_period_hours"), (STORY_FIELD_LABELS["auto_post_privacy"], "set-story:auto_post_privacy")],
            [(STORY_FIELD_LABELS["auto_post_caption"], "set-story:auto_post_caption")],
            [(STORY_FIELD_LABELS["auto_post_noforwards"], "set-story:auto_post_noforwards")],
            [(STORY_FIELD_LABELS["auto_post_count"], "set-story:auto_post_count"), (STORY_FIELD_LABELS["auto_post_order"], "set-story:auto_post_order")],
            [(STORY_FIELD_LABELS["auto_post_delay_seconds"], "set-story:auto_post_delay_seconds")],
            [("Назад в меню", "main")],
        ]
    )


def _schedule_keyboard() -> dict[str, Any]:
    return _keyboard(
        [
            [(SCHEDULE_FIELD_LABELS["time"], "set-schedule:time")],
            [(SCHEDULE_FIELD_LABELS["timezone"], "set-schedule:timezone")],
            [("Назад в меню", "main")],
        ]
    )


def _keyboard(rows: list[list[tuple[str, CallbackData]]]) -> dict[str, Any]:
    return {"inline_keyboard": [[{"text": text, "callback_data": data} for text, data in row] for row in rows]}


def _prompt_for_pricing(field: str) -> str:
    prompts = {
        "discount_rub": "Пришли скидку от минимальной цены конкурента в рублях, например 500.",
        "large_change_threshold_rub": "Пришли порог крупного изменения цены в рублях, например 3000.",
    }
    return prompts.get(field, "Пришли новое значение.")


def _prompt_for_story(field: str) -> str:
    prompts = {
        "blur": "Пришли силу размытия фона от 0 до 40. Можно дробное: 6.5.",
        "dim": "Пришли затемнение фона от 0 до 1. Чем больше число, тем темнее фон.",
        "overlay_opacity": "Пришли прозрачность плашки с текстом от 0 до 255. Чем больше число, тем плотнее плашка.",
        "font_size": "Пришли размер основного текста числом, например 46.",
        "title_font_size": "Пришли размер заголовка числом, например 62.",
        "padding": "Пришли отступы от краев числом, например 86.",
        "price_color": "Пришли цвет цены: #f4d28a или r,g,b.",
        "font_path": "Пришли путь к шрифту или '-' чтобы использовать системный.",
        "auto_post_enabled": "Пришли да/нет. Если да, после генерации картинки будут публиковаться в сторис.",
        "auto_post_period_hours": "Пришли срок сторис в часах: 6, 12, 24 или 48.",
        "auto_post_privacy": "Пришли видимость сторис: all, contacts, close_friends или nobody.",
        "auto_post_caption": "Пришли подпись к сторис или '-' чтобы убрать подпись.",
        "auto_post_noforwards": "Пришли да/нет. Если да, пересылка сторис будет запрещена.",
        "auto_post_count": "Пришли сколько сторис публиковать за один запуск: 1, 2 или 3. Для аккаунта без Premium лучше 1.",
        "auto_post_order": "Пришли какие сторис публиковать: 1, 2, 3, ordered/по-порядку или random/рандомно.",
        "auto_post_delay_seconds": "Пришли паузу между публикацией сторис в секундах, например 20 или 60.",
    }
    return prompts.get(field, "Пришли новое значение.")


def _prompt_for_schedule(field: str) -> str:
    prompts = {
        "time": "Пришли время автоотправки в формате HH:MM, например 10:00.",
        "timezone": "Пришли часовой пояс, например Europe/Moscow.",
    }
    return prompts.get(field, "Пришли новое значение.")


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    section = raw.setdefault(name, {})
    if not isinstance(section, dict):
        raise ValueError(f"Config section {name} must be a mapping")
    return section


def _products(raw: dict[str, Any]) -> list[dict[str, Any]]:
    products = raw.get("products", [])
    if not isinstance(products, list):
        raise ValueError("products must be a list")
    for product in products:
        if not isinstance(product, dict):
            raise ValueError("Each product must be a mapping")
    return products


def _product(raw: dict[str, Any], index: int) -> dict[str, Any]:
    products = _products(raw)
    if index < 0 or index >= len(products):
        raise ValueError(f"Unknown product index: {index}")
    return products[index]


def _product_configs(raw: dict[str, Any]) -> tuple[ProductConfig, ...]:
    configs: list[ProductConfig] = []
    for product in _products(raw):
        configs.append(
            ProductConfig(
                canonical=str(product.get("canonical", "")),
                aliases=tuple(_normalized_list(product.get("aliases", []))),
                exclude_aliases=tuple(_normalized_list(product.get("exclude_aliases", product.get("exclude_words", [])))),
                fallback_price=int(product["fallback_price"]) if product.get("fallback_price") not in (None, "") else None,
            )
        )
    return tuple(configs)


def _lower_list_field(product: dict[str, Any], field: str) -> list[str]:
    values = _normalized_list(product.get(field, []))
    product[field] = values
    return values


def _normalized_list(values: object) -> list[str]:
    if not values:
        return []
    if not isinstance(values, list):
        raise ValueError("Expected a list")
    return [str(value).strip().casefold() for value in values if str(value).strip()]


def _normalize_alias(text: str) -> str:
    alias = text.strip().casefold()
    if not alias:
        raise ValueError("Alias cannot be empty")
    return alias


def _normalize_channel(text: str) -> str:
    channel = text.strip()
    if not channel:
        raise ValueError("Channel cannot be empty")
    if channel.startswith("https://t.me/"):
        return channel
    if channel.startswith("t.me/"):
        return f"https://{channel}"
    if channel.startswith("@") or channel.startswith("https://"):
        return channel
    return f"@{channel}"


def _normalize_required_text(text: str) -> str:
    value = text.strip()
    if not value:
        raise ValueError("Value cannot be empty")
    return value


def _normalize_optional_text(text: str) -> str | None:
    value = text.strip()
    if value.casefold() in {"", "-", "none", "null", "default", "системный"}:
        return None
    return value


def _parse_bool(text: str) -> bool:
    value = text.strip().casefold()
    if value in {"1", "true", "yes", "y", "on", "да", "д", "вкл", "включить", "включено"}:
        return True
    if value in {"0", "false", "no", "n", "off", "нет", "н", "выкл", "выключить", "выключено"}:
        return False
    raise ValueError("Expected yes/no value")


def _normalize_story_period_hours(text: str) -> int:
    value = _parse_money_int(text, min_value=1, max_value=48)
    if value not in {6, 12, 24, 48}:
        raise ValueError("Story period must be one of: 6, 12, 24, 48")
    return value


def _normalize_story_privacy(text: str) -> str:
    value = text.strip().casefold().replace("-", "_")
    aliases = {
        "all": "all",
        "public": "all",
        "everyone": "all",
        "все": "all",
        "contacts": "contacts",
        "my_contacts": "contacts",
        "контакты": "contacts",
        "close_friends": "close_friends",
        "closefriends": "close_friends",
        "friends": "close_friends",
        "близкие": "close_friends",
        "nobody": "nobody",
        "none": "nobody",
        "private": "nobody",
        "только_я": "nobody",
    }
    if value not in aliases:
        raise ValueError("Privacy must be one of: all, contacts, close_friends, nobody")
    return aliases[value]


def _normalize_story_post_count(text: str) -> int:
    return _parse_money_int(text, min_value=1, max_value=3)


def _normalize_story_order(text: str) -> str:
    value = text.strip().casefold().replace("-", "_").replace(" ", "_")
    aliases = {
        "1": "1",
        "story_1": "1",
        "story1": "1",
        "первая": "1",
        "первую": "1",
        "2": "2",
        "story_2": "2",
        "story2": "2",
        "вторая": "2",
        "вторую": "2",
        "3": "3",
        "story_3": "3",
        "story3": "3",
        "третья": "3",
        "третью": "3",
        "ordered": "ordered",
        "order": "ordered",
        "in_order": "ordered",
        "sequence": "ordered",
        "sequential": "ordered",
        "по_порядку": "ordered",
        "последовательно": "ordered",
        "random": "random",
        "rand": "random",
        "shuffle": "random",
        "рандомно": "random",
        "случайно": "random",
    }
    if value not in aliases:
        raise ValueError("Story order must be one of: 1, 2, 3, ordered, random")
    return aliases[value]


def _normalize_time(text: str) -> str:
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", text)
    if not match:
        raise ValueError("Expected HH:MM")
    hour = int(match.group(1))
    minute = int(match.group(2))
    if hour > 23 or minute > 59:
        raise ValueError("Expected HH:MM")
    return f"{hour:02d}:{minute:02d}"


def _normalize_color(text: str) -> str:
    value = text.strip()
    hex_match = re.fullmatch(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{8})", value)
    if hex_match:
        return f"#{hex_match.group(1).casefold()}"

    parts = [part.strip() for part in value.split(",")]
    if len(parts) in {3, 4} and all(part.isdigit() for part in parts):
        channels = [int(part) for part in parts]
        if any(channel < 0 or channel > 255 for channel in channels):
            raise ValueError("Color channels must be between 0 and 255")
        return "#" + "".join(f"{channel:02x}" for channel in channels)

    raise ValueError("Expected #RRGGBB, #RRGGBBAA, or r,g,b")


def _parse_money_int(text: str, min_value: int = 0, max_value: int | None = None) -> int:
    digits = re.sub(r"\D", "", text)
    if not digits:
        raise ValueError("Expected a number")
    value = int(digits)
    if value < min_value:
        raise ValueError(f"Value must be >= {min_value}")
    if max_value is not None and value > max_value:
        raise ValueError(f"Value must be <= {max_value}")
    return value


def _parse_float(text: str, min_value: float, max_value: float) -> float:
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError as exc:
        raise ValueError("Expected a number") from exc
    if value < min_value or value > max_value:
        raise ValueError(f"Value must be between {min_value} and {max_value}")
    return value


def _format_rub(value: object) -> str:
    if value in (None, ""):
        return "не задано"
    try:
        return f"{int(value):,}".replace(",", " ") + " ₽"
    except (TypeError, ValueError):
        return str(value)


def _shorten(text: str, limit: int = 48) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _message_chat_id(message: dict[str, Any]) -> int | None:
    chat = message.get("chat", {})
    if isinstance(chat, dict) and "id" in chat:
        return int(chat["id"])
    return None


def _message_user_id(message: dict[str, Any]) -> int | None:
    user = message.get("from", {})
    if isinstance(user, dict) and "id" in user:
        return int(user["id"])
    return None


def _callback_user_id(callback: dict[str, Any]) -> int | None:
    user = callback.get("from", {})
    if isinstance(user, dict) and "id" in user:
        return int(user["id"])
    return None
