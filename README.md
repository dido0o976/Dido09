# Dido Anime Bot — admin tuzatilgan versiya

GitHub repository ichidagi `main.py`, `admin_menu.py`, `requirements.txt` fayllarini shu ZIP ichidagilari bilan almashtiring. `.env.example` dagi qiymatlarni Render Environment Variables bo‘limiga kiriting.

Render: Web Service → Free; Build: `pip install -r requirements.txt`; Start: `python main.py`; Health Check: `/health`.

`OWNER_ID` ga bot egasining Telegram raqamini kiriting. Admin FSM bosqichlarida barcha matn/media javoblari ishlaydi; catch-all handler faol FSM holatidagi xabarlarni ushlab qolmaydi.

Eslatma: Render Free disk doimiy emas; restart/deployda SQLite ma'lumotlari yo‘qolishi mumkin.
