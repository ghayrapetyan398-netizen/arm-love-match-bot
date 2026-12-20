from app.cards import contact_line
from app.texts import Tr

MATCH_TEXT = "❤️ У вас взаимная симпатия!"


async def test_search_ignores_age(tg, repo):
    await tg.register(1, name="Арам", gender="m", looking="f", age=18)
    await tg.register(2, name="Ани", gender="f", looking="m", age=45)
    await tg.register(3, name="Гоар", gender="f", looking="any", age=30)
    seen = set()
    for _ in range(2):
        c = await repo.next_candidate(1)
        assert c is not None
        seen.add(c["id"])
        await repo.rate(1, c["id"], -1)
    assert seen == {2, 3}
    assert await repo.next_candidate(1) is None


async def test_match_shows_usernames_both_sides(tg, repo):
    await tg.register(1, name="Арам", gender="m", looking="f")
    await tg.register(2, name="Ани", gender="f", looking="m")
    await repo.rate(2, 1, 1)
    await tg.text(1, "💘 Знакомства")
    await tg.tap(1, "❤️ Нравится")
    m1 = [x for x in tg.session.texts(1) if MATCH_TEXT in x][0]
    m2 = [x for x in tg.session.texts(2) if MATCH_TEXT in x][0]
    assert "@user_2" in m1 and "@user_1" not in m1
    assert "@user_1" in m2 and "@user_2" not in m2


async def test_match_without_username_gives_profile_link(tg, repo):
    await tg.register(1, name="Арам", gender="m", looking="f")
    tg.usernames[2] = None
    await tg.register(2, name="Ани", gender="f", looking="m")
    assert await repo.pool.fetchval("SELECT username FROM users WHERE id=2") is None
    await repo.rate(2, 1, 1)
    await tg.text(1, "💘 Знакомства")
    await tg.tap(1, "❤️ Нравится")
    m1 = [x for x in tg.session.texts(1) if MATCH_TEXT in x][0]
    assert 'tg://user?id=2' in m1 and "нет username" in m1
    m2 = [x for x in tg.session.texts(2) if MATCH_TEXT in x][0]
    assert "@user_1" in m2


async def test_username_refreshed_on_interaction(tg, repo):
    await tg.register(1, name="Арам", gender="m", looking="f")
    await tg.register(2, name="Ани", gender="f", looking="m")
    tg.usernames[2] = "ani_new"
    await tg.text(2, "/menu")
    assert await repo.pool.fetchval("SELECT username FROM users WHERE id=2") == "ani_new"
    tg.usernames[2] = None          # user removed the username
    await tg.text(2, "/menu")
    assert await repo.pool.fetchval("SELECT username FROM users WHERE id=2") is None


async def test_matches_list_and_match_card_show_contact(tg, repo):
    await tg.register(1, name="Арам", gender="m", looking="f")
    tg.usernames[2] = None
    await tg.register(2, name="Ани", gender="f", looking="m")
    await repo.rate(1, 2, 1)
    await repo.rate(2, 1, 1)
    tg.session.clear()
    await tg.text(1, "💌 Мои совпадения")
    lst = tg.session.last(1)
    assert "Ани" in lst.text and "tg://user?id=2" in lst.text
    await tg.tap(1, "💌", call=lst)
    card = tg.session.last(1, "SendPhoto")
    assert "tg://user?id=2" in card.caption
    tg.session.clear()
    await tg.text(2, "💌 Мои совпадения")
    assert "@user_1" in tg.session.last(2).text


def test_contact_line_escapes_name():
    row = {"id": 5, "name": "<b>x</b>", "username": None}
    s = contact_line(row, Tr("hy"))
    assert "&lt;b&gt;" in s and "tg://user?id=5" in s
