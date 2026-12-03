# 📥 Atul New Res Bot (Restricted Content Saver)

Yeh ek powerful Telegram Bot hai jo public/private restricted channels se media save karta hai.

## ✨ Features
- User/Admin ke apne account se `/login` karke download karna.
- Premium System (50 files daily free limit).
- Batch processing (Max 5000 posts).
- Custom Captions (Replace, Delete, Footer, Above).
- Album support with custom caption.

## ⚙️ Environment Variables
- `API_ID`: my.telegram.org se
- `API_HASH`: my.telegram.org se
- `BOT_TOKEN`: @BotFather se
- `SESSION_STRING`: (Optional) Owner account ka session.
- `MONGO_URI`: MongoDB Atlas connection string.
- `OWNER_ID`: Aapki Telegram ID.
- `LOG_CHANNEL`: Private channel ID (Bot ko wahan Admin banayein).

## 🚀 Deployment Steps (Koyeb / Railway / Render)
1. Repo ko fork karein.
2. Deployment platform par GitHub repo connect karein.
3. Environment Variables section mein saare variables add karein.
4. Build Command: `pip install -r requirements.txt`
5. Start Command: `python bot.py`
6. MongoDB Atlas mein Network Access ko **specific IP** ke liye allow karein (production ke liye). 
   - ⚠️ Agar aap beginner hain aur IP management nahi kar sakte, toh `0.0.0.0/0` use karein. Lekin **production ke liye yeh best practice nahi hai**. Koyeb/Railway ke static IPs whitelist karein.

## 🔒 Security Notes (Important)
- **Session String**: Kisi bhi haal mein apni main ID ka session string kisi third-party ko na dein.
- **OTP/2FA**: Bot `/login` mein OTP collect karta hai, isliye `SESSION_STRING` ko MongoDB mein encrypted rakhna production mein zaroori hai. Filhaal plain text hai.
- **MongoDB**: Public database ke liye strong password use karein aur IP whitelist rakhein.

## 🛠️ Troubleshooting
- **Bot files save nahi kar raha?** Bot ko `LOG_CHANNEL` mein Admin banayein.
- **MongoDB Error?** Check karein `MONGO_URI` sahi hai aur IP whitelisted hai.
- **Login Fail?** Country Code (`+91`) ke saath number bhejein.
