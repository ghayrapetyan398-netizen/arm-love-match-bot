from app.callbacks import AdmCb
from tests.conftest import ADMIN_ID


async def test_profiles_empty(tg, repo):
    await tg.text(ADMIN_ID, "/profiles")
    assert tg.session.texts(ADMIN_ID)[-1] == "Анкет пока нет."


async def test_profiles_non_admin_ignored(tg, repo):
    await tg.register(1)
    tg.session.clear()
    await tg.text(1, "/profiles")
    assert not any("Всего анкет" in x for x in tg.session.texts(1))
    await tg.press(1, AdmCb(act="ban", off=0).pack())
    assert not (await repo.get_user(1))["is_banned"]


async def test_profiles_browse_ban_and_photos(tg, repo):
    tg.usernames[1] = "ani_y"
    await tg.register(1, name="Ани", photos=("a", "b"))
    tg.usernames[2] = None
    await tg.register(2, name="Арам", gender="m", looking="f", city="Гюмри")
    await repo.pool.execute("UPDATE users SET created_at = now() - interval '1 day' WHERE id=1")
    await tg.text(3, "/start")                       # unregistered user is not listed
    tg.session.clear()
    await tg.text(ADMIN_ID, "/profiles")
    texts = tg.session.texts(ADMIN_ID)
    assert "Всего анкет: <b>2</b>" in texts[0]
    first = tg.session.last(ADMIN_ID)                # newest first -> Арам
    c = first.caption
    assert "#1 из 2" in c and "Арам, 20, Гюмри" in c and "без username" in c
    assert "ID: <code>2</code>" in c and "Ищет: девушек" in c and "✅ видна" in c
    labels = [b.text for b in tg.buttons(first)]
    assert "▶️ Далее" in labels and "◀️ Пред" not in labels and "🚫 Забанить" in labels
    await tg.tap(ADMIN_ID, "▶️ Далее", call=first)
    second = tg.session.last(ADMIN_ID, "SendPhoto")
    assert second is not first
    assert second.photo == "a_1" and "#2 из 2" in second.caption and "@ani_y" in second.caption
    assert "Регистрация:" in second.caption and "Был(а):" in second.caption and "Путешествия" in second.caption
    labels = [b.text for b in tg.buttons(second)]
    assert "◀️ Пред" in labels and "▶️ Далее" not in labels and "📷 1/2" in labels
    await tg.tap(ADMIN_ID, "▶️", call=second)
    assert tg.session.last(ADMIN_ID, "EditMessageMedia").media.media == "b_1"
    await tg.tap(ADMIN_ID, "🚫 Забанить", call=second)
    assert (await repo.get_user(1))["is_banned"]
    edited = tg.session.last(ADMIN_ID, "EditMessageCaption")
    assert "⛔ забанен" in edited.caption and "✅ Разбанить" in [b.text for b in tg.buttons(edited)]
    await tg.tap(ADMIN_ID, "✅ Разбанить", call=edited)
    assert not (await repo.get_user(1))["is_banned"]


async def test_stats_mentions_profiles(tg, repo):
    await tg.text(ADMIN_ID, "/stats")
    assert "/profiles" in tg.session.texts(ADMIN_ID)[-1]


async def test_profile_without_photos_text_card(tg, repo):
    await tg.register(5, name="Безфото")
    await repo.pool.execute("DELETE FROM photos WHERE user_id=5")
    await tg.text(ADMIN_ID, "/profiles")
    card = tg.session.last(ADMIN_ID, "SendMessage")
    assert "Безфото" in card.text and "🚫 Забанить" in [b.text for b in tg.buttons(card)]
    await tg.tap(ADMIN_ID, "🚫 Забанить", call=card)
    assert "⛔ забанен" in tg.session.last(ADMIN_ID, "EditMessageText").text
