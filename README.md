# Course Panel

Self-hosted Telegram Mini App для Moodle. API, бот, планировщик и опрос уведомлений работают в одном Docker-контейнере; доступ открыт только для указанных Telegram ID, у каждого пользователя своё подключение к Moodle.

Стек: React + TypeScript + Vite, FastAPI, SQLite, aiogram 3, Docker Compose.

## Что умеет

- Личные сообщения, поиск людей (включая non-contacts), черновики и отложенная отправка на сервере (работает при закрытом Telegram, без автоповторов при таймауте).
- Лента уведомлений Moodle (отметка прочитанным, свайп, скрытие) и пуши в чат бота.
- Курсы: прогресс, просмотр заданий и материалов со ссылками в браузер, поиск по каталогу, запись (в том числе по кодовому слову) и отписка, закрепление сверху и синхронизация скрытых курсов с Moodle.
- Оценки: сводная таблица и детализация по отдельным заданиям и тестам.
- Светлая/тёмная тема, отключение ненужных разделов через `DISABLED_MODULES` или в профиле, быстрые команды бота `/unread`, `/grades`, `/help`, `/id`.

## Демо без Telegram

```bash
cp .env.example .env
# в .env задайте DEV_MODE=true, остальное можно не заполнять
docker compose up --build
```

Откройте `http://localhost:8000` → «Открыть демо с тестовыми данными». На публичном сервере `DEV_MODE` всегда должен быть `false`.

Локально без Docker:

```bash
# бэкенд
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
DEV_MODE=true ENCRYPTION_KEY=dev uvicorn app.main:app --reload --port 8000

# фронтенд (/api проксируется на :8000)
cd frontend && npm install && npm run dev
```

Тесты: `cd backend && python -m pytest -q` (30 тестов).

## Развёртывание

1. Создайте бота у [@BotFather](https://t.me/BotFather) (`/newbot`) и заберите `BOT_TOKEN` (иконка — `frontend/public/icon-512.png`).
2. Заполните `.env` на основе `.env.example`:
   ```env
   BOT_TOKEN=
   MINI_APP_URL=https://panel.example.com
   ALLOWED_TELEGRAM_IDS=         # Telegram ID через запятую (узнать: /id у бота)
   ENCRYPTION_KEY=               # 32+ случайных символа
   ALLOWED_MOODLE_HOSTS=moodle.example.edu
   DEV_MODE=false
   ```
   Опционально: `DISABLED_MODULES=courses,grades,notifications` (скрыть разделы для всех) и `TELEGRAM_PROXY` (`http://` или `socks5://`, применяется только к Bot API).
3. Запустите с HTTPS:
   - VDS + Caddy (`DOMAIN=panel.example.com` в `.env`):
     ```bash
     docker compose -f docker-compose.yml -f docker-compose.caddy.yml up -d --build
     ```
   - Cloudflare Tunnel: см. [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md).
4. Откройте бота → `/start` → «Открыть Course Panel» и войдите в Moodle.

## Как хранятся данные и ограничения

Клиент ходит в штатный мобильный REST API Moodle (`/login/token.php` и `/webservice/rest/server.php`). На сервере Moodle должен быть включён мобильный веб-сервис (`enablemobilewebservice`), иначе вход по токену будет недоступен.

Пароль используется один раз для получения токена и нигде не сохраняется. В `./data/app.db` хранятся зашифрованный Fernet-ключом токен, очередь отложенных сообщений, настройки уведомлений, скрытые уведомления и закреплённые/скрытые курсы. Переписка, курсы и оценки запрашиваются напрямую из Moodle по требованию.

## Лицензия

MIT — см. [LICENSE](LICENSE).
