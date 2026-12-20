# 💘 Знакомства Армения — Telegram-бот знакомств (@ArmLoveMatchBot)

Бот знакомств в стиле «Дайвинчика». **Всё происходит только в чате Telegram**: без Mini App, без WebApp-кнопок, без сайтов и ссылок.

## Возможности
- **Регистрация в чате**: приветственная картинка → язык (🇷🇺/🇦🇲/🇬🇧) → подтверждение 18+ → имя → возраст (18–99) → пол → кого искать → город → 1–3 фото → «о себе» → интересы (мультивыбор). Каждый ответ сразу сохраняется в PostgreSQL.
- **Главное меню** (Reply Keyboard): 💘 Знакомства · ❤️ Кому я понравился · 💌 Мои совпадения · 👤 Моя анкета · ⚙️ Настройки.
- **Анкета** = фото + подпись «Имя, возраст, город», описание, интересы. Inline-кнопки ❤️ Нравится / 👎 Не нравится / ➡️ Следующая анкета, листание фото ◀️ 1/3 ▶️, ⚠️ Пожаловаться.
- **Подбор**: по полу и предпочтениям обеих сторон, без себя и уже оценённых, сначала свой город и близкий возраст. «Следующая» вернётся через 12 ч.
- **Лайки**: сохраняются, получатель анонимно узнаёт «Вы кому-то понравились», смотрит лайкнувших и отвечает взаимностью.
- **Взаимная симпатия**: «❤️ У вас взаимная симпатия! Вы понравились друг другу.» обоим + кнопка 💬 Написать.
- **Переписка через бота**: текст пересылается от имени бота (аккаунт скрыт), кнопки «Ответить», «Выйти из чата», «📎 Поделиться username» (с подтверждением).
- **Настройки**: изменить любое поле, язык, скрыть/показать анкету, удалить анкету. Блокировка и жалобы (3 жалобы → автобан, уведомление админу).
- **Админ** (ADMIN_ID): `/profiles` (просмотр всех анкет с баном/разбаном), `/stats`, `/ban <id>`, `/unban <id>`.

## Надёжность
- Состояния диалогов (FSM) хранятся в PostgreSQL — регистрация и чат не теряются при перезапуске.
- Повторы с backoff при сетевых ошибках Telegram / flood control; повторы при обрывах БД; ожидание БД при старте.
- Глобальный обработчик ошибок; журналы в stdout + `logs/bot.log`, `logs/bot_errors.log` (ротация).
- Heartbeat каждые 30 с (таблица `heartbeat` + файл для Docker HEALTHCHECK).
- **Мониторинг**: отдельный сервис `monitor` проверяет getMe, свежесть heartbeat (бот завис/упал), доступность БД, CPU/RAM/диск и шлёт алерты админу в Telegram (+ сообщение о восстановлении). Внутри бота — дополнительный монитор ресурсов.
- **Резервные копии**: ежедневный `pg_dump` (03:00 по Еревану), файл приходит админу в Telegram; в docker-compose ещё и в `./backups` с хранением 7 дней. Восстановление: `scripts/restore.sh`.

## Где работает сейчас — Railway
Проект `dating-bot`, окружение `production`:
| Сервис | Что делает | Политика |
|---|---|---|
| `bot` | `python -m app` (long polling) | restart ALWAYS |
| `monitor` | `python -m app.monitor` | restart ALWAYS |
| `backup` | `python -m app.backup`, cron `0 23 * * *` UTC (= 03:00 Ереван) | cron |
| `Postgres` | управляемая PostgreSQL 18 с томом | — |

Обновить код: `railway up --service bot` (и `monitor`, `backup` — тот же код). Логи: `railway logs --service bot`.
Переменные: `BOT_TOKEN`, `ADMIN_ID`, `DATABASE_URL=${{Postgres.DATABASE_URL}}`, `TZ`.

## Альтернатива — свой VPS (Ubuntu 22.04/24.04)
```bash
git clone <repo> dating-bot && cd dating-bot
./deploy.sh          # установит Docker, создаст .env — заполните его
nano .env            # BOT_TOKEN, ADMIN_ID, POSTGRES_PASSWORD
./deploy.sh          # соберёт и запустит: db, bot, monitor, backup, autoheal
```
Все контейнеры с `restart: always`, Docker включён в автозагрузку — после перезагрузки сервера бот поднимется сам. `autoheal` перезапускает зависший бот (unhealthy).

## Разработка и тесты
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/dating_test scripts/run_tests.sh
```
Тесты гоняют настоящий aiogram Dispatcher и настоящую PostgreSQL; подменён только транспорт Telegram (`tests/fake_telegram.py`).
Картинка приветствия генерируется `python scripts/make_welcome.py` → `app/assets/welcome.jpg` (file_id кэшируется в БД после первой загрузки).

## Структура
```
app/            код бота (handlers/, repo.py — SQL, fsm_storage.py, monitor.py, backup.py, texts.py — ru/hy/en)
migrations/     SQL-миграции (применяются автоматически при старте)
tests/          pytest
scripts/        make_welcome.py, restore.sh, run_tests.sh
Dockerfile, docker-compose.yml, deploy.sh, .env.example
```
