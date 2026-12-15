import os
import html
import random
import sqlite3
import logging
from urllib.parse import quote

from aiogram import Bot, Dispatcher, executor, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
CHANNEL = os.getenv("CHANNEL", "@bepul_mini_darslik")
ADMIN_ID = int(os.getenv("ADMIN_ID", "6471646373"))
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "@Ayollik_jozibasi_admin")
DB_PATH = os.getenv("DB_PATH", "game.db")

CHANNEL_ID = None  # ishga tushganda aniqlanadi
BOT_USERNAME = None  # ishga tushganda aniqlanadi
NEED = 10    # har bir ishtirokchi taklif qilishi kerak bo'lgan odamlar soni
GOAL = 500   # g'oliblarni tanlash uchun minimal ishtirokchilar soni
# Do'stlarga boradigan tavsif matni (havola shu matn bilan birga yuboriladi).
# Xohlagan vaqtda shu matnni o'zgartirishingiz mumkin.
INVITE_TEXT = """🌸 AYOLLIGINGIZNI TIKLASHGA TAYYORMISIZ?

Tug‘ruqdan keyingi kenglik hissi, sezuvchanlik pasayishi yoki tos tubi mushaklari zaifligidan bezovtamisiz?

💎YECHIM BOR «AYOLLIKNI TIKLASH» kursida siz tabiiy torlikni tiklovchi, sezuvchanlikni oshiruvchi, havo chiqishi va siydik tomchilashi kabi muamolarni bartaraf etuvchi mashqlarni 20 ta videodars orqali, kuniga atigi 15 daqiqa vaqt ajratib o‘rganasiz!

🎁 ENG QIZIG‘I! 300 000 SO‘MLIK VIP TARIFNI BEPUL YUTIB OLISHINGIZ MUMKIN!

🏆 1-o‘rin — VIP (300 000 so‘m)
🥈 2-o‘rin — PREMIUM (200 000 so‘m)
🥉 3-o‘rin — STANDART (100 000 so‘m)

🔥 Buning uchun havola orqali kanalga qo‘shiling va 10 nafar dugonangizni taklif qiling!

💗 Balki navbatdagi g‘olib aynan SIZDIRSIZ!

👇 MENING TAKLIF HAVOLAM:"""

PRIZES = [
    "🥇 1-o'rin — VIP (300 000 so'm)",
    "🥈 2-o'rin — PREMIUM (200 000 so'm)",
    "🥉 3-o'rin — STANDART (100 000 so'm)",
]

WELCOME_TEXT = """🌸 Assalomu alaykum! «AYOLLIKNI TIKLASH» loyihasiga xush kelibsiz!

💗 Bu loyihada siz ayollar intim salomatligi va tug‘ruqdan keyingi tiklanish haqida foydali bilimlarga ega bo‘lasiz.

💪 Tabiiy torlikni tiklovchi hamda sezuvchanlikni oshiruvchi eng samarali va havfsiz mashqlar
💨 havo chiqishi va siydik tomchilashi kabi muamolarni bartaraf etish 
🌷 Kegel va intim gimnastika texnikalari.
🤱 Tug‘ruqdan keyingi tiklanish bo‘yicha tavsiyalar.

🎁 SIZ UCHUN AJOYIB SOVG‘A!

🏆 1-o‘rin — 300 000 so‘mlik VIP tarif.
🥈 2-o‘rin — 200 000 so‘mlik PREMIUM tarif.
🥉 3-o‘rin — 100 000 so‘mlik STANDART tarif.

🔥 10 nafar dugonangizni taklif qiling va kurs tariflaridan birini BEPUL yutib oling!

👇 Konkursda ishtirok etish shartlari bilan tanishing!"""

bot = Bot(token=TOKEN, parse_mode="HTML")
dp = Dispatcher(bot)


# ---------------- Ma'lumotlar bazasi ----------------
def q(sql, args=(), one=False, commit=False):
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(sql, args)
        if commit:
            conn.commit()
            return None
        return cur.fetchone() if one else cur.fetchall()
    finally:
        conn.close()


def init_db():
    q("""CREATE TABLE IF NOT EXISTS users(
        user_id INTEGER PRIMARY KEY,
        name TEXT,
        username TEXT,
        link TEXT,
        participant INTEGER DEFAULT 0)""", commit=True)
    q("""CREATE TABLE IF NOT EXISTS invites(
        invited_id INTEGER PRIMARY KEY,
        inviter_id INTEGER)""", commit=True)
    q("""CREATE TABLE IF NOT EXISTS pending(
        user_id INTEGER PRIMARY KEY,
        inviter_id INTEGER)""", commit=True)
    q("""CREATE TABLE IF NOT EXISTS meta(
        key TEXT PRIMARY KEY,
        value TEXT)""", commit=True)


def get_meta(key):
    r = q("SELECT value FROM meta WHERE key=?", (key,), one=True)
    return r[0] if r else None


def set_meta(key, value):
    q("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, value), commit=True)


def count_invites(uid):
    return q("SELECT COUNT(*) FROM invites WHERE inviter_id=?", (uid,), one=True)[0]


def count_participants():
    return q("SELECT COUNT(*) FROM users WHERE participant=1", one=True)[0]


# ---------------- Yordamchi funksiyalar ----------------
async def is_subscribed(uid):
    try:
        m = await bot.get_chat_member(CHANNEL, uid)
        return m.status in ("member", "administrator", "creator")
    except Exception as e:
        logging.warning("get_chat_member xato: %s", e)
        return False


async def ensure_link(user):
    global BOT_USERNAME
    if not BOT_USERNAME:
        BOT_USERNAME = (await bot.get_me()).username
    link = f"https://t.me/{BOT_USERNAME}?start=ref{user.id}"
    q("INSERT OR IGNORE INTO users(user_id, name, username) VALUES(?, ?, ?)",
      (user.id, user.full_name, user.username or ""), commit=True)
    q("UPDATE users SET link=? WHERE user_id=?", (link, user.id), commit=True)
    return link


async def confirm_referral(uid):
    """Do'st botga havola orqali kirib, kanalga obuna bo'lganda taklif hisoblanadi."""
    row = q("SELECT inviter_id FROM pending WHERE user_id=?", (uid,), one=True)
    if not row:
        return
    q("DELETE FROM pending WHERE user_id=?", (uid,), commit=True)
    if q("SELECT 1 FROM invites WHERE invited_id=?", (uid,), one=True):
        return
    q("INSERT INTO invites(invited_id, inviter_id) VALUES(?, ?)", (uid, row[0]), commit=True)
    await dbg(f"✅ Hisoblandi: {uid} obuna bo'ldi. Taklif qilgan: {row[0]}")
    await check_progress(row[0])


def rules_text():
    prizes = "\n".join(PRIZES)
    return (
        "🏆 <b>Konkurs shartlari</b>\n\n"
        f"1️⃣ Kanalga obuna bo'ling.\n"
        f"2️⃣ Shaxsiy havolangiz orqali <b>{NEED} nafar dugonangizni</b> kanalga taklif qiling.\n"
        f"3️⃣ {NEED} ta to'lganda siz konkurs ishtirokchisi bo'lasiz.\n\n"
        f"<b>Sovrinlar:</b>\n{prizes}\n\n"
        f"Ishtirokchilar soni {GOAL} taga yetgach, g'oliblar tasodifiy tanlanadi."
    )


def main_text(cnt, total, link):
    bar = "🟩" * min(cnt, NEED) + "⬜" * max(NEED - cnt, 0)
    status = "✅ Siz konkurs ishtirokchisisiz!" if cnt >= NEED else f"Yana {NEED - cnt} ta dugona kerak."
    return (
        f"👥 Sizning natijangiz: <b>{cnt}/{NEED}</b>\n{bar}\n{status}\n\n"
        f"🏆 Konkurs ishtirokchilari: <b>{total}/{GOAL}</b>\n\n"
        f"🔗 Sizning shaxsiy havolangiz:\n{link}"
    )


def main_kb(link):
    share = f"https://t.me/share/url?url={quote(link)}&text={quote(INVITE_TEXT)}"
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("📤 Havolani ulashish", url=share))
    kb.add(InlineKeyboardButton("🔄 Natijani yangilash", callback_data="refresh"))
    return kb


async def show_main(user, chat_id):
    await confirm_referral(user.id)
    link = await ensure_link(user)
    cnt = count_invites(user.id)
    await bot.send_message(chat_id, main_text(cnt, count_participants(), link),
                           reply_markup=main_kb(link), disable_web_page_preview=True)


def sub_kb():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("📢 Kanalga obuna bo'lish", url=f"https://t.me/{CHANNEL.lstrip('@')}"))
    kb.add(InlineKeyboardButton("✅ Tekshirish", callback_data="check"))
    return kb


# ---------------- Foydalanuvchi buyruqlari ----------------
def welcome_kb():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("🏆 Konkurs shartlari", callback_data="rules"))
    return kb


@dp.message_handler(commands=["start"])
async def cmd_start(m: types.Message):
    uid = m.from_user.id
    is_new = q("SELECT 1 FROM users WHERE user_id=?", (uid,), one=True) is None
    q("INSERT OR IGNORE INTO users(user_id, name, username) VALUES(?, ?, ?)",
      (uid, m.from_user.full_name, m.from_user.username or ""), commit=True)

    arg = (m.get_args() or "").strip()
    if is_new and arg.startswith("ref") and arg[3:].isdigit():
        inviter = int(arg[3:])
        if inviter != uid and q("SELECT 1 FROM users WHERE user_id=?", (inviter,), one=True):
            if await is_subscribed(uid):
                await dbg(f"{uid} kanalga allaqachon a'zo, taklif hisoblanmaydi.")
            else:
                q("INSERT OR IGNORE INTO pending(user_id, inviter_id) VALUES(?, ?)",
                  (uid, inviter), commit=True)
                await dbg(f"{uid} {inviter} havolasi orqali botga kirdi, obunani kutyapmiz.")

    await m.answer(get_meta("welcome") or WELCOME_TEXT, reply_markup=welcome_kb())


@dp.callback_query_handler(lambda c: c.data == "rules")
async def cb_rules(c: types.CallbackQuery):
    await c.answer()
    chat_id = c.message.chat.id
    await bot.send_message(chat_id, rules_text())
    if not await is_subscribed(c.from_user.id):
        await bot.send_message(
            chat_id,
            "Avval kanalimizga obuna bo'ling, so'ng «Tekshirish» tugmasini bosing 👇",
            reply_markup=sub_kb())
        return
    await show_main(c.from_user, chat_id)


@dp.callback_query_handler(lambda c: c.data == "check")
async def cb_check(c: types.CallbackQuery):
    if await is_subscribed(c.from_user.id):
        await c.answer()
        await show_main(c.from_user, c.message.chat.id)
    else:
        await c.answer("Siz hali kanalga obuna bo'lmagansiz.", show_alert=True)


@dp.callback_query_handler(lambda c: c.data == "refresh")
async def cb_refresh(c: types.CallbackQuery):
    link = await ensure_link(c.from_user)
    cnt = count_invites(c.from_user.id)
    try:
        await c.message.edit_text(main_text(cnt, count_participants(), link),
                                  reply_markup=main_kb(link), disable_web_page_preview=True)
    except Exception:
        pass  # matn o'zgarmagan bo'lsa Telegram xato beradi, bu normal
    await c.answer("Yangilandi ✅")


# ---------------- Kanalga qo'shilish/chiqish kuzatuvi ----------------
async def check_progress(inviter_id):
    cnt = count_invites(inviter_id)
    row = q("SELECT participant FROM users WHERE user_id=?", (inviter_id,), one=True)
    if not row:
        return
    try:
        if cnt >= NEED and not row[0]:
            q("UPDATE users SET participant=1 WHERE user_id=?", (inviter_id,), commit=True)
            total = count_participants()
            await bot.send_message(
                inviter_id,
                f"🎉 Tabriklaymiz! Siz {NEED} ta do'stingizni taklif qildingiz va o'yin ishtirokchisi bo'ldingiz!\n\n"
                f"🏆 Jami ishtirokchilar: {total}/{GOAL}")
            if total >= GOAL and not get_meta("goal_notified"):
                set_meta("goal_notified", "1")
                await bot.send_message(
                    ADMIN_ID,
                    f"🔥 Ishtirokchilar soni {GOAL} taga yetdi! /admin buyrug'i orqali g'oliblarni tanlashingiz mumkin.")
        elif cnt < NEED:
            await bot.send_message(inviter_id, f"👏 Yangi do'st qo'shildi! Natija: {cnt}/{NEED}")
    except Exception as e:
        logging.warning("Xabar yuborilmadi: %s", e)


DEBUG = os.getenv("DEBUG", "1") == "1"  # sinov tugagach Railway'da DEBUG=0 qiling


async def dbg(text):
    if DEBUG:
        try:
            await bot.send_message(ADMIN_ID, "🔎 " + text)
        except Exception:
            pass


@dp.chat_member_handler()
async def on_member(u: types.ChatMemberUpdated):
    old, new = u.old_chat_member.status, u.new_chat_member.status
    uid = u.new_chat_member.user.id
    link_obj = getattr(u, "invite_link", None)
    link = link_obj.invite_link if link_obj else None
    logging.info("chat_member: chat=%s user=%s old=%s new=%s link=%s", u.chat.id, uid, old, new, link)

    if CHANNEL_ID is not None and u.chat.id != CHANNEL_ID:
        return

    joined = old in ("left", "kicked") and new in ("member", "administrator", "creator")
    left = old in ("member", "restricted", "administrator", "creator") and new in ("left", "kicked")
    await dbg(f"Kanalda o'zgarish: {uid} ({old} → {new}), havola: {link}")

    if joined:
        if not link:
            await dbg("Havola ma'lum emas: odam taklif havolasi orqali kirmagan.")
            return
        row = q("SELECT user_id FROM users WHERE link=?", (link,), one=True)
        if not row:
            await dbg("Bu havola bazada topilmadi (boshqa havola yoki baza tozalangan).")
            return
        if row[0] == uid:
            await dbg("Odam o'zining havolasi orqali kirdi, hisoblanmaydi.")
            return
        if q("SELECT 1 FROM invites WHERE invited_id=?", (uid,), one=True):
            await dbg("Bu odam avval hisoblangan.")
            return
        q("INSERT INTO invites(invited_id, inviter_id) VALUES(?, ?)", (uid, row[0]), commit=True)
        await dbg(f"✅ Hisoblandi. Taklif qilgan: {row[0]}")
        await check_progress(row[0])
    elif left:
        # Kanaldan chiqib ketgan odam hisobdan olib tashlanadi (soxta takliflarga qarshi)
        q("DELETE FROM invites WHERE invited_id=?", (uid,), commit=True)


# ---------------- Admin paneli ----------------
def admin_kb():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("🎁 G'oliblarni tanlash", callback_data="draw"))
    return kb


@dp.message_handler(commands=["admin"])
async def cmd_admin(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    users = q("SELECT COUNT(*) FROM users", one=True)[0]
    total = count_participants()
    top = q("""SELECT u.name, u.username, COUNT(i.invited_id) AS c
               FROM users u JOIN invites i ON i.inviter_id = u.user_id
               GROUP BY u.user_id ORDER BY c DESC LIMIT 5""")
    top_txt = "\n".join(f"{n+1}. {html.escape(r[0] or '-')} — {r[2]} ta" for n, r in enumerate(top)) or "—"
    await m.answer(
        f"📊 <b>Statistika</b>\n\n"
        f"Botdan foydalanganlar: {users}\n"
        f"O'yin ishtirokchilari: {total}/{GOAL}\n\n"
        f"<b>Eng ko'p taklif qilganlar:</b>\n{top_txt}",
        reply_markup=admin_kb())


@dp.callback_query_handler(lambda c: c.data == "draw")
async def cb_draw(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        await c.answer()
        return
    saved = get_meta("winners")
    if saved:
        await c.message.answer("G'oliblar allaqachon tanlangan:\n\n" + saved)
        await c.answer()
        return
    total = count_participants()
    if total < GOAL:
        await c.answer(f"Hali erta: ishtirokchilar {total}/{GOAL}", show_alert=True)
        return

    rows = q("SELECT user_id, name, username FROM users WHERE participant=1")
    winners = random.sample(rows, len(PRIZES))
    lines = []
    for prize, (uid, name, username) in zip(PRIZES, winners):
        uname = f"@{username}" if username else "username yo'q"
        lines.append(f"{prize}\n{html.escape(name or '-')} ({uname}), ID: <code>{uid}</code>")
        try:
            await bot.send_message(
                uid,
                f"🎉 Tabriklaymiz! Siz o'yinda g'olib bo'ldingiz!\n\n{prize}\n\n"
                f"Sovrinni olish uchun adminga yozing: {ADMIN_USERNAME}")
        except Exception as e:
            logging.warning("G'olibga yozib bo'lmadi %s: %s", uid, e)
    text = "\n\n".join(lines)
    set_meta("winners", text)
    await c.message.answer("🏆 <b>G'oliblar:</b>\n\n" + text)
    await c.answer()


# ---------------- Salomlashuv matnini Telegram ichida o'zgartirish ----------------
@dp.message_handler(commands=["setwelcome"])
async def cmd_setwelcome(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    set_meta("await_welcome", "1")
    await m.answer("✍️ Yangi salomlashuv matnini bitta xabar qilib yuboring.\nBekor qilish: /cancel")


@dp.message_handler(commands=["cancel"])
async def cmd_cancel(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    set_meta("await_welcome", "0")
    await m.answer("Bekor qilindi.")


@dp.message_handler(lambda m: m.from_user.id == ADMIN_ID and get_meta("await_welcome") == "1",
                    content_types=["text"])
async def save_welcome(m: types.Message):
    set_meta("welcome", m.html_text)
    set_meta("await_welcome", "0")
    await m.answer("✅ Saqlandi. Yangi salomlashuv xabari shunday ko'rinadi:")
    await m.answer(m.html_text, reply_markup=welcome_kb())


async def on_startup(dp):
    global CHANNEL_ID, BOT_USERNAME
    BOT_USERNAME = (await bot.get_me()).username
    try:
        chat = await bot.get_chat(CHANNEL)
        CHANNEL_ID = chat.id
        me = await bot.get_me()
        member = await bot.get_chat_member(CHANNEL_ID, me.id)
        logging.info("Kanal: %s, bot statusi: %s", CHANNEL_ID, member.status)
        if member.status != "administrator":
            await bot.send_message(
                ADMIN_ID,
                f"⚠️ Bot {CHANNEL} kanalida admin emas! Takliflar hisoblanishi uchun botni kanalga admin qiling.")
        elif not getattr(member, "can_invite_users", True):
            await bot.send_message(
                ADMIN_ID,
                "⚠️ Botga «Obunachilarni qo'shish» (invite users) huquqi berilmagan. Admin huquqlarida uni yoqing.")
        else:
            await bot.send_message(ADMIN_ID, f"✅ Bot ishga tushdi. {CHANNEL} kanalida admin, huquqlar to'g'ri.")
    except Exception as e:
        logging.error("Kanalni tekshirib bo'lmadi: %s", e)
        try:
            await bot.send_message(ADMIN_ID, f"⚠️ Kanalni tekshirib bo'lmadi ({CHANNEL}): {e}")
        except Exception:
            pass


if __name__ == "__main__":
    init_db()
    executor.start_polling(dp, skip_updates=True, on_startup=on_startup,
                           allowed_updates=["message", "callback_query", "chat_member"])
