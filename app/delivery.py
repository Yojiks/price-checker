from __future__ import annotations

import json
import mimetypes
import os
import re
import uuid
from pathlib import Path
from urllib import request
from urllib.parse import urlencode


class TelegramBotDelivery:
    def __init__(self, token: str | None, chat_id: str | int | None) -> None:
        self.token = token
        self.chat_id = chat_id

    @classmethod
    def from_env(cls, chat_id: str | int | None) -> "TelegramBotDelivery":
        return cls(os.getenv("TG_BOT_TOKEN"), chat_id)

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def send_text(self, text: str) -> None:
        self._ensure_configured()
        payload = urlencode(
            {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            }
        ).encode("utf-8")
        self._request("sendMessage", payload, "application/x-www-form-urlencoded")

    def send_file(self, path: Path, caption: str | None = None) -> None:
        self._ensure_configured()
        fields: dict[str, str] = {"chat_id": str(self.chat_id)}
        if caption:
            fields["caption"] = caption
        self._multipart_request("sendPhoto", fields, "photo", path)

    def _request(self, method: str, data: bytes, content_type: str) -> dict:
        url = f"https://api.telegram.org/bot{self.token}/{method}"
        req = request.Request(url, data=data, headers={"Content-Type": content_type}, method="POST")
        with request.urlopen(req, timeout=30) as response:  # nosec - URL is Telegram API endpoint
            body = response.read().decode("utf-8")
        parsed = json.loads(body)
        if not parsed.get("ok"):
            raise RuntimeError(f"Telegram API error: {parsed}")
        return parsed

    def _multipart_request(self, method: str, fields: dict[str, str], file_field: str, path: Path) -> dict:
        boundary = f"----price-monitor-{uuid.uuid4().hex}"
        chunks: list[bytes] = []
        for name, value in fields.items():
            chunks.append(f"--{boundary}\r\n".encode())
            chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            chunks.append(str(value).encode("utf-8"))
            chunks.append(b"\r\n")

        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        file_bytes = path.read_bytes()
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(
            f'Content-Disposition: form-data; name="{file_field}"; filename="{path.name}"\r\n'.encode()
        )
        chunks.append(f"Content-Type: {mime}\r\n\r\n".encode())
        chunks.append(file_bytes)
        chunks.append(b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode())

        return self._request(method, b"".join(chunks), f"multipart/form-data; boundary={boundary}")

    def _ensure_configured(self) -> None:
        if not self.configured:
            raise RuntimeError("Telegram bot delivery is not configured: set TG_BOT_TOKEN and owner_chat_id")


def send_run_outputs(
    delivery: TelegramBotDelivery,
    price_text: str,
    report_text: str,
    story_paths: list[Path],
) -> list[str]:
    warnings: list[str] = []
    if not delivery.configured:
        return ["Telegram delivery skipped: TG_BOT_TOKEN or owner_chat_id is missing"]

    try:
        delivery.send_text(f"<b>Обновленный прайс</b>\n\n{_html_escape(price_text)}")
        delivery.send_text(_html_escape_with_markdown_links(report_text))
        for index, story_path in enumerate(story_paths, start=1):
            delivery.send_file(story_path, caption=f"Story {index}/3")
    except Exception as exc:  # pragma: no cover - network dependent
        warnings.append(f"Telegram delivery failed: {exc}")
    return warnings


def _html_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _html_attr_escape(text: str) -> str:
    return _html_escape(text).replace('"', "&quot;")


def _html_escape_with_markdown_links(text: str) -> str:
    pattern = re.compile(r"\[([^\]]+)]\((https://[^\s)]+)\)")
    chunks: list[str] = []
    cursor = 0
    for match in pattern.finditer(text):
        chunks.append(_html_escape(text[cursor:match.start()]))
        label = _html_escape(match.group(1))
        url = _html_attr_escape(match.group(2))
        chunks.append(f'<a href="{url}">{label}</a>')
        cursor = match.end()
    chunks.append(_html_escape(text[cursor:]))
    return "".join(chunks)
