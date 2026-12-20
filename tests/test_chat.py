async def matched(tg, repo, u1=("Арам", "m", "f"), u2=("Ани", "f", "m")):
    await tg.register(1, name=u1[0], gender=u1[1], looking=u1[2])
    await tg.register(2, name=u2[0], gender=u2[1], looking=u2[2])
    await repo.rate(1, 2, 1)
    await repo.rate(2, 1, 1)
    tg.session.clear()
    return await repo.match_between(1, 2)


async def enter_chat(tg, uid):
    await tg.text(uid, "💌 Мои совпадения")
    lst = tg.session.last(uid)
    await tg.tap(uid, "💌", call=lst)
    card = tg.session.last(uid, "SendPhoto")
    assert "💬 Написать" in [b.text for b in tg.buttons(card)]
    await tg.tap(uid, "💬 Написать", call=card)


async def test_matches_list_and_text_relay_both_ways(tg, repo):
    mid = await matched(tg, repo)
    await enter_chat(tg, 1)
    assert "Чат с <b>Ани</b>" in tg.session.texts(1)[-1]
    await tg.text(1, "Привет! Как дела?")
    got = tg.session.last(2)
    assert got.text == "💬 <b>Арам</b>:\nПривет! Как дела?"
    assert "↩️ Ответить" in [b.text for b in tg.buttons(got)]
    await tg.tap(2, "↩️ Ответить", call=got)
    await tg.text(2, "Отлично, а у тебя?")
    assert tg.session.last(1).text == "💬 <b>Ани</b>:\nОтлично, а у тебя?"
    rows = await repo.get_messages(mid)
    assert [(r["sender_id"], r["text"], r["delivered"]) for r in rows] == [
        (1, "Привет! Как дела?", True), (2, "Отлично, а у тебя?", True)]
    # the bot never forwards/copies -> sender account is hidden
    assert not {"ForwardMessage", "CopyMessage"} & set(tg.session.names())
    for c in tg.session.to(2):
        assert "user_1" not in (getattr(c, "text", "") or "")


async def test_chat_survives_restart(tg, repo):
    mid = await matched(tg, repo)
    await enter_chat(tg, 1)
    tg.restart()
    await tg.text(1, "после перезапуска")
    assert tg.session.last(2).text.endswith("после перезапуска")
    assert len(await repo.get_messages(mid)) == 1


async def test_chat_escapes_html_and_rejects_non_text(tg, repo):
    await matched(tg, repo)
    await enter_chat(tg, 1)
    await tg.text(1, "<b>bold</b> & <script>")
    assert tg.session.last(2).text.endswith("&lt;b&gt;bold&lt;/b&gt; &amp; &lt;script&gt;")
    await tg.sticker_like(1)
    assert "только текстовые" in tg.session.texts(1)[-1]


async def test_leave_chat_returns_menu(tg, repo):
    await matched(tg, repo)
    await enter_chat(tg, 1)
    await tg.text(1, "🚪 Выйти из чата")
    last = tg.session.last(1)
    assert "вышли из чата" in last.text
    assert "💘 Знакомства" in [b.text for b in tg.buttons(last)]
    n = len(tg.session.to(2))
    await tg.text(1, "это не должно уйти")
    assert len(tg.session.to(2)) == n


async def test_share_username_with_confirmation(tg, repo):
    mid = await matched(tg, repo)
    await enter_chat(tg, 1)
    await tg.text(1, "📎 Поделиться username")
    confirm = tg.session.last(1)
    assert "@user_1" in confirm.text and "Ани" in confirm.text
    assert tg.session.to(2) == []                      # nothing sent before confirmation
    await tg.tap(1, "✅ Да, отправить", call=confirm)
    got = tg.session.last(2)
    assert "Арам" in got.text and "@user_1" in got.text
    assert await repo.pool.fetchval("SELECT username FROM shared_contacts WHERE match_id=$1 AND user_id=1", mid) == "user_1"


async def test_share_username_cancel_and_missing_username(tg, repo):
    await matched(tg, repo)
    await enter_chat(tg, 1)
    await tg.text(1, "📎 Поделиться username")
    await tg.tap(1, "❌ Отмена")
    assert tg.session.to(2) == []
    tg.usernames[1] = None
    await tg.text(1, "📎 Поделиться username")
    assert "не установлен username" in tg.session.texts(1)[-1]


async def test_block_stops_chat(tg, repo):
    await matched(tg, repo)
    await enter_chat(tg, 1)
    await tg.text(2, "💌 Мои совпадения")
    await tg.tap(2, "💌", call=tg.session.last(2))
    await tg.tap(2, "🚫 Заблокировать", call=tg.session.last(2, "SendPhoto"))
    n = len(tg.session.to(2))
    await tg.text(1, "привет?")
    assert len(tg.session.to(2)) == n
    assert "больше недоступен" in tg.session.texts(1)[-1]
    assert await repo.list_matches(1) == []


async def test_cannot_open_foreign_match(tg, repo):
    mid = await matched(tg, repo)
    await tg.register(3, name="Чужой", gender="m", looking="f")
    from app.callbacks import ChatCb
    await tg.press(3, ChatCb(mid=mid).pack())
    await tg.text(3, "hack")
    assert all("hack" not in (getattr(c, "text", "") or "") for c in tg.session.to(1) + tg.session.to(2))
