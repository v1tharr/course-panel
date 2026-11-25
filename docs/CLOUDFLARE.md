# Cloudflare Tunnel: регистрация и постоянный адрес

Нужен, если вы хотите постоянный https-адрес для Mini App без открытых портов и без своего сертификата. Для разовой проверки хватит Quick Tunnel из README (регистрация не нужна).

Интерфейс Cloudflare меняется, названия пунктов могут отличаться; ориентир — [официальная инструкция](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/).

## 1. Аккаунт

1. Зарегистрируйтесь на <https://dash.cloudflare.com/sign-up> и подтвердите почту.
2. Для Zero Trust (раздел Tunnels) Cloudflare может попросить имя команды и выбрать план. Выбирайте Free. Возможен запрос платёжных данных даже для бесплатного плана; уточняйте это на странице регистрации.

## 2. Домен

Именованному туннелю нужен домен в Cloudflare. Бесплатного домена Cloudflare не выдаёт.

1. Купите домен у любого регистратора (или используйте имеющийся).
2. В панели: **Add a domain** → введите домен → план Free.
3. Cloudflare покажет два сервера имён. Пропишите их у регистратора вместо текущих и дождитесь статуса **Active** (от минут до нескольких часов).

Без домена используйте Quick Tunnel.

## 3. Туннель

1. **Networking → Tunnels → Create a tunnel** (в старом интерфейсе: Zero Trust → Networks → Tunnels). Тип — Cloudflared.
2. Имя: например `course-panel`. **Create Tunnel**.
3. На шаге с установкой выберите Docker. В показанной команде скопируйте **только токен**: длинная строка после `--token` или `install`. Ставить `cloudflared` вручную не нужно: он запустится из `docker-compose.cloudflared.yml`.
4. Вкладка **Routes** → **Add route** → **Published application**:
   - Subdomain: `panel`, Domain: ваш домен;
   - Service URL: `http://app:8000` (`app` — имя сервиса в compose; `localhost` здесь не подойдёт, это был бы сам контейнер `cloudflared`).
5. Сохраните.

## 4. Конфигурация и запуск

В `.env`:

```env
MINI_APP_URL=https://panel.example.com
CLOUDFLARE_TUNNEL_TOKEN=<токен из шага 3>
OWNER_TELEGRAM_ID=<ваш ID>
ALLOWED_MOODLE_HOSTS=moodle.example.edu
DEV_MODE=false
```

```bash
docker compose -f docker-compose.yml -f docker-compose.cloudflared.yml up -d --build
docker compose logs -f cloudflared
```

В логе должно быть «Registered tunnel connection», а в панели статус туннеля **Healthy**. Затем: бот → `/start` → «Открыть Course Panel».

## Безопасность

- Токен туннеля — секрет, как `BOT_TOKEN`. Храните только в `.env`. При утечке пересоздайте туннель.
- Приложение защищено проверкой Telegram ID на бэкенде. Дополнительно Cloudflare Access можно не настраивать: Mini App открывается внутри Telegram и не поддерживает интерактивный вход через почту.
- Порт 8000 в этом режиме наружу не публикуется.

## Если не работает

| Симптом | Проверьте |
| --- | --- |
| Статус туннеля Down / Inactive | `docker compose logs cloudflared`: верный ли токен, есть ли выход в интернет |
| Ошибка 502 / 1033 по адресу | Service URL должен быть `http://app:8000`, контейнер `app` — `healthy` |
| Страница открывается в браузере, а в Telegram пусто | `MINI_APP_URL` совпадает с адресом; контейнер пересоздан после изменения `.env` |
| `403` в приложении | `OWNER_TELEGRAM_ID` не совпадает с вашим ID |
