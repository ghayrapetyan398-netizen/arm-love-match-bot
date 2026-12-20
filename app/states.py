from aiogram.fsm.state import State, StatesGroup


class Reg(StatesGroup):
    lang = State()
    adult = State()
    name = State()
    age = State()
    gender = State()
    looking = State()
    city = State()
    photos = State()
    bio = State()
    interests = State()


class ChatSt(StatesGroup):
    chatting = State()
