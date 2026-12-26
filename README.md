# Course Panel

Независимый self-hosted клиент для Moodle™ в виде Telegram Mini App. Общего сервера, общего бота и телеметрии нет: каждый поднимает свой экземпляр через Docker Compose, данные остаются у владельца.

- **Стек:** React + TypeScript + Vite · FastAPI · SQLite · aiogram 3 · Docker Compose.
- **Один контейнер:** HTTP API, Telegram-бот, планировщик и опрос уведомлений работают в одном процессе.
- **Доступ:** белый список Telegram ID (`ALLOWED_TELEGRAM_IDS`), у каждого пользователя своё подключение к Moodle.

> Moodle™ — товарный знак Moodle Pty Ltd. Проект не связан с Moodle Pty Ltd и не одобрен ею.

## Возможности

- **Сообщения:** диалоги, история, поиск людей (включая тех, кого нет в контактах), черновики, отложенная отправка на сервере (работает при закрытом Telegram, без автоповторов при таймауте).
- **Уведомления:** лента уведомлений Moodle (отметка прочитанным, свайп, скрытие внутри Mini App) и опциональные короткие пуши в чат бота.
- **Мои курсы:** список курсов с прогрессом, быстрый просмотр заданий и материалов со ссылками в браузер, поиск по каталогу, запись (в том числе по кодовому слову) и отписка, закрепление сверху и синхронизация скрытых курсов с Moodle.
- **Оценки:** сводная таблица по курсам и детализация по отдельным заданиям/тестам.
- **Бот и интерфейс:** светлая и тёмная тема, скрытие ненужных разделов на сервере (`DISABLED_MODULES`) и в профиле, быстрые команды бота `/unread`, `/grades`, `/help`, `/id`.

## Быстрый старт (демо без Telegram)

```bash
cp .env.example .env
# укажите DEV_MODE=true, остальное можно оставить пустым
docker compose up --build
```

Откройте `http://localhost:8000` → **«Открыть демо с тестовыми данными»**.  
`DEV_MODE=true` отключает проверку подписи Telegram — не включайте его на публичном сервере.

### Локально без Docker

```bash
# бэкенд
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
DEV_MODE=true ENCRYPTION_KEY=dev uvicorn app.main:app --reload --port 8000

# фронтенд (/api проксируется на :8000)
cd frontend && npm install && npm run dev
```

Тесты: `cd backend && python -m pytest -q` (30 тестов).

## Развёртывание для себя

1. Создайте своего бота у [@BotFather](https://t.me/BotFather) (`/newbot`) и возьмите `BOT_TOKEN`. Иконка бота — `frontend/public/icon-512.png`.
2. Скопируйте `.env.example` в `.env` и заполните:
   ```env
   BOT_TOKEN=
   MINI_APP_URL=https://panel.example.com
   ALLOWED_TELEGRAM_IDS=         # ID через запятую (узнать: /id у бота)
   ENCRYPTION_KEY=               # 32+ случайных символа
   ALLOWED_MOODLE_HOSTS=moodle.example.edu
   DEV_MODE=false
   ```
   При необходимости можно отключить разделы для всех пользователей через `DISABLED_MODULES=courses,grades,notifications` (по умолчанию включено всё).
3. Поднимите контейнер с HTTPS (Telegram открывает Mini App только по `https://`):
   - **VDS + Caddy:** задайте `DOMAIN=panel.example.com` в `.env` и запустите:
     ```bash
     docker compose -f docker-compose.yml -f docker-compose.caddy.yml up -d --build
     ```
   - **Cloudflare Tunnel (без открытых портов):** см. [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md) (`docker-compose.cloudflared.yml`) или разовый `cloudflared tunnel --url http://localhost:8000`.
4. Откройте бота → `/start` → **«Открыть Course Panel»** и подключите аккаунт Moodle. Пароль используется один раз для получения токена и нигде не сохраняется.

Если `api.telegram.org` недоступен напрямую, укажите собственный `TELEGRAM_PROXY` (`http://` или `socks5://`). Прокси применяется только к Bot API, запросы к Moodle идут напрямую.

## Совместимость и данные

Приложение работает через штатные мобильные веб-сервисы Moodle (`/login/token.php` и `/webservice/rest/server.php`). Набор доступных функций зависит от настроек конкретного сервера Moodle (если часть методов закрыта ролью, приложение сообщает об этом).

- **Пароль Moodle:** не сохраняется.
- **Токен Moodle:** хранится в SQLite (`./data/app.db`), зашифрован Fernet (`ENCRYPTION_KEY`).
- **Переписка, курсы, оценки:** запрашиваются из Moodle по требованию и в БД не пишутся (для модулей курса используется короткий per-user кэш в памяти).
- **В SQLite хранятся:** зашифрованный токен, очередь отложенных сообщений, скрытые уведомления, закреплённые/скрытые курсы и настройки уведомлений.

Правовые заметки (торговые марки, 152-ФЗ, правила вуза) — в [docs/LEGAL.md](docs/LEGAL.md).

## Структура

```text
backend/app/        main.py · api.py · auth.py · bot.py · db.py · worker.py · notifier.py · service.py · crypto.py · config.py
backend/app/moodle/ base.py · models.py · rest.py · mock.py · urlcheck.py · errors.py
backend/tests/      30 тестов (API, очередь, уведомления, курсы/оценки, шифрование, подпись)
frontend/src/       App.tsx · api.ts · tg.ts · components.tsx · styles.css · screens/{Connect,Home,Messages,Chat,Notifications,Courses,Grades,Profile}.tsx
docs/               CLOUDFLARE.md · LEGAL.md
```

## Лицензия

MIT — см. [LICENSE](LICENSE).
