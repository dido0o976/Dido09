"""Anime World bot uchun adminlarga ko'rinadigan asosiy menyu."""
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

ADMIN_BUTTON = "👑 Admin panel"


def build_main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="❤️ Sevimlilar"), KeyboardButton(text="🔎 Qidiruv")],
        [KeyboardButton(text="🔢 Kod orqali topish"), KeyboardButton(text="🎬 Jami animelar")],
        [KeyboardButton(text="🆕 Yangi animelar")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text=ADMIN_BUTTON)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)
