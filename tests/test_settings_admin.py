from tests.conftest import ADMIN_ID


async def test_my_profile_shows_card(tg, repo):
    await tg.register(1, photos=("a", "b"))
    tg.session.clear()
    await tg.text(1, "👤 Моя анкета")
    card = tg.session.last(1, "SendPhoto")
    assert card.photo == "a_1" and "📷 1/2" in [b.text for b in tg.buttons(card)]


async def test_edit_bio_from_settings(tg, repo):
    await tg.register(1)
    await tg.text(1, "⚙️ Настройки")
    await tg.tap(1, "📝 Описание")
    await tg.text(1, "Новое описание")
    assert (await repo.get_user(1))["bio"] == "Новое описание"
    assert "Сохранено" in " ".join(tg.session.texts(1)[-3:])
    assert await tg.dp.storage.get_state(_key(tg, 1)) is None


async def test_edit_photos_and_city(tg, repo):
    await tg.register(1, photos=("a",))
    await tg.text(1, "⚙️ Настройки")
    await tg.tap(1, "📷 Фото")
    await tg.photo(1, "n1")
    await tg.photo(1, "n2")
    await tg.text(1, "✅ Готово")
    assert await repo.get_photos(1) == ["n1", "n2"]
    await tg.text(1, "⚙️ Настройки")
    await tg.tap(1, "🏙 Город")
    await tg.text(1, "Ванадзор")
    u = await repo.get_user(1)
    assert u["city"] == "Ванадзор" and u["city_norm"] == "ванадзор"


async def test_change_language(tg, repo):
    await tg.register(1)
    await tg.text(1, "⚙️ Настройки")
    await tg.tap(1, "🌐 Язык")
    await tg.tap(1, "English")
    assert (await repo.get_user(1))["lang"] == "en"
    await tg.text(1, "💘 Browse")
    assert any("No more matching" in x for x in tg.session.texts(1))


async def test_pause_resume_delete(tg, repo):
    await tg.register(1, gender="m", looking="f")
    await tg.register(2, gender="f", looking="m")
    await tg.text(2, "⚙️ Настройки")
    await tg.tap(2, "⏸ Скрыть анкету")
    assert not (await repo.get_user(2))["is_active"]
    assert await repo.next_candidate(1) is None
    await tg.tap(2, "▶️ Показать анкету")
    assert (await repo.get_user(2))["is_active"]
    await repo.rate(1, 2, 1)
    await tg.text(2, "⚙️ Настройки")
    await tg.tap(2, "🗑 Удалить анкету")
    await tg.tap(2, "🗑 Да, удалить")
    assert await repo.get_user(2) is None
    assert await repo.pool.fetchval("SELECT count(*) FROM likes") == 0
    assert await repo.get_photos(2) == []


async def test_report_and_autoban(tg, repo):
    await tg.register(10, gender="f", looking="m", name="Спамер")
    for uid in (1, 2, 3):
        await tg.register(uid, gender="m", looking="f")
        await tg.text(uid, "💘 Знакомства")
        await tg.tap(uid, "⚠️ Пожаловаться")
        await tg.tap(uid, "Спам")
        assert "Жалоба отправлена" in tg.session.texts(uid)[-1]
    assert (await repo.get_user(10))["is_banned"]
    admin = tg.session.texts(ADMIN_ID)
    assert any("Жалоба" in x for x in admin) and any("автоматически заблокирован" in x for x in admin)
    await tg.text(10, "💘 Знакомства")
    assert "заблокирован" in tg.session.texts(10)[-1]


async def test_admin_commands(tg, repo):
    await tg.register(1)
    await tg.text(1, "/stats")
    assert not any("Статистика" in x for x in tg.session.texts(1))
    await tg.text(ADMIN_ID, "/stats")
    assert "Статистика" in tg.session.texts(ADMIN_ID)[-1] and "анкет: 1" in tg.session.texts(ADMIN_ID)[-1]
    await tg.text(ADMIN_ID, "/ban 1")
    assert (await repo.get_user(1))["is_banned"]
    await tg.text(ADMIN_ID, "/unban 1")
    assert not (await repo.get_user(1))["is_banned"]


async def test_unregistered_user_gets_prompt(tg, repo):
    await tg.text(77, "привет")
    assert "/start" in tg.session.texts(77)[-1]
    await tg.text(77, "💘 Знакомства")
    assert "/start" in tg.session.texts(77)[-1]


async def test_error_handler_reports_and_keeps_working(tg, repo, monkeypatch):
    await tg.register(1)
    orig = repo.next_candidate

    async def boom(uid):
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(repo, "next_candidate", boom)
    await tg.text(1, "💘 Знакомства")
    assert "Произошла ошибка" in tg.session.texts(1)[-1]
    monkeypatch.setattr(repo, "next_candidate", orig)
    await tg.text(1, "💘 Знакомства")
    assert "закончились" in tg.session.texts(1)[-1]


def _key(tg, uid):
    from aiogram.fsm.storage.base import StorageKey
    return StorageKey(bot_id=tg.bot.id, chat_id=uid, user_id=uid)
