# Telegram Price Monitoring MVP

MVP-система для тестового задания: читает прайсы конкурентов из Telegram-каналов, вытаскивает нужные товары и цены, обновляет ваш прайс, генерирует 3 сторис-картинки и отправляет результат в Telegram.

## Что внутри

- Python 3.12.
- Telethon для чтения каналов через user-сессию.
- Bot API для отправки владельцу прайса, отчета и картинок.
- Pillow для сторис 1080x1920.
- SQLite для истории цен.
- APScheduler для ежедневного запуска.
- Docker Compose для запуска без ручной настройки окружения.

## Быстрый запуск

1. Скопируйте примеры:

```powershell
Copy-Item .env.example .env
Copy-Item config.example.yaml config.yaml
```

2. Заполните `.env`:

```text
TG_API_ID=...
TG_API_HASH=...
TG_BOT_TOKEN=...
```

`TG_API_ID` и `TG_API_HASH` берутся на https://my.telegram.org. `TG_BOT_TOKEN` выдает BotFather.

3. В `config.yaml` укажите каналы, `owner_chat_id`, товары, шаблон прайса, параметры сторис и время запуска.

Если канал публикует прайс не каждый день, увеличьте окно чтения:

```yaml
telegram:
  lookback_days: 7
```

4. Положите фоновые картинки в `backgrounds/`. Если картинок меньше трех, приложение сгенерирует аккуратные fallback-фоны для демо.

5. Запустите демо без Telegram:

```powershell
python -m app render-demo --config config.yaml
```

6. Запустите полный прогон:

```powershell
python -m app run --config config.yaml
```

7. Запустите ежедневное расписание:

```powershell
python -m app scheduler --config config.yaml
```

Docker-вариант:

```powershell
docker compose up --build
```

Для первого логина Telethon лучше запускать разовый интерактивный прогон, а не scheduler:

```powershell
docker compose run --rm -it telegram-price-monitor python -m app run --config config.yaml --skip-send
```

Когда Telethon спросит `Please enter your phone (or bot token)`, вводите **номер телефона личного Telegram-аккаунта** в формате `+7XXXXXXXXXX`, а не `TG_BOT_TOKEN`. Бот нужен только для отправки результата вам, но читать историю каналов он не может.

Если случайно ввели bot token, удалите созданную сессию и запустите логин заново:

```powershell
Remove-Item .\sessions\telegram.session
docker compose run --rm -it telegram-price-monitor python -m app run --config config.yaml --skip-send
```

Если внутри Docker соединение закрывается на этапе `Connecting to 149.154...`, чаще всего это сеть/VPN/провайдер или режим MTProto-подключения. Попробуйте в `config.yaml`:

```yaml
telegram:
  connection_mode: "tcp_abridged"
```

Если не помогло, варианты для проверки: `tcp_intermediate`, затем `tcp_full`. Также можно попробовать тот же разовый запуск локально без Docker:

```powershell
python -m app run --config config.yaml --skip-send
```

## CLI

```text
python -m app run --config config.yaml
python -m app run --config config.yaml --fixture-messages fixtures/messages.txt --skip-send
python -m app render-demo --config config.yaml
python -m app scheduler --config config.yaml
```

`render-demo` использует fixture-сообщения из `paths.demo_messages_path` и не отправляет результат в Telegram.

## Результаты

После успешного запуска создаются:

- `output/price.txt` — обновленный текст прайса.
- `output/report.md` — короткий отчет по найденным ценам.
- `output/stories/story_1.png`, `story_2.png`, `story_3.png` — готовые сторис 1080x1920.
- `data/prices.sqlite` — история прогонов.

## Архитектура

Пайплайн устроен так:

1. `app.ingest` получает сообщения из Telegram или из fixture-файла.
2. `app.parsing` нормализует текст, сопоставляет aliases с canonical товарами и достает цены.
3. `app.pricing` выбирает минимальную цену конкурента, применяет скидку 500 ₽ и отмечает большие изменения.
4. `app.template` обновляет цены в исходном шаблоне, не меняя остальной текст.
5. `app.story` рендерит 3 премиальные сторис из фоновых картинок.
6. `app.delivery` отправляет результат через Telegram Bot API.
7. `app.storage` сохраняет историю цен в SQLite.

## Telegram stories и userbot

Автопубликация сторис через обычный Bot API недоступна. Вариант через userbot на Telethon/Pyrogram технически возможен, но рискованнее: нужна пользовательская сессия, Telegram может ограничить аккаунт за автоматизацию, а файл сессии нельзя хранить в GitHub. Поэтому MVP безопасно отправляет готовые картинки владельцу, а автопостинг сторис оставлен как отдельное расширение.

## Риски и ограничения

- Каналы должны быть доступны аккаунту, под которым создана Telethon-сессия.
- Если конкурент сильно меняет формат прайса, может потребоваться добавить aliases или усилить парсер.
- Если в сообщении несколько товаров и одна цена без явной строки, парсер использует осторожный fallback и может не сопоставить цену.
- Для красивых эмодзи в сторис может понадобиться указать системный `story.font_path` с подходящим шрифтом.
- `.env`, `*.session`, `output/` и runtime SQLite-файлы не должны попадать в репозиторий.
