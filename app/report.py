from __future__ import annotations

from app.pricing import PriceSource, ProductDecision, format_price


def build_report(
    decisions: list[ProductDecision],
    warnings: list[str],
    source_messages_count: int = 0,
    parsed_offers_count: int = 0,
) -> str:
    found = [decision for decision in decisions if decision.found]
    missing = [decision for decision in decisions if not decision.found]
    large_changes = [decision for decision in found if decision.large_change]

    lines = ["💰 Отчет по ценам", ""]
    lines.append("📌 Коротко")
    lines.append(f"- Проверено сообщений: {source_messages_count}")
    lines.append(f"- Найдено цен по нужным товарам: {parsed_offers_count}")
    lines.append(f"- Обновлено позиций: {len(found)} из {len(decisions)}")
    lines.append(f"- Без найденной цены, оставлены старые: {len(missing)}")
    if large_changes:
        lines.append(f"- Требуют внимания: {len(large_changes)}")
    lines.append("")

    if found:
        lines.append("✅ Обновленные позиции")
        for decision in found:
            delta_text = _format_delta(decision.old_price, decision.final_price)
            attention_prefix = "⚠️ " if decision.large_change else ""
            lines.append(
                "- "
                f"{attention_prefix}{decision.product}: {format_price(decision.final_price)} "
                f"({delta_text})"
            )
            if decision.sources:
                lines.append(f"  Источник: {_format_source(decision.sources[0])}")
        lines.append("")

    if missing:
        lines.append("🔎 Не нашел цену")
        lines.append("Старые цены сохранены для:")
        lines.append(", ".join(decision.product for decision in missing))
        lines.append("")

    if warnings:
        lines.append("⚠️ Уведомления")
        lines.extend(f"- {_translate_warning(warning)}" for warning in warnings)
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _format_delta(old_price: int | None, new_price: int | None) -> str:
    if old_price is None or new_price is None:
        return "нет старой цены для сравнения"
    delta = new_price - old_price
    if delta == 0:
        return "без изменения"
    sign = "+" if delta > 0 else "-"
    return f"{sign}{format_price(abs(delta))}"


def _format_source(source: PriceSource | str) -> str:
    if isinstance(source, str):
        return source
    label = source.channel
    if source.url:
        label = f"[{label}]({source.url})"
    return f"{label} — {format_price(source.price)}"


def _translate_warning(warning: str) -> str:
    replacements = {
        "Messages were collected, but no configured product prices were found": (
            "сообщения прочитаны, но цен по нужным товарам не найдено"
        ),
        "No Telegram messages were collected for today": "за выбранный период сообщений не найдено",
        "No source messages were available; old prices were kept": "источников не было, старые цены сохранены",
    }
    return replacements.get(warning, warning)
