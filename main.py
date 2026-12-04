import os, asyncio, sqlite3, logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.filters import StateFilter
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from admin_menu import build_main_menu, ADMIN_BUTTON
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from apscheduler.schedulers.asyncio import AsyncIOScheduler

TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "anime_world.db")
TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Tashkent"))
PORT = int(os.getenv("PORT", "10000"))
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", RENDER_EXTERNAL_URL).rstrip("/")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "/webhook")
if not WEBHOOK_PATH.startswith("/"):
    WEBHOOK_PATH = "/" + WEBHOOK_PATH
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", TOKEN.split(":", 1)[0] if TOKEN else "")
logging.basicConfig(level=logging.INFO)
if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable kiritilmagan")

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
scheduler = AsyncIOScheduler(timezone=TZ)

def init_db():
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT, joined TEXT);
    CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS anime(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT,genre TEXT,year TEXT,language TEXT,poster TEXT,description TEXT,created TEXT);
    CREATE TABLE IF NOT EXISTS episodes(id INTEGER PRIMARY KEY AUTOINCREMENT,anime_id INTEGER,number INTEGER,kind TEXT,file_id TEXT,text TEXT,UNIQUE(anime_id,number));
    CREATE TABLE IF NOT EXISTS favorites(user_id INTEGER,anime_id INTEGER,UNIQUE(user_id,anime_id));
    CREATE TABLE IF NOT EXISTS required_channels(id INTEGER PRIMARY KEY AUTOINCREMENT,channel TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS post_channels(id INTEGER PRIMARY KEY AUTOINCREMENT,channel TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS scheduled(id INTEGER PRIMARY KEY AUTOINCREMENT,channel TEXT,kind TEXT,file_id TEXT,caption TEXT,interval_min INTEGER,next_at TEXT,active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS blocked(user_id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS post_log(id INTEGER PRIMARY KEY AUTOINCREMENT,channel TEXT,sent_at TEXT);
    """)
    if OWNER_ID:
        db.execute("INSERT OR IGNORE INTO admins VALUES(?)",(OWNER_ID,))
    db.commit()

def admin(uid):
    return db.execute("SELECT 1 FROM admins WHERE id=?",(uid,)).fetchone() is not None


def cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Bekor qilish")]],resize_keyboard=True)

def admin_kb():
    rows=[
      [("🎬 Anime qo‘shish","add"),("📺 Qism qo‘shish","episode")],
      [("📢 Majburiy kanallar","required"),("📡 Post kanallar","postch")],
      [("⏰ Rejali/takroriy post","schedule"),("📋 Rejalarni ko‘rish","plans")],
      [("👑 Admin tayinlash","addadmin"),("➖ Adminni olish","deladmin")],
      [("📊 Statistika","stats"),("🎞 Anime ro‘yxati","list")],
      [("🚫 Bloklash","block"),("🔓 Blokdan olish","unblock")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data="adm:"+v) for t,v in row] for row in rows])

def anime_kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"🎞 {r['title']} · #{r['id']}",callback_data=f"anime:{r['id']}")] for r in rows])

class Flow(StatesGroup):
    title=State(); genre=State(); year=State(); lang=State(); poster=State(); desc=State()
    anime_id=State(); ep_num=State(); ep_file=State()
    required=State(); postch=State(); addadmin=State(); deladmin=State()
    block=State(); unblock=State(); search=State(); code=State()
    sched_channel=State(); sched_content=State(); sched_interval=State()

async def subscription_missing(uid):
    missing=[]
    for row in db.execute("SELECT channel FROM required_channels"):
        try:
            member=await bot.get_chat_member(row["channel"],uid)
            if member.status in ("left","kicked"): missing.append(row["channel"])
        except Exception: missing.append(row["channel"])
    return missing

async def show_anime(message, aid, uid):
    a=db.execute("SELECT * FROM anime WHERE id=?",(aid,)).fetchone()
    if not a: return await message.answer("Anime topilmadi.")
    eps=db.execute("SELECT number FROM episodes WHERE anime_id=? ORDER BY number",(aid,)).fetchall()
    fav=db.execute("SELECT 1 FROM favorites WHERE user_id=? AND anime_id=?",(uid,aid)).fetchone()
    buttons=[[InlineKeyboardButton(text="💔 Sevimlidan olish" if fav else "❤️ Sevimlilarga qo‘shish",callback_data=f"fav:{aid}")]]
    buttons += [[InlineKeyboardButton(text=f"▶️ {e['number']}-qism",callback_data=f"ep:{aid}:{e['number']}")] for e in eps]
    kb=InlineKeyboardMarkup(inline_keyboard=buttons)
    cap=f"<b>🎬 {a['title']}</b>  <code>#{aid}</code>\n\n🎭 {a['genre']}  |  📅 {a['year']}\n🌐 {a['language']}\n\n📝 {a['description'] or 'Tavsif yo‘q'}"
    if a["poster"]: await message.answer_photo(a["poster"],caption=cap,reply_markup=kb)
    else: await message.answer(cap,reply_markup=kb)

@dp.message(CommandStart())
async def start(m:Message,state:FSMContext):
    await state.clear()
    db.execute("INSERT OR IGNORE INTO users VALUES(?,?,?)",(m.from_user.id,m.from_user.username or "",datetime.now(TZ).isoformat()))
    db.commit()
    if db.execute("SELECT 1 FROM blocked WHERE user_id=?",(m.from_user.id,)).fetchone():
        return await m.answer("⛔ Botdan foydalanish cheklangan.")
    missing=await subscription_missing(m.from_user.id)
    if missing:
        kb=InlineKeyboardMarkup(inline_keyboard=[
          [InlineKeyboardButton(text=f"📢 {ch}",url="https://t.me/"+ch.lstrip("@"))] for ch in missing
        ]+[[InlineKeyboardButton(text="✅ Tekshirish",callback_data="checksub")]])
        return await m.answer("Botdan foydalanish uchun kanallarga obuna bo‘ling:",reply_markup=kb)
    await m.answer("🎌 <b>ANIME WORLD</b>\nAnime olamiga xush kelibsiz! 🍥",reply_markup=build_main_menu(admin(m.from_user.id)))

@dp.callback_query(F.data=="checksub")
async def checksub(c:CallbackQuery):
    missing=await subscription_missing(c.from_user.id)
    if missing: return await c.answer("Avval barcha kanallarga obuna bo‘ling.",show_alert=True)
    await c.message.delete()
    await c.message.answer("✅ Obuna tasdiqlandi!",reply_markup=build_main_menu(admin(c.from_user.id)))

@dp.message(F.text=="❌ Bekor qilish")
async def cancel(m:Message,state:FSMContext):
    await state.clear()
    await m.answer("❌ Jarayon bekor qilindi.",reply_markup=build_main_menu(admin(m.from_user.id)))

@dp.message(F.text=="❤️ Sevimlilar")
async def favorites(m:Message):
    rows=db.execute("SELECT a.* FROM anime a JOIN favorites f ON a.id=f.anime_id WHERE f.user_id=? ORDER BY a.title",(m.from_user.id,)).fetchall()
    await m.answer("❤️ Sevimlilaringiz:" if rows else "Sevimlilar ro‘yxati bo‘sh.",reply_markup=anime_kb(rows) if rows else build_main_menu(admin(m.from_user.id)))

@dp.message(F.text=="🎬 Jami animelar")
async def all_anime(m:Message):
    rows=db.execute("SELECT * FROM anime ORDER BY id DESC").fetchall()
    await m.answer(f"🎬 Jami: {len(rows)} ta anime",reply_markup=anime_kb(rows) if rows else build_main_menu(admin(m.from_user.id)))

@dp.message(F.text=="🆕 Yangi animelar")
async def new_anime(m:Message):
    rows=db.execute("SELECT * FROM anime ORDER BY id DESC LIMIT 10").fetchall()
    await m.answer("🆕 Yangi animelar:",reply_markup=anime_kb(rows) if rows else build_main_menu(admin(m.from_user.id)))

@dp.message(F.text=="🔎 Qidiruv")
async def search_start(m:Message,state:FSMContext):
    await state.clear(); await state.set_state(Flow.search)
    await m.answer("Anime nomini yozing:",reply_markup=cancel_kb())

@dp.message(Flow.search)
async def search_do(m:Message,state:FSMContext):
    q=m.text or ""
    rows=db.execute("SELECT * FROM anime WHERE title LIKE ? ORDER BY title LIMIT 30",("%"+q+"%",)).fetchall()
    await state.clear()
    await m.answer("🔎 Qidiruv natijalari:" if rows else "Hech narsa topilmadi.",reply_markup=anime_kb(rows) if rows else build_main_menu(admin(m.from_user.id)))

@dp.message(F.text=="🔢 Kod orqali topish")
async def code_start(m:Message,state:FSMContext):
    await state.clear(); await state.set_state(Flow.code)
    await m.answer("Anime kodini kiriting:",reply_markup=cancel_kb())

@dp.message(Flow.code)
async def code_do(m:Message,state:FSMContext):
    await state.clear()
    if not (m.text or "").isdigit(): return await m.answer("Kod raqam bo‘lishi kerak.",reply_markup=build_main_menu(admin(m.from_user.id)))
    await show_anime(m,int(m.text),m.from_user.id)

@dp.callback_query(F.data.startswith("anime:"))
async def anime_open(c:CallbackQuery):
    await show_anime(c.message,int(c.data.split(":")[1]),c.from_user.id); await c.answer()

@dp.callback_query(F.data.startswith("fav:"))
async def fav_toggle(c:CallbackQuery):
    aid=int(c.data.split(":")[1]); uid=c.from_user.id
    found=db.execute("SELECT 1 FROM favorites WHERE user_id=? AND anime_id=?",(uid,aid)).fetchone()
    if found: db.execute("DELETE FROM favorites WHERE user_id=? AND anime_id=?",(uid,aid)); msg="Sevimlilardan olindi."
    else: db.execute("INSERT OR IGNORE INTO favorites VALUES(?,?)",(uid,aid)); msg="Sevimlilarga qo‘shildi ❤️"
    db.commit(); await c.answer(msg,show_alert=True); await show_anime(c.message,aid,uid)

@dp.callback_query(F.data.startswith("ep:"))
async def episode(c:CallbackQuery):
    _,aid,num=c.data.split(":")
    e=db.execute("SELECT * FROM episodes WHERE anime_id=? AND number=?",(int(aid),int(num))).fetchone()
    if not e: return await c.answer("Qism topilmadi.",show_alert=True)
    if e["kind"]=="video": await bot.send_video(c.from_user.id,e["file_id"])
    elif e["kind"]=="document": await bot.send_document(c.from_user.id,e["file_id"])
    elif e["kind"]=="animation": await bot.send_animation(c.from_user.id,e["file_id"])
    else: await bot.send_message(c.from_user.id,e["text"] or "Qism kontenti yo‘q.")
    await c.answer()

@dp.message(F.text == ADMIN_BUTTON)
async def admin_menu_button(m: Message, state: FSMContext):
    await state.clear()
    if not admin(m.from_user.id):
        return await m.answer("⛔ Bu bo‘lim faqat adminlar uchun.")
    await m.answer("👑 <b>ADMIN PANEL</b>", reply_markup=admin_kb())

@dp.message(Command("admin"))
async def admin_panel(m:Message,state:FSMContext):
    await state.clear()
    if not admin(m.from_user.id): return await m.answer("⛔ Ruxsat yo‘q.")
    await m.answer("👑 <b>ADMIN PANEL</b>",reply_markup=admin_kb())

@dp.callback_query(F.data.startswith("adm:"))
async def admin_actions(c:CallbackQuery,state:FSMContext):
    if not admin(c.from_user.id): return await c.answer("Ruxsat yo‘q",show_alert=True)
    await state.clear()
    act=c.data.split(":")[1]
    if act=="stats":
        vals=[db.execute("SELECT COUNT(*) n FROM users").fetchone()["n"],db.execute("SELECT COUNT(*) n FROM anime").fetchone()["n"],db.execute("SELECT COUNT(*) n FROM episodes").fetchone()["n"],db.execute("SELECT COUNT(*) n FROM favorites").fetchone()["n"]]
        await c.message.answer(f"📊 Statistika\n👥 Foydalanuvchilar: {vals[0]}\n🎬 Animelar: {vals[1]}\n📺 Qismlar: {vals[2]}\n❤️ Sevimlilar: {vals[3]}")
        return await c.answer()
    if act=="list":
        rows=db.execute("SELECT * FROM anime ORDER BY id DESC").fetchall()
        await c.message.answer("Anime ro‘yxati:",reply_markup=anime_kb(rows) if rows else None); return await c.answer()
    if act=="plans":
        rows=db.execute("SELECT * FROM scheduled WHERE active=1").fetchall()
        if not rows: await c.message.answer("Faol reja yo‘q.")
        else:
            for r in rows:
                kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⏸ To‘xtatish",callback_data=f"pause:{r['id']}"),InlineKeyboardButton(text="🗑 O‘chirish",callback_data=f"delplan:{r['id']}")]])
                await c.message.answer(f"#{r['id']} → {r['channel']} · har {r['interval_min']} daqiqada",reply_markup=kb)
        return await c.answer()
    states={"add":(Flow.title,"Anime nomini yuboring:"),"episode":(Flow.anime_id,"Anime kodini yuboring:"),"required":(Flow.required,"Majburiy kanal username yoki ID sini yuboring:"),"postch":(Flow.postch,"Post kanal username yoki ID sini yuboring:"),"addadmin":(Flow.addadmin,"Yangi admin Telegram ID sini yuboring:"),"deladmin":(Flow.deladmin,"Olib tashlanadigan admin ID sini yuboring:"),"block":(Flow.block,"Bloklanadigan foydalanuvchi ID sini yuboring:"),"unblock":(Flow.unblock,"Blokdan olinadigan foydalanuvchi ID sini yuboring:"),"schedule":(Flow.sched_channel,"Post yuboriladigan kanal username yoki ID sini yuboring:")}
    if act not in states: return await c.answer()
    st,prompt=states[act]; await state.set_state(st); await state.update_data(action=act)
    await c.message.answer(prompt,reply_markup=cancel_kb()); await c.answer()

@dp.callback_query(F.data.startswith("pause:"))
async def pause_plan(c:CallbackQuery):
    if not admin(c.from_user.id): return await c.answer("Ruxsat yo‘q",show_alert=True)
    db.execute("UPDATE scheduled SET active=0 WHERE id=?",(int(c.data.split(":")[1]),)); db.commit()
    await c.answer("Reja to‘xtatildi."); await c.message.edit_reply_markup(reply_markup=None)

@dp.callback_query(F.data.startswith("delplan:"))
async def delete_plan(c:CallbackQuery):
    if not admin(c.from_user.id): return await c.answer("Ruxsat yo‘q",show_alert=True)
    db.execute("DELETE FROM scheduled WHERE id=?",(int(c.data.split(":")[1]),)); db.commit()
    await c.answer("Reja o‘chirildi."); await c.message.edit_reply_markup(reply_markup=None)

@dp.message(Flow.title)
async def title(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").strip(): return await m.answer("Anime nomini matn ko‘rinishida yuboring.")
    await s.update_data(title=m.text.strip()); await s.set_state(Flow.genre); await m.answer("Janrini kiriting:",reply_markup=cancel_kb())
@dp.message(Flow.genre)
async def genre(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").strip(): return await m.answer("Janrni matn ko‘rinishida yuboring.")
    await s.update_data(genre=m.text.strip()); await s.set_state(Flow.year); await m.answer("Chiqqan yilini kiriting:",reply_markup=cancel_kb())
@dp.message(Flow.year)
async def year(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").strip(): return await m.answer("Yilni kiriting, masalan: 2024.")
    await s.update_data(year=m.text.strip()); await s.set_state(Flow.lang); await m.answer("Tilini kiriting:",reply_markup=cancel_kb())
@dp.message(Flow.lang)
async def lang(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").strip(): return await m.answer("Tilni kiriting, masalan: O‘zbekcha.")
    await s.update_data(lang=m.text.strip()); await s.set_state(Flow.poster); await m.answer("Poster rasmini yuboring yoki skip yozing:",reply_markup=cancel_kb())
@dp.message(Flow.poster)
async def poster(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    p=m.photo[-1].file_id if m.photo else None
    if not p and (m.text or "").lower()!="skip": return await m.answer("Rasm yuboring yoki skip yozing.")
    await s.update_data(poster=p); await s.set_state(Flow.desc); await m.answer("Anime tavsifini yozing:",reply_markup=cancel_kb())
@dp.message(Flow.desc)
async def desc(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    d=await s.get_data()
    cur=db.execute("INSERT INTO anime(title,genre,year,language,poster,description,created) VALUES(?,?,?,?,?,?,?)",(d["title"],d["genre"],d["year"],d["lang"],d.get("poster"),(m.text or "").strip(),datetime.now(TZ).isoformat()))
    db.commit(); await s.clear(); await m.answer(f"✅ Anime qo‘shildi!\n🎬 {d['title']}\n🔢 Kod: <code>{cur.lastrowid}</code>",reply_markup=build_main_menu(admin(m.from_user.id)))

@dp.message(Flow.anime_id)
async def ep_anime(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("Kod raqam bo‘lishi kerak.")
    a=db.execute("SELECT * FROM anime WHERE id=?",(int(m.text),)).fetchone()
    if not a: return await m.answer("Anime topilmadi. Qayta kiriting:")
    await s.update_data(aid=a["id"]); await s.set_state(Flow.ep_num); await m.answer(f"{a['title']} uchun qism raqami:",reply_markup=cancel_kb())
@dp.message(Flow.ep_num)
async def ep_number(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("Qism raqami son bo‘lishi kerak.")
    await s.update_data(num=int(m.text)); await s.set_state(Flow.ep_file); await m.answer("Video, hujjat yoki matn yuboring:",reply_markup=cancel_kb())
@dp.message(Flow.ep_file)
async def ep_save(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if m.video: kind,fid,txt="video",m.video.file_id,m.caption or ""
    elif m.document: kind,fid,txt="document",m.document.file_id,m.caption or ""
    elif m.animation: kind,fid,txt="animation",m.animation.file_id,m.caption or ""
    elif m.text: kind,fid,txt="text",None,m.text
    else: return await m.answer("Video, fayl yoki matn yuboring.")
    d=await s.get_data()
    db.execute("INSERT OR REPLACE INTO episodes(anime_id,number,kind,file_id,text) VALUES(?,?,?,?,?)",(d["aid"],d["num"],kind,fid,txt)); db.commit()
    await s.clear(); await m.answer("✅ Qism saqlandi.",reply_markup=build_main_menu(admin(m.from_user.id)))

@dp.message(Flow.required)
async def add_required(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    db.execute("INSERT OR IGNORE INTO required_channels(channel) VALUES(?)",(m.text.strip(),)); db.commit(); await s.clear(); await m.answer("✅ Majburiy kanal qo‘shildi.",reply_markup=build_main_menu(admin(m.from_user.id)))
@dp.message(Flow.postch)
async def add_postch(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    db.execute("INSERT OR IGNORE INTO post_channels(channel) VALUES(?)",(m.text.strip(),)); db.commit(); await s.clear(); await m.answer("✅ Post kanali qo‘shildi.",reply_markup=build_main_menu(admin(m.from_user.id)))
@dp.message(Flow.addadmin)
async def add_admin(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("ID raqam bo‘lishi kerak.")
    db.execute("INSERT OR IGNORE INTO admins VALUES(?)",(int(m.text),)); db.commit(); await s.clear(); await m.answer("👑 Admin tayinlandi.",reply_markup=build_main_menu(admin(m.from_user.id)))
@dp.message(Flow.deladmin)
async def del_admin(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("ID raqam bo‘lishi kerak.")
    if int(m.text)==OWNER_ID: return await m.answer("Bot egasini adminlikdan olib bo‘lmaydi.")
    db.execute("DELETE FROM admins WHERE id=?",(int(m.text),)); db.commit(); await s.clear(); await m.answer("Admin olib tashlandi.",reply_markup=build_main_menu(admin(m.from_user.id)))
@dp.message(Flow.block)
async def block_user(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("ID raqam bo‘lishi kerak.")
    db.execute("INSERT OR IGNORE INTO blocked VALUES(?)",(int(m.text),)); db.commit(); await s.clear(); await m.answer("Foydalanuvchi bloklandi.",reply_markup=build_main_menu(admin(m.from_user.id)))
@dp.message(Flow.unblock)
async def unblock_user(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("ID raqam bo‘lishi kerak.")
    db.execute("DELETE FROM blocked WHERE user_id=?",(int(m.text),)); db.commit(); await s.clear(); await m.answer("Blokdan olindi.",reply_markup=build_main_menu(admin(m.from_user.id)))

@dp.message(Flow.sched_channel)
async def sched_channel(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    await s.update_data(channel=m.text.strip()); await s.set_state(Flow.sched_content); await m.answer("Post matnini yoki rasm/video bilan caption yuboring:",reply_markup=cancel_kb())
@dp.message(Flow.sched_content)
async def sched_content(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if m.photo: kind,fid,cap="photo",m.photo[-1].file_id,m.caption or ""
    elif m.video: kind,fid,cap="video",m.video.file_id,m.caption or ""
    else: kind,fid,cap="text",None,m.text or ""
    await s.update_data(kind=kind,fid=fid,cap=cap); await s.set_state(Flow.sched_interval)
    await m.answer("Takrorlash oralig‘i (daqiqada). Bir martalik post uchun 0 kiriting:",reply_markup=cancel_kb())
@dp.message(Flow.sched_interval)
async def sched_interval(m:Message,s:FSMContext):
    if not admin(m.from_user.id):
        await m.answer("⛔ Bu amal faqat adminlar uchun.")
        return
    if not (m.text or "").isdigit(): return await m.answer("Faqat raqam kiriting.")
    d=await s.get_data(); mins=int(m.text)
    db.execute("INSERT INTO scheduled(channel,kind,file_id,caption,interval_min,next_at) VALUES(?,?,?,?,?,?)",(d["channel"],d["kind"],d.get("fid"),d["cap"],mins,datetime.now(TZ).isoformat())); db.commit()
    await s.clear(); await m.answer("✅ Post rejalashtirildi.",reply_markup=build_main_menu(admin(m.from_user.id)))

async def post_tick():
    now=datetime.now(TZ).isoformat()
    for p in db.execute("SELECT * FROM scheduled WHERE active=1 AND next_at<=?",(now,)).fetchall():
        try:
            if p["kind"]=="photo": await bot.send_photo(p["channel"],p["file_id"],caption=p["caption"])
            elif p["kind"]=="video": await bot.send_video(p["channel"],p["file_id"],caption=p["caption"])
            else: await bot.send_message(p["channel"],p["caption"] or " ")
            db.execute("INSERT INTO post_log(channel,sent_at) VALUES(?,?)",(p["channel"],datetime.now(TZ).isoformat()))
            if p["interval_min"]<=0: db.execute("DELETE FROM scheduled WHERE id=?",(p["id"],))
            else: db.execute("UPDATE scheduled SET next_at=? WHERE id=?",( (datetime.now(TZ)+timedelta(minutes=p["interval_min"])).isoformat(),p["id"]))
            db.commit()
        except Exception: logging.exception("Post yuborilmadi: %s",p["id"])

@dp.message(StateFilter(None))
async def fallback(m:Message):
    if m.text and m.text.startswith("/"): return
    await m.answer("Menyudan kerakli bo‘limni tanlang 👇",reply_markup=build_main_menu(admin(m.from_user.id)))

async def on_startup(bot: Bot):
    if not WEBHOOK_URL:
        raise RuntimeError("RENDER_EXTERNAL_URL yoki WEBHOOK_URL topilmadi")
    await bot.set_webhook(
        url=f"{WEBHOOK_URL}{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET or None,
    )
    if not scheduler.running:
        scheduler.add_job(post_tick, "interval", seconds=20, id="posts", replace_existing=True)
        scheduler.start()
    logging.info("Webhook o‘rnatildi: %s%s", WEBHOOK_URL, WEBHOOK_PATH)

async def on_shutdown(bot: Bot):
    if scheduler.running:
        scheduler.shutdown(wait=False)
    await bot.session.close()

dp.startup.register(on_startup)
dp.shutdown.register(on_shutdown)

async def health(request):
    return web.json_response({"status": "ok", "service": "anime-world-bot"})

def main():
    init_db()
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET or None,
    ).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    web.run_app(app, host="0.0.0.0", port=PORT)

if __name__ == "__main__":
    main()
