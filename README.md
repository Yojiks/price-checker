# Telegram Price Monitor

Этот проект автоматически следит за ценами конкурентов в Telegram-каналах и помогает обновлять ваш прайс.

Что он делает:

- читает Telegram-каналы конкурентов;
- ищет нужные товары и цены;
- выбирает минимальную цену конкурента;
- считает вашу цену со скидкой от конкурента;
- обновляет текстовый прайс;
- делает 3 картинки для сторис;
- отправляет прайс, отчет и картинки владельцу в Telegram;
- при включенной настройке публикует сторис в Telegram-аккаунт;
- дает админ-бота с кнопками для настройки.

## Что Нужно

- Docker Desktop.
- Telegram-аккаунт, который видит каналы конкурентов.
- Telegram-бот от BotFather.
- `TG_API_ID` и `TG_API_HASH` с сайта https://my.telegram.org.
- Фоновые картинки в папке `backgrounds/`.

## Запуск С Нуля

1. Склонируйте проект:

```powershell
git clone https://github.com/Yojiks/price-checker.git
cd price-checker
```

2. Создайте рабочие файлы настроек:

```powershell
Copy-Item .env.example .env
Copy-Item config.example.yaml config.yaml
```

3. Заполните `.env`:

```text
TG_API_ID=123456
TG_API_HASH=ваш_api_hash
TG_BOT_TOKEN=токен_бота_от_BotFather
```

`TG_API_ID` и `TG_API_HASH` берутся на https://my.telegram.org в разделе **API development tools**.  
`TG_BOT_TOKEN` выдает BotFather (@BotFather) после создания бота.

4. Настройте `config.yaml`.

Самое важное:

- `telegram.channels` — каналы конкурентов, например `@shop_name`;
- `telegram.owner_chat_id` — ваш Telegram ID;
- `products` — товары, aliases и стоп-слова;
- `price_template` — ваш текст прайса;
- `schedule.time` — время ежедневного запуска;
- `story.auto_post_enabled` — публиковать ли сторис автоматически.

Ваш `owner_chat_id` можно узнать через бота `@userinfobot`: отправьте ему любое сообщение и скопируйте `Id`.

5. Положите фоновые картинки в папку `backgrounds/`.

Лучше добавить минимум 3 картинки. Из них будут делаться сторис 1080x1920.

6. Соберите Docker-образ:

```powershell
docker compose build
```

7. Один раз войдите в Telegram-аккаунт для чтения каналов:

```powershell
docker compose run --rm -it telegram-price-monitor python -m app run --config config.yaml --skip-send --skip-story-post
```

Когда появится вопрос `Please enter your phone (or bot token)`, введите **номер телефона личного Telegram-аккаунта**, например `+7XXXXXXXXXX`.

Не вводите туда токен бота. Бот не умеет читать историю каналов и не умеет публиковать сторис от вашего аккаунта.

После входа создастся файл сессии в папке `sessions/`.

8. Запустите проект:

```powershell
docker compose up --build
```

Если хотите запустить в фоне:

```powershell
docker compose up --build -d
```

Остановить:

```powershell
docker compose down
```

## Как Пользоваться

После запуска работают два процесса:

- `telegram-price-monitor` — ежедневно запускает поиск цен по расписанию.
- `telegram-admin-bot` — бот с кнопками для настройки.

Откройте вашего Telegram-бота и отправьте:

```text
/start
```

Через кнопки можно:

- запустить поиск цен прямо сейчас;
- изменить ручную цену товара;
- добавить слова для поиска товара;
- добавить стоп-слова;
- добавить канал конкурента;
- изменить период поиска цен;
- изменить скидку от конкурента;
- изменить порог предупреждения;
- настроить вид сторис;
- включить или выключить автопостинг сторис;
- изменить время ежедневного запуска.

## Автопостинг Сторис

Обычный Telegram-бот не умеет публиковать сторис. Поэтому публикация сторис делается через Telethon-сессию личного Telegram-аккаунта.

Включение в `config.yaml`:

```yaml
story:
  auto_post_enabled: true
  auto_post_period_hours: 24
  auto_post_privacy: "contacts"
  auto_post_caption: ""
  auto_post_noforwards: true
  auto_post_count: 1
  auto_post_order: "random"
  auto_post_delay_seconds: 20
```

Варианты `auto_post_privacy`:

- `all` — всем;
- `contacts` — контактам;
- `close_friends` — близким друзьям;
- `nobody` — никому, удобно для теста.

Если `auto_post_enabled: true`, то после генерации сторис они публикуются автоматически. Это работает и при запуске по расписанию, и при нажатии кнопки “Запустить поиск цен сейчас”.

`auto_post_count` — сколько сторис публиковать за один запуск. Для аккаунта без Telegram Premium поставьте `1`.

`auto_post_order` — какие сторис выбирать:

- `1`, `2`, `3` — всегда публиковать конкретную картинку;
- `ordered` или `по-порядку` — брать первые N сторис по порядку;
- `random` или `рандомно` — каждый запуск выбирать случайные N сторис.

`auto_post_delay_seconds` — пауза между сторис. Если Telegram не дает выложить 3 картинки подряд, поставьте 30-60 секунд. Если Telegram сам попросит подождать, приложение подождет и повторит публикацию.

Для тестового запуска без публикации сторис:

```powershell
docker compose run --rm telegram-price-monitor python -m app run --config config.yaml --skip-story-post
```

## Где Смотреть Результат

После запуска появляются файлы:

- `output/price.txt` — обновленный прайс;
- `output/report.md` — отчет по найденным ценам;
- `output/stories/story_1.png` — сторис;
- `output/stories/story_2.png` — сторис;
- `output/stories/story_3.png` — сторис;
- `data/prices.sqlite` — история запусков.

Также бот отправит владельцу:

- обновленный прайс;
- отчет;
- 3 картинки сторис.

## Важные Моменты

- `config.yaml` и `.env` не нужно отправлять в GitHub.
- Папку `sessions/` тоже нельзя отправлять в GitHub. В ней лежит вход в Telegram-аккаунт.
- Каналы конкурентов должны быть доступны тому Telegram-аккаунту, которым вы вошли через Telethon.
- Если канал приватный, аккаунт должен быть участником этого канала.
- Если парсер не нашел товар, добавьте aliases через админ-бота.
- Если товар срабатывает ошибочно, добавьте стоп-слово в `exclude_aliases`.
- Если включен автопостинг сторис, сторис публикуются от вашего личного Telegram-аккаунта.
- Telegram может ограничивать аккаунты за слишком частую автоматизацию. Для теста лучше использовать аккуратно.
- Если нужно проверить без отправки владельцу и без сторис:

```powershell
docker compose run --rm telegram-price-monitor python -m app run --config config.yaml --skip-send --skip-story-post
```

## Частые Проблемы

**Ввел токен бота вместо телефона при первом входе**

Удалите сессию и войдите заново:

```powershell
Remove-Item .\sessions\telegram.session
docker compose run --rm -it telegram-price-monitor python -m app run --config config.yaml --skip-send --skip-story-post
```

**Не читаются каналы**

Проверьте:

- аккаунт вступил в канал;
- канал правильно указан в `telegram.channels`;
- вход через Telethon сделан личным аккаунтом, не ботом.

**Сторис не публикуются**

Проверьте:

- `story.auto_post_enabled: true`;
- первая авторизация сделана личным аккаунтом;
- в отчете нет ошибки автопостинга;
- если нет Telegram Premium, стоит `story.auto_post_count: 1`;
- для теста можно поставить `auto_post_privacy: "nobody"`.
