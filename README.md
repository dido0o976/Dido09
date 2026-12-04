# Anime World — Render Free Web Service

## Render sozlamalari
- **Service type:** Web Service
- **Plan:** Free
- **Runtime:** Python
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `python main.py`
- **Health check path:** `/health`
- `render.yaml` bilan deploy qilsangiz sozlamalar avtomatik olinadi.

## Environment Variables
Render Dashboard → Environment bo‘limida quyidagilarni kiriting:
- `BOT_TOKEN` — BotFather bergan token
- `OWNER_ID` — egasining Telegram ID raqami
- `TIMEZONE` — `Asia/Tashkent`
- `WEBHOOK_PATH` — `/webhook`
- `WEBHOOK_SECRET` — maxfiy tasodifiy matn (Blueprint orqali deploy qilinsa avtomatik yaratiladi)

Render o‘zi `RENDER_EXTERNAL_URL` va `PORT` qiymatlarini beradi. Ularni qo‘lda kiritmang.

## Deploy
1. ZIP ichidagi fayllarni GitHub repository root qismiga yuklang.
2. Render → New → Web Service → GitHub repository tanlang.
3. Free plan tanlang.
4. Build command: `pip install -r requirements.txt`.
5. Start command: `python main.py`.
6. Environment Variables ni kiriting va Deploy qiling.
7. Deploy tugagach brauzerda `https://SIZNING-SERVICE.onrender.com/health` ochib, `status: ok` javobini tekshiring.
8. Telegram botga `/start`, admin panel uchun `/admin` yuboring.

## Muhim: bepul tarif cheklovlari
- Render Free Web Service faol bo‘lmasa taxminan 15 daqiqadan keyin uxlaydi; keyingi so‘rovda qayta ishga tushishi vaqt oladi. Shu sababli bot 24/7 uzluksiz ishlashi kafolatlanmaydi.
- Free Web Service fayl tizimi doimiy saqlash uchun mo‘ljallanmagan. Ushbu loyiha SQLite bazasidan foydalanadi, shuning uchun servis qayta deploy/restart bo‘lganda ma’lumotlar yo‘qolishi mumkin. Doimiy ma’lumot saqlash uchun keyinchalik tashqi ma’lumotlar bazasi ulash kerak.
- Bepul servis uyqu holatida bo‘lsa, Telegram webhook xabarlari kechikishi yoki qayta urinishga tushishi mumkin.

## Bot funksiyalari
- Anime qo‘shish, qism qo‘shish
- Sevimlilar, qidiruv, kod orqali topish, yangi animelar
- Majburiy obuna kanallari
- Post kanallari va rejalashtirilgan/takroriy postlar
- Admin tayinlash, bloklash, statistika
- Har qanday admin jarayonini `❌ Bekor qilish` bilan to‘xtatish

## Kanal sozlamalari
- Majburiy obuna tekshiruvi uchun botni kanalda admin qiling.
- Post yuborish uchun botni post kanalida post yozish huquqi bilan admin qiling.
- Kanalni `@username` yoki `-100...` ID ko‘rinishida kiriting.
