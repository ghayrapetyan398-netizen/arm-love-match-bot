import asyncio

from app.states import Reg

MENU = ["💘 Знакомства", "❤️ Кому я понравился", "💌 Мои совпадения", "👤 Моя анкета", "⚙️ Настройки"]


async def test_full_registration_saved_in_db(tg, repo):
    await tg.register(1, photos=("a", "b"), interests=("travel", "music", "sport"))
    u = await repo.get_user(1)
    assert u["is_registered"] and u["adult_ok"]
    assert (u["name"], u["age"], u["gender"], u["looking_for"], u["city"], u["lang"]) == ("Ани", 20, "f", "m", "Ереван", "ru")
    assert u["bio"] == "Люблю путешествия, музыку и новые знакомства."
    assert list(u["interests"]) == ["travel", "music", "sport"]
    assert await repo.get_photos(1) == ["a_1", "b_1"]          # largest size file_id, in order
    # main menu reply keyboard with exactly the 5 required buttons
    menu_call = [c for c in tg.session.to(1, "SendMessage") if "Анкета готова" in (c.text or "")][-1]
    assert [b.text for b in tg.buttons(menu_call)] == MENU
    # own card: photo + caption "Имя, возраст, город" + bio + interests
    card = tg.session.last(1, "SendPhoto")
    assert card.photo == "a_1"
    assert card.caption.startswith("<b>Ани, 20, Ереван</b> 🇦🇲")
    assert "Люблю путешествия" in card.caption and "Путешествия" in card.caption and "Спорт" in card.caption
    # no WebApp / URL buttons anywhere
    for c in tg.session.calls:
        for b in tg.buttons(c):
            assert getattr(b, "web_app", None) is None and getattr(b, "url", None) is None


async def test_each_answer_is_persisted_immediately(tg, repo):
    await tg.text(2, "/start")
    await tg.tap(2, "Русский")
    assert (await repo.get_user(2))["lang"] == "ru"
    await tg.tap(2, "Да, мне есть 18")
    await tg.text(2, "Арам")
    await tg.text(2, "25")
    u = await repo.get_user(2)
    assert (u["name"], u["age"], u["is_registered"]) == ("Арам", 25, False)


async def test_under_18_is_rejected(tg, repo):
    await tg.text(3, "/start")
    await tg.tap(3, "Русский")
    await tg.tap(3, "Нет")
    assert "только с 18 лет" in tg.session.texts(3)[-1]
    assert await tg.dp.storage.get_state(_key(tg, 3)) is None


async def test_age_validation(tg, repo):
    await tg.text(4, "/start")
    await tg.tap(4, "Русский")
    await tg.tap(4, "Да, мне есть 18")
    await tg.text(4, "Карина")
    for bad in ("17", "100", "abc", "-5"):
        await tg.text(4, bad)
        assert "от 18 до 99" in tg.session.texts(4)[-1]
    assert (await repo.get_user(4))["age"] is None
    await tg.text(4, "18")
    assert (await repo.get_user(4))["age"] == 18


async def test_name_validation(tg, repo):
    await tg.text(5, "/start")
    await tg.tap(5, "Русский")
    await tg.tap(5, "Да, мне есть 18")
    await tg.text(5, "A")
    assert "от 2 до 30" in tg.session.texts(5)[-1]
    await tg.text(5, "x" * 31)
    assert "от 2 до 30" in tg.session.texts(5)[-1]


async def _go_to_photos(tg, uid):
    await tg.text(uid, "/start")
    await tg.tap(uid, "Русский")
    await tg.tap(uid, "Да, мне есть 18")
    await tg.text(uid, "Лиана")
    await tg.text(uid, "22")
    await tg.tap(uid, "Девушка")
    await tg.tap(uid, "Парней")
    await tg.text(uid, "Гюмри")


async def test_photo_step_requires_photo_and_limits_to_3(tg, repo):
    await _go_to_photos(tg, 6)
    await tg.text(6, "✅ Готово")
    assert "хотя бы одно фото" in tg.session.texts(6)[-1]
    await tg.text(6, "hello")
    assert "отправьте фотографию" in tg.session.texts(6)[-1]
    for p in ("x", "y", "z"):
        await tg.photo(6, p)
    assert await repo.get_photos(6) == ["x", "y", "z"]
    assert await tg.dp.storage.get_state(_key(tg, 6)) == Reg.bio.state


async def test_album_of_three_photos_concurrently(tg, repo):
    await _go_to_photos(tg, 7)
    await asyncio.gather(*(tg.photo(7, f"alb{i}") for i in range(3)))
    assert sorted(await repo.get_photos(7)) == ["alb0", "alb1", "alb2"]
    assert await tg.dp.storage.get_state(_key(tg, 7)) == Reg.bio.state


async def test_interests_require_one(tg, repo):
    await _go_to_photos(tg, 8)
    await tg.photo(8, "q")
    await tg.text(8, "✅ Готово")
    await tg.text(8, "⏭ Пропустить")
    await tg.tap(8, "✅ Готово")
    alerts = [c for c in tg.session.calls if type(c).__name__ == "AnswerCallbackQuery" and c.show_alert]
    assert alerts and "хотя бы один" in alerts[-1].text
    assert not (await repo.get_user(8))["is_registered"]


async def test_registration_state_survives_restart(tg, repo):
    await _go_to_photos(tg, 9)
    await tg.photo(9, "before_restart")
    tg.restart()                                  # new Dispatcher/storage, same PostgreSQL
    await tg.photo(9, "after_restart")
    await tg.text(9, "✅ Готово")
    assert await repo.get_photos(9) == ["before_restart", "after_restart"]


async def test_menu_buttons_during_registration_do_not_break_flow(tg, repo):
    await _go_to_photos(tg, 10)
    await tg.text(10, "💘 Знакомства")
    assert "отправьте фотографию" in tg.session.texts(10)[-1]


async def test_english_ui(tg, repo):
    await tg.register(11, lang="en", name="Anna")
    menu_call = [c for c in tg.session.to(11, "SendMessage") if "profile is ready" in (c.text or "")][-1]
    assert [b.text for b in tg.buttons(menu_call)] == ["💘 Browse", "❤️ Who liked me", "💌 My matches", "👤 My profile", "⚙️ Settings"]
    await tg.text(11, "👤 My profile")
    assert tg.session.last(11, "SendPhoto").caption.startswith("<b>Anna, 20")


def _key(tg, uid):
    from aiogram.fsm.storage.base import StorageKey
    return StorageKey(bot_id=tg.bot.id, chat_id=uid, user_id=uid)


async def test_start_sends_welcome_image_then_language_choice(tg, repo):
    from aiogram.types import FSInputFile
    await tg.text(50, "/start")
    calls = tg.session.to(50, "SendPhoto", "SendMessage")
    assert type(calls[0]).__name__ == "SendPhoto" and isinstance(calls[0].photo, FSInputFile)
    assert "Добро пожаловать" in calls[0].caption
    assert "выберите язык" in calls[1].text and "🇷🇺 Русский" in [b.text for b in tg.buttons(calls[1])]
    cached = await repo.cache_get("welcome_file_id")
    assert cached
    await tg.text(51, "/start")                      # second user: cached file_id, no re-upload
    assert tg.session.to(51, "SendPhoto")[0].photo == cached
