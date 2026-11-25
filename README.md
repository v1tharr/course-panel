# Course Panel

**Независимый клиент для Moodle™.** Telegram Mini App для личных сообщений: диалоги, история, ответы и отложенная отправка, которая работает при закрытом Telegram.

Код открыт, каждая установка — личная. Общего бэкенда, общего бота, прокси и телеметрии нет: всё работает на вашем сервере, данные остаются у вас.

- Стек: React + TypeScript + Vite · FastAPI · SQLite · aiogram 3 · Docker Compose.
- Один процесс: API, бот и воркер очереди.
- Одна установка обслуживает **один Telegram ID** и **один аккаунт Moodle**.

> Moodle™ является товарным знаком Moodle Pty Ltd. Этот проект не связан с Moodle Pty Ltd и не одобрен ею. Название проекта не содержит чужих торговых марок; «Moodle» используется только для описания совместимости.

## Модель распространения

Публичного бота нет. Каждый пользователь:

1. создаёт **своего** бота у [@BotFather](https://t.me/BotFather);
2. разворачивает **свою** копию через Docker Compose на своём сервере;
3. указывает свой Telegram ID — единственный, кому доступно приложение.

Так токены, переписка и очередь не покидают экземпляр владельца. Проверка Telegram ID выполняется на бэкенде: чужой ID получает `403`, поддельная подпись — `401`.

Чего приложение не делает: не отправляет данные на сторонние серверы, не содержит аналитики и crash-репортов, не проксирует чужой трафик. Переписка видна только внутри Mini App; в чат бота уходят нейтральные уведомления без имени отправителя и текста.

## Быстрый старт (демо-данные, без Telegram)

```bash
cp .env.example .env
# в .env: DEV_MODE=true, остальное можно оставить пустым
docker compose up --build
```

Откройте http://localhost:8000 → **«Открыть демо с тестовыми данными»**.

`DEV_MODE=true` отключает проверку подписи Telegram и включает демо. **Никогда не включайте на публичном хосте.**

### Без Docker

```bash
# терминал 1 — бэкенд
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
DEV_MODE=true ENCRYPTION_KEY=dev uvicorn app.main:app --reload --port 8000

# терминал 2 — фронтенд с горячей перезагрузкой (/api проксируется на :8000)
cd frontend && npm install && npm run dev      # http://localhost:5173
```

Тесты: `cd backend && python -m pytest -q`.

## Развёртывание для себя (Docker Compose)

1. **Бот.** [@BotFather](https://t.me/BotFather) → `/newbot` → имя и username на свой вкус. Заберите `BOT_TOKEN`.
2. **Иконка бота.** `/setuserpic` в BotFather → файл `frontend/public/icon-512.png` из репозитория (512×512).
3. **Конфигурация.** `cp .env.example .env` и заполните:
   ```env
   BOT_TOKEN=
   MINI_APP_URL=https://panel.example.com
   OWNER_TELEGRAM_ID=            # ваш ID из @userinfobot
   ENCRYPTION_KEY=               # 32+ случайных символа
   ALLOWED_MOODLE_HOSTS=moodle.example.edu
   DEV_MODE=false
   ```
4. **HTTPS-адрес.** Telegram открывает Mini App только по https. Выберите способ хостинга из раздела ниже и впишите итоговый адрес в `MINI_APP_URL`.
5. **Кнопка в боте.** Бот сам ставит кнопку меню «Course Panel». Дополнительно: `/setmenubutton` в BotFather. Затем `/start` → «Открыть Course Panel».
6. **Проверка.** Откройте приложение из Telegram, введите адрес Moodle, логин и пароль. Пароль используется один раз для получения токена и не сохраняется.

## Способы хоста

Адрес нужен устройству, на котором открыт Telegram, а не только контейнеру. `TELEGRAM_PROXY` относится к другому: он нужен боту, чтобы достучаться до Bot API. Для открытия Mini App прокси не помогает.

| Способ | Когда подходит | Адрес | Нужен домен |
| --- | --- | --- | --- |
| **A. Локально (WSL 2 + Docker Desktop) + Cloudflare Quick Tunnel** | проверка и личное использование, пока включён ПК | случайный, меняется при каждом запуске туннеля | нет |
| **B. Локально или VDS + именованный Cloudflare Tunnel** | постоянный адрес без открытых портов и без своего сертификата | постоянный | да, домен в Cloudflare |
| **C. VDS + Caddy** | продакшен на сервере с публичным IP | постоянный | да |

Во всех способах: `DEV_MODE=false`, заполнены `OWNER_TELEGRAM_ID` и `ALLOWED_MOODLE_HOSTS`. Иначе адрес в интернете окажется без защиты.

### A. Локально + Quick Tunnel

Подходит для теста и личного использования. Приложение доступно, пока работают ПК, Docker и `cloudflared`. Cloudflare не гарантирует аптайм Quick Tunnel; регистрация не нужна.

1. Установите [`cloudflared`](https://developers.cloudflare.com/tunnel/downloads/) (в WSL или на Windows).
2. Поднимите приложение: `docker compose up -d --build`. Проверьте http://localhost:8000.
3. В отдельном терминале: `cloudflared tunnel --url http://localhost:8000`. В выводе будет адрес вида `https://<случайное-имя>.trycloudflare.com`.
4. Впишите его в `MINI_APP_URL` и пересоздайте контейнер: `docker compose up -d --force-recreate`. Бот при старте сам обновит кнопку меню.
5. Откройте бота → `/start` → «Открыть Course Panel».

Ограничения: адрес меняется при каждом перезапуске `cloudflared`, и тогда шаг 4 нужно повторить. Любой, кто знает адрес, может открыть страницу; данные защищены проверкой Telegram ID на бэкенде. Если `trycloudflare.com` недоступен у вас или у провайдера на устройстве с Telegram, используйте способ C.

### B. Именованный Cloudflare Tunnel (постоянный адрес)

Нужны аккаунт Cloudflare и домен, подключённый к Cloudflare. Пошагово — в [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md). Кратко:

1. В панели Cloudflare создайте туннель и скопируйте его токен.
2. Добавьте маршрут: ваш поддомен → `http://app:8000`.
3. В `.env`: `CLOUDFLARE_TUNNEL_TOKEN=...` и `MINI_APP_URL=https://panel.example.com`.
4. Запуск:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.cloudflared.yml up -d --build
   ```

В этом режиме порт приложения наружу не публикуется: трафик идёт только через туннель. Для `cloudflared` в контейнере прокси `TELEGRAM_PROXY` не применяется; доступность серверов Cloudflare с вашей сети проверьте отдельно.

### C. VDS + Caddy

DNS-запись A на сервер, `DOMAIN=panel.example.com` в `.env`, затем:

```bash
docker compose -f docker-compose.yml -f docker-compose.caddy.yml up -d --build
```

Caddy сам получает сертификат. Если у вас уже есть nginx, проксируйте на `127.0.0.1:8000`.

### Прокси для Telegram

Если `api.telegram.org` недоступен напрямую:

```env
TELEGRAM_PROXY=http://host.docker.internal:12334
```

В контейнере `127.0.0.1` — это сам контейнер, поэтому прокси на хосте адресуется как `host.docker.internal` (в compose уже есть `extra_hosts`). Прокси на Windows должен слушать не только `127.0.0.1` (например `0.0.0.0`), а брандмауэр — пропускать порт. Поддерживаются `http://` и `socks5://`. Прокси применяется только к Bot API, запросы к Moodle идут напрямую. Прокси ваш собственный: в проекте нет общего прокси.

## Совместимость с Moodle

Подключение идёт через мобильные веб-сервисы Moodle (`/login/token.php` + `/webservice/rest/server.php`):

- `core_message_get_conversations`
- `core_message_get_conversation_messages` (фолбэк на `core_message_get_messages`)
- `core_message_send_messages_to_conversation` (фолбэк на `core_message_send_instant_messages`)

**Совместимость зависит от настроек конкретного сервера.** Администратор вуза может отключить мобильный веб-сервис, личные сообщения или отдельные функции для роли студента, разрешить только SSO, включить обязательное согласие с политикой сайта или ограничения по IP. Приложение показывает причину отказа, но обойти настройки сервера не может.

**Допустимость использования стороннего клиента определяется правилами вашего вуза** и договором на использование Moodle. Уточните это у администрации до начала работы. Проект не помогает обходить ограничения и не выдаёт себя за официальное приложение.

**Личное развёртывание само по себе не гарантирует соблюдение 152-ФЗ** — подробности в [docs/LEGAL.md](docs/LEGAL.md).

Проверено на уровне протокола и тестов с mock-клиентом. Реальная переписка на конкретном Moodle прогоняется владельцем при первом подключении — это первый шаг после развёртывания.

## Данные и приватность

| Что | Где |
| --- | --- |
| Пароль Moodle | не сохраняется нигде |
| Токен Moodle | SQLite, зашифрован Fernet (`ENCRYPTION_KEY`) |
| Очередь отложенных (текст, время) | SQLite на вашем сервере |
| Переписка | запрашивается из Moodle по требованию, в базу не пишется |
| Логи | без токенов, без текстов сообщений |

SQLite: `./data/app.db` (том `./data:/data`). Бэкап — копия `app.db`, `app.db-wal`, `app.db-shm` при остановленном контейнере. Смена `ENCRYPTION_KEY` делает старые токены нечитаемыми.

Уведомления в чат бота содержат только факт сбоя отложенной отправки. Имя собеседника и текст в Telegram не отправляются.

## Переменные окружения

Все переменные с комментариями — в [.env.example](.env.example). Секреты только в `.env`, он в `.gitignore`.

## Как устроено

- **Клиент Moodle** — единый интерфейс (`backend/app/moodle/base.py`). API и воркер используют одни методы; демо (`mock.py`) реализует тот же интерфейс, поэтому тестовый режим подменяется без правок остального кода.
- **Очередь** — статусы `pending → sending → sent`, ошибки `failed_auth`, `failed`, `unknown_result`. Воркер забирает задание атомарным `UPDATE … RETURNING`.
- **Без автоповторов.** При тайм-ауте (`unknown_result`) и истёкшем доступе сообщение не отправляется повторно само: пользователь выбирает «Сообщение дошло» или «Отправить ещё раз». Задание, зависшее в отправке при падении процесса, тоже уходит в `unknown_result` — чтобы не создать дубль.
- **Авторизация** — подпись `initData` проверяется на сервере, доступ привязан к `OWNER_TELEGRAM_ID`, хосты Moodle ограничены белым списком.

## Структура

```
backend/app/        main.py · api.py · auth.py · db.py · worker.py · bot.py · service.py · crypto.py · config.py
backend/app/moodle/ base.py (интерфейс) · rest.py · mock.py · urlcheck.py · errors.py
backend/tests/      13 тестов: подпись, шифрование, очередь, состояния ошибок, API, проверка владельца
frontend/src/       App.tsx · api.ts · screens/{Connect,Home,Messages,Chat,Profile}.tsx · styles.css
frontend/public/    icon.svg · icon-512.png (иконка бота)
docs/LEGAL.md       торговые марки, 152-ФЗ, self-hosted
docs/CLOUDFLARE.md  регистрация в Cloudflare и именованный туннель
```

## Лицензия

MIT — см. [LICENSE](LICENSE). Товарные знаки Moodle™ и Telegram принадлежат их владельцам и лицензией не покрываются.
