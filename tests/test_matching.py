from datetime import timedelta

from app.texts import Tr

MATCH_TEXT = "❤️ У вас взаимная симпатия!\nВы понравились друг другу."


async def reg(tg, uid, **kw):
    await tg.register(uid, **kw)
    tg.session.clear()


async def test_candidate_filters(tg, repo):
    await reg(tg, 1, name="Арам", gender="m", looking="f", city="Ереван", age=25)
    await reg(tg, 2, name="Ани", gender="f", looking="m", city="Ереван", age=23)
    await reg(tg, 3, name="Гоар", gender="f", looking="f", city="Ереван", age=23)   # wants women only
    await reg(tg, 4, name="Давид", gender="m", looking="f", city="Ереван", age=25)  # same gender as 1
    await reg(tg, 5, name="Мариам", gender="f", looking="any", city="Москва", age=24)
    c = await repo.next_candidate(1)
    assert c["id"] == 2                       # same city preferred, mutual prefs ok
    await repo.rate(1, 2, -1)
    c = await repo.next_candidate(1)
    assert c["id"] == 5                       # 3 excluded (wants women), 4 excluded (man), 1 self
    await repo.rate(1, 5, 1)
    assert await repo.next_candidate(1) is None


async def test_paused_banned_blocked_hidden(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m")
    await repo.update_user(2, is_active=False)
    assert await repo.next_candidate(1) is None
    await repo.update_user(2, is_active=True, is_banned=True)
    assert await repo.next_candidate(1) is None
    await repo.update_user(2, is_banned=False)
    await repo.block(2, 1)
    assert await repo.next_candidate(1) is None


async def test_skipped_profile_returns_after_cooldown(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m")
    await repo.rate(1, 2, 0)
    assert await repo.next_candidate(1) is None
    await repo.pool.execute("UPDATE likes SET created_at = now() - interval '13 hours'")
    assert (await repo.next_candidate(1))["id"] == 2


async def test_browse_card_layout_and_photo_paging(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, name="Ани", gender="f", looking="m", photos=("a", "b", "c"))
    await tg.text(1, "💘 Знакомства")
    card = tg.session.last(1, "SendPhoto")
    assert card.photo == "a_2"
    assert card.caption.startswith("<b>Ани, 20, Ереван</b> 🇦🇲")
    labels = [b.text for b in tg.buttons(card)]
    for need in ("❤️ Нравится", "👎 Не нравится", "➡️ Следующая анкета", "◀️", "📷 1/3", "▶️"):
        assert need in labels
    await tg.tap(1, "▶️", call=card)
    edit = tg.session.last(1, "EditMessageMedia")
    assert edit.media.media == "b_2" and edit.media.caption == card.caption
    assert "📷 2/3" in [b.text for b in tg.buttons(edit)]
    await tg.tap(1, "◀️", call=edit)
    await tg.tap(1, "◀️", call=tg.session.last(1, "EditMessageMedia"))
    assert tg.session.last(1, "EditMessageMedia").media.media == "c_2"   # wraps around


async def test_single_photo_has_no_paging(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m", photos=("a",))
    await tg.text(1, "💘 Знакомства")
    labels = [b.text for b in tg.buttons(tg.session.last(1, "SendPhoto"))]
    assert "▶️" not in labels


async def test_like_is_saved_and_recipient_notified_anonymously(tg, repo):
    await reg(tg, 1, name="Арам", gender="m", looking="f")
    await reg(tg, 2, name="Ани", gender="f", looking="m")
    await reg(tg, 3, name="Лусине", gender="f", looking="m")
    await tg.text(1, "💘 Знакомства")
    first = tg.session.last(1, "SendPhoto")
    shown = 2 if "Ани" in first.caption else 3
    await tg.tap(1, "❤️ Нравится", call=first)
    assert await repo.pool.fetchval("SELECT value FROM likes WHERE from_id=1 AND to_id=$1", shown) == 1
    notes = tg.session.texts(shown)
    assert any("Вы кому-то понравились" in x for x in notes)
    for x in notes:
        assert "Арам" not in x and "user_1" not in x and "Real1" not in x
    # next profile shown automatically
    nxt = tg.session.last(1, "SendPhoto")
    assert nxt is not first and ("Ани" in nxt.caption or "Лусине" in nxt.caption)


async def test_dislike_and_next_do_not_notify(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m")
    await tg.text(1, "💘 Знакомства")
    await tg.tap(1, "👎 Не нравится")
    assert tg.session.texts(2) == []
    assert "закончились" in tg.session.texts(1)[-1]


async def test_who_liked_me_and_mutual_match(tg, repo):
    await reg(tg, 1, name="Арам", gender="m", looking="f")
    await reg(tg, 2, name="Ани", gender="f", looking="m")
    await tg.text(1, "💘 Знакомства")
    await tg.tap(1, "❤️ Нравится")
    await tg.text(2, "❤️ Кому я понравился")
    assert any("Вы понравились: 1" in x for x in tg.session.texts(2))
    card = tg.session.last(2, "SendPhoto")
    assert card.caption.startswith("<b>Арам, 20")
    tg.session.clear()
    await tg.tap(2, "❤️ Взаимно", call=card)
    for uid, other in ((1, "Ани"), (2, "Арам")):
        msg = [c for c in tg.session.to(uid, "SendMessage") if MATCH_TEXT in c.text]
        assert msg, uid
        assert other in msg[0].text
        assert "💬 Написать" in [b.text for b in tg.buttons(msg[0])]
    assert await repo.match_between(1, 2) is not None
    assert await repo.count_likers(2) == 0


async def test_mutual_match_from_browse(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m")
    await repo.rate(2, 1, 1)
    await tg.text(1, "💘 Знакомства")
    await tg.tap(1, "❤️ Нравится")
    assert any(MATCH_TEXT in x for x in tg.session.texts(1))
    assert any(MATCH_TEXT in x for x in tg.session.texts(2))
    mutual, mid = await repo.rate(1, 2, 1)          # repeated like is idempotent
    assert mutual is False and mid == await repo.match_between(1, 2)


async def test_likers_dislike_removes_from_list(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m")
    await repo.rate(1, 2, 1)
    await tg.text(2, "❤️ Кому я понравился")
    await tg.tap(2, "👎 Не нравится")
    assert await repo.count_likers(2) == 0
    assert await repo.match_between(1, 2) is None


async def test_like_to_user_who_blocked_bot_does_not_crash(tg, repo):
    await reg(tg, 1, gender="m", looking="f")
    await reg(tg, 2, gender="f", looking="m")
    tg.session.blocked.add(2)
    await tg.text(1, "💘 Знакомства")
    await tg.tap(1, "❤️ Нравится")
    assert await repo.pool.fetchval("SELECT count(*) FROM likes") == 1
    assert "закончились" in tg.session.texts(1)[-1]
