import os
import asyncio
import time
import re
from pyrogram import Client, filters
from pyrogram.errors import (
    FloodWait, ChatForbidden, ChannelPrivate, ChatForwardsRestricted,
    ChannelInvalid, MessageIdInvalid, ChatAdminRequired,
    SessionPasswordNeeded, PhoneCodeInvalid, PhoneNumberInvalid
)
from pyrogram.types import InputMediaPhoto, InputMediaVideo, InputMediaDocument, InputMediaAudio
from config import Config
from database import *
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
    do_HEAD = do_GET
    def log_message(self, *args):
        pass


def run_health_server():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), Health).serve_forever()


# Initialize Bot
app = Client("saver_bot", api_id=Config.API_ID, api_hash=Config.API_HASH, bot_token=Config.BOT_TOKEN)

# Initialize Default Userbot (Owner) if SESSION_STRING is provided
default_userbot = None
if Config.SESSION_STRING:
    default_userbot = Client("saver_userbot", api_id=Config.API_ID, api_hash=Config.API_HASH, session_string=Config.SESSION_STRING)

active_tasks = {}
login_states = {}


def parse_link(link: str):
    private_match = re.match(r"https?://t\.me/c/(\d+)/(\d+)(?:-(\d+))?", link)
    if private_match:
        chat_str = private_match.group(1)
        if chat_str.startswith("100"):
            chat = int(f"-{chat_str}")
        else:
            chat = int(f"-100{chat_str}")
        start = int(private_match.group(2))
        end = int(private_match.group(3)) if private_match.group(3) else start
        return chat, start, end

    public_match = re.match(r"https?://t\.me/([a-zA-Z0-9_]+)/(\d+)(?:-(\d+))?", link)
    if public_match:
        chat = public_match.group(1)
        start = int(public_match.group(2))
        end = int(public_match.group(3)) if public_match.group(3) else start
        return chat, start, end
    return None, None, None


async def modify_caption(user_id, original_caption):
    caption = original_caption or ""

    replace_rules = await get_setting(user_id, "replace")
    if replace_rules and isinstance(replace_rules, dict):
        for old, new in replace_rules.items():
            caption = caption.replace(old, new)

    delete_rules = await get_setting(user_id, "delete")
    if delete_rules and isinstance(delete_rules, list):
        for word in delete_rules:
            caption = caption.replace(word, "")

    footer = await get_setting(user_id, "footer")
    if footer:
        caption += f"\n\n{footer}"
    return caption


async def process_media(client, message, ubot, chat_id, msg_id, target_chat):
    user_id = message.from_user.id
    max_retries = 3
    attempt = 0

    while attempt < max_retries:
        try:
            msg = await ubot.get_messages(chat_id, msg_id)
            if not msg or msg.empty or msg.service:
                return False

            caption_above = await get_setting(user_id, "caption_above")
            custom_caption = await modify_caption(user_id, msg.caption)

            try:
                if not msg.media_group_id:
                    log_msg = await ubot.copy_message(Config.LOG_CHANNEL, chat_id, msg_id)
                    if caption_above and custom_caption:
                        await client.send_message(target_chat, custom_caption)
                        custom_caption = ""
                    await client.copy_message(
                        chat_id=target_chat, from_chat_id=Config.LOG_CHANNEL,
                        message_id=log_msg.id, caption=custom_caption
                    )
                    return True
                else:
                    media_group = await ubot.get_media_group(chat_id, msg_id)
                    if media_group[0].id != msg.id:
                        return False

                    log_msgs = await ubot.copy_media_group(Config.LOG_CHANNEL, chat_id, msg.id)
                    if not log_msgs:
                        return False

                    if caption_above and custom_caption:
                        await client.send_message(target_chat, custom_caption)
                        custom_caption = ""

                    fetched_msgs = await client.get_messages(Config.LOG_CHANNEL, [m.id for m in log_msgs])
                    # Defensive: keep media in original order
                    fetched_msgs.sort(key=lambda m: m.id)

                    media_list = []
                    for i, l_msg in enumerate(fetched_msgs):
                        cap = custom_caption if i == 0 else ""
                        if l_msg.photo:
                            media_list.append(InputMediaPhoto(media=l_msg.photo.file_id, caption=cap))
                        elif l_msg.video:
                            media_list.append(InputMediaVideo(media=l_msg.video.file_id, caption=cap))
                        elif l_msg.document:
                            media_list.append(InputMediaDocument(media=l_msg.document.file_id, caption=cap))
                        elif l_msg.audio:
                            media_list.append(InputMediaAudio(media=l_msg.audio.file_id, caption=cap))

                    if media_list:
                        await client.send_media_group(target_chat, media_list)
                    return True

            except ChatForwardsRestricted:
                if msg.media_group_id:
                    return False

                file_path = await ubot.download_media(msg)
                try:
                    if msg.video:
                        await client.send_video(target_chat, file_path, caption=custom_caption)
                    elif msg.photo:
                        await client.send_photo(target_chat, file_path, caption=custom_caption)
                    elif msg.document:
                        await client.send_document(target_chat, file_path, caption=custom_caption)
                    elif msg.audio:
                        await client.send_audio(target_chat, file_path, caption=custom_caption)
                finally:
                    if file_path and os.path.exists(file_path):
                        os.remove(file_path)
                return True

        except FloodWait as e:
            wait_time = e.value
            print(f"FloodWait: {wait_time}s. Retry {attempt+1}/{max_retries}")
            await asyncio.sleep(wait_time)
            attempt += 1
            continue
        except (ChatForbidden, ChannelPrivate, ChannelInvalid, MessageIdInvalid, ChatAdminRequired):
            return False
        except Exception as e:
            print(f"Error processing {msg_id}: {e}")
            return False
    return False


# --- Commands ---
@app.on_message(filters.command("start"))
async def start(client, message):
    await add_user(message.from_user.id)
    user = await get_user(message.from_user.id)
    status = "Premium 👑" if user.get("premium") else f"Free (Limit: {Config.FREE_DAILY_LIMIT}/day)"
    text = f"👋 **HI {message.from_user.first_name}**\n\n**Status:** {status}\n\n**Send link like:**\n`https://t.me/ChannelName/101-120`\n\n• **Max 5000 posts**"
    await message.reply(text)


@app.on_message(filters.command("premium"))
async def premium(client, message):
    user = await get_user(message.from_user.id)
    if user and user.get("premium"):
        remaining = int((user.get("premium_expiry", 0) - time.time()) / 86400)
        await message.reply(f"🚀 **Premium Active**\n⏳ **Remaining: {remaining} days**\n\nAap apna account `/login` karke apni ID se download kar sakte hain.")
    else:
        await message.reply(f"❌ **Free User**\nAapki daily limit {Config.FREE_DAILY_LIMIT} files ki hai.\nUnlimited access ke liye owner se premium lein.")


@app.on_message(filters.command("stop"))
async def stop(client, message):
    user_id = message.from_user.id
    if user_id in active_tasks and active_tasks[user_id] == "running":
        active_tasks[user_id] = "stopped"
        await message.reply("⏹️ **Stopping the process...**")
    else:
        await message.reply("❌ **Koi process nahi chal raha hai.**")


@app.on_message(filters.command("set_chat") & filters.private)
async def set_chat(client, message):
    if len(message.command) < 2:
        return await message.reply("Usage: `/set_chat @username` ya `/set_chat -100123456`")
    target = message.command[1]
    user_id = message.from_user.id
    user_session = await get_user_session(user_id)
    ubot = default_userbot
    temp_ubot = None

    if user_session:
        temp_ubot = Client(":memory:", api_id=Config.API_ID, api_hash=Config.API_HASH, session_string=user_session)
        await temp_ubot.start()
        ubot = temp_ubot

    if not ubot:
        return await message.reply("❌ No session available. Please /login first.")

    try:
        chat_obj = await ubot.get_chat(target)
        await set_setting(user_id, "target_chat", chat_obj.id)
        await message.reply(f"✅ Target chat set to: **{chat_obj.title}** (`{chat_obj.id}`)")
    except Exception as e:
        await message.reply(f"❌ **Invalid Chat!** Error: `{e}`")
    finally:
        if temp_ubot:
            await temp_ubot.stop()


@app.on_message(filters.command("remove_chat"))
async def remove_chat(client, message):
    await remove_setting(message.from_user.id, "target_chat")
    await message.reply("✅ Target chat removed. Ab files aapke DM mein aayengi.")


@app.on_message(filters.command("caption_above"))
async def caption_above(client, message):
    current = await get_setting(message.from_user.id, "caption_above")
    if current:
        await remove_setting(message.from_user.id, "caption_above")
        await message.reply("✅ Caption-above disabled.")
    else:
        await set_setting(message.from_user.id, "caption_above", True)
        await message.reply("✅ Caption-above enabled.")


@app.on_message(filters.command("set_replace"))
async def set_replace(client, message):
    if len(message.command) < 3:
        return await message.reply("Usage: `/set_replace old_text new_text`")
    old = message.command[1]
    new = " ".join(message.command[2:])
    rules = await get_setting(message.from_user.id, "replace") or {}
    if not isinstance(rules, dict):
        rules = {}
    rules[old] = new
    await set_setting(message.from_user.id, "replace", rules)
    await message.reply(f"✅ Replace rule added: `{old}` -> `{new}`")


@app.on_message(filters.command("remove_replace"))
async def remove_replace(client, message):
    await remove_setting(message.from_user.id, "replace")
    await message.reply("✅ Saare replace rules hata diye gaye.")


@app.on_message(filters.command("set_delete"))
async def set_delete(client, message):
    if len(message.command) < 2:
        return await message.reply("Usage: `/set_delete text_to_remove`")
    word = " ".join(message.command[1:])
    rules = await get_setting(message.from_user.id, "delete") or []
    if not isinstance(rules, list):
        rules = []
    rules.append(word)
    await set_setting(message.from_user.id, "delete", rules)
    await message.reply(f"✅ Delete rule added: `{word}`")


@app.on_message(filters.command("remove_delete"))
async def remove_delete(client, message):
    await remove_setting(message.from_user.id, "delete")
    await message.reply("✅ Saare delete rules hata diye gaye.")


@app.on_message(filters.command("set_footer"))
async def set_footer(client, message):
    if len(message.command) < 2:
        return await message.reply("Usage: `/set_footer your text`")
    footer = " ".join(message.command[1:])
    await set_setting(message.from_user.id, "footer", footer)
    await message.reply(f"✅ Footer set: `{footer}`")


@app.on_message(filters.command("remove_footer"))
async def remove_footer(client, message):
    await remove_setting(message.from_user.id, "footer")
    await message.reply("✅ Footer remove ho gaya.")


@app.on_message(filters.command("reset_limit") & filters.user(Config.OWNER_ID))
async def reset_limit(client, message):
    if len(message.command) < 2:
        return await message.reply("Usage: `/reset_limit user_id`")
    try:
        uid = int(message.command[1])
        await users_col.update_one({"user_id": uid}, {"$set": {"daily_usage": 0}})
        await message.reply(f"✅ User `{uid}` ki daily limit reset ho gayi.")
    except Exception as e:
        await message.reply(f"Error: {e}")


@app.on_message(filters.command("add_premium") & filters.user(Config.OWNER_ID))
async def add_premium(client, message):
    try:
        args = message.text.split()
        if len(args) < 3:
            return await message.reply("Usage: `/add_premium user_id days`")
        user_id = int(args[1])
        days = int(args[2])
        await set_premium(user_id, days)
        await message.reply(f"✅ User `{user_id}` ko `{days}` din ka premium diya gaya.")
        await client.send_message(user_id, f"🎁 **Congratulations!** Aapko `{days}` din ka premium mil gaya hai. Ab aap `/login` karke apna account link kar sakte hain.")
    except Exception as e:
        await message.reply(f"Error: {e}")


# --- Login / Logout Features ---
@app.on_message(filters.command("login") & filters.private)
async def login_handler(client, message):
    user_id = message.from_user.id
    user = await get_user(user_id)

    if not user.get("premium") and user_id != Config.OWNER_ID:
        return await message.reply("⚠️ **Yeh feature sirf Premium users ke liye hai.**")

    login_states[user_id] = {"step": "phone"}
    await message.reply("📱 **Login Process Started**\n\nApna phone number bhejein (Country code ke saath, e.g., `+919876543210`):\n\n*Cancel karne ke liye `/cancel` bhejein.*")


@app.on_message(filters.command("logout") & filters.private)
async def logout_handler(client, message):
    user_id = message.from_user.id
    session = await get_user_session(user_id)
    if session:
        await remove_user_session(user_id)
        await message.reply("✅ **Logout Successful!**\nAapka account bot se unlink kar diya gaya hai.")
    else:
        await message.reply("❌ Aapne abhi tak koi account link nahi kiya hai.")


@app.on_message(filters.command("cancel") & filters.private)
async def cancel_login(client, message):
    user_id = message.from_user.id
    if user_id in login_states:
        if "client" in login_states[user_id]:
            await login_states[user_id]["client"].disconnect()
        del login_states[user_id]
        await message.reply("❌ Login process cancelled.")
    else:
        await message.reply("Koi active login process nahi hai.")


@app.on_message(filters.text & filters.private & ~filters.regex(r"https?://t\.me/") & ~filters.regex(r"^/"))
async def login_input_handler(client, message):
    user_id = message.from_user.id
    if user_id not in login_states:
        return

    state = login_states[user_id]

    if state["step"] == "phone":
        phone = message.text.strip()
        if not phone.startswith("+"):
            return await message.reply("❌ Format galat hai. Please `+` ke saath number bhejein (e.g., `+919876543210`).")

        temp_client = Client(":memory:", api_id=Config.API_ID, api_hash=Config.API_HASH, in_memory=True)
        await temp_client.connect()

        try:
            sent_code = await temp_client.send_code(phone)
            state["client"] = temp_client
            state["phone"] = phone
            state["phone_code_hash"] = sent_code.phone_code_hash
            state["step"] = "otp"
            await message.reply("✅ OTP bhej diya gaya hai.\n\nPlease apna OTP bhejein (jaise: `12345`):")
        except PhoneNumberInvalid:
            await temp_client.disconnect()
            del login_states[user_id]
            await message.reply("❌ Phone number invalid hai. Please sahi number bhejein.")
        except Exception as e:
            await temp_client.disconnect()
            del login_states[user_id]
            await message.reply(f"❌ OTP bhejne mein error aaya: `{e}`")

    elif state["step"] == "otp":
        otp = message.text.strip()
        temp_client = state["client"]
        phone = state["phone"]
        code_hash = state["phone_code_hash"]

        try:
            await temp_client.sign_in(phone, code_hash, otp)
            session_string = await temp_client.export_session_string()
            await temp_client.disconnect()
            del login_states[user_id]

            await set_user_session(user_id, session_string)
            await message.reply(f"🎉 **Login Successful!**\n\nAb aapke links aapke hi account se download honge.")

        except SessionPasswordNeeded:
            state["step"] = "password"
            await message.reply("🔐 Aapke account par 2-Step Verification enabled hai.\n\nPlease apna **Password** bhejein:")
        except PhoneCodeInvalid:
            await message.reply("❌ OTP galat hai. Please sahi OTP bhejein ya `/cancel` karke dobara try karein.")
        except Exception as e:
            await temp_client.disconnect()
            del login_states[user_id]
            await message.reply(f"❌ Login fail ho gaya. Error: `{e}`")

    elif state["step"] == "password":
        password = message.text.strip()
        temp_client = state["client"]

        try:
            await temp_client.check_password(password)
            session_string = await temp_client.export_session_string()
            await temp_client.disconnect()
            del login_states[user_id]

            await set_user_session(user_id, session_string)
            await message.reply(f"🎉 **Login Successful!**\n\nAb aapke links aapke hi account se download honge.")

        except Exception as e:
            await temp_client.disconnect()
            del login_states[user_id]
            await message.reply(f"❌ Password galat hai ya koi error aaya: `{e}`")


# --- Main Link Handler ---
@app.on_message(filters.text & filters.private & filters.regex(r"https?://t\.me/"))
async def link_handler(client, message):
    if message.text.startswith("/"):
        return
    user_id = int(message.from_user.id)

    # FIX: Block new batch while previous one is still stopping (race condition)
    if user_id in active_tasks:
        if active_tasks[user_id] == "stopped":
            return await message.reply("⏳ Pichhla batch ruk raha hai (FloodWait ke kaaran thoda samay lag sakta hai). Rukne ke baad dobara bhejein.")
        return await message.reply("❌ **Aapka ek batch pehle se chal raha hai!**\nPehle use `/stop` karein.")

    link = message.text.strip()
    chat, start, end = parse_link(link)
    if not chat:
        return await message.reply("❌ Invalid link format.")

    total = end - start + 1
    # FIX: Validate range
    if total < 1 or total > 5000:
        return await message.reply("❌ Range galat hai ya 5000 se zyada hai.")

    allowed, remaining = await check_limit_only(user_id, total)
    if not allowed:
        return await message.reply(f"⚠️ **Daily Limit Exceeded!**\nAapki aaj ki limit khatam ho gayi hai. (Remaining: {remaining} files)\nUnlimited ke liye `/premium` lein.")

    user_session = await get_user_session(user_id)
    ubot = None
    temp_ubot = None

    if user_session:
        temp_ubot = Client(":memory:", api_id=Config.API_ID, api_hash=Config.API_HASH, session_string=user_session)
        await temp_ubot.start()
        ubot = temp_ubot
    elif default_userbot:
        ubot = default_userbot
    else:
        return await message.reply("❌ **No active session found.**\nPlease `/login` karke apna account link karein.")

    status_msg = await message.reply("🔍 **Checking channel access...**")
    try:
        await ubot.get_chat(chat)
    except Exception as e:
        if temp_ubot:
            await temp_ubot.stop()
        return await status_msg.edit(f"❌ **Cannot access channel!**\nError: `{e}`")

    target_chat = await get_setting(user_id, "target_chat") or user_id
    await status_msg.edit(f"⏳ **Processing:** `{chat}` from `{start}` to `{end}`\n\n*Use `/stop` to halt.*")

    active_tasks[user_id] = "running"
    PROCESS_DELAY = 10   # seconds
    EDIT_EVERY = 3
    sent = 0
    skipped = 0
    processed = 0
    last_edit = 0.0

    def progress_text():
        pct = int(processed * 100 / total) if total else 100
        return (
            "**⏳ 𝙋𝙍𝙊𝘾𝙀𝙎𝙎𝙄𝙉𝙂...**\n"
            f"**📊 {pct}% 𝘾𝙊𝙈𝙋𝙇𝙀𝙏𝙀𝘿**\n"
            f"**📩 {sent}/{total} 𝙎𝙀𝙉𝙏**\n"
            f"**⏭ {skipped} 𝙎𝙆𝙄𝙋𝙋𝙀𝘿**"
        )

    async def safe_edit(text):
        try:
            await status_msg.edit(text)
        except Exception:
            pass

    try:
        for msg_id in range(start, end + 1):
            if active_tasks.get(user_id) == "stopped":
                await safe_edit(
                    "**⏹ 𝙎𝙏𝙊𝙋𝙋𝙀𝘿 𝘽𝙔 𝙐𝙎𝙀𝙍**\n\n"
                    f"**📩 𝙎𝙀𝙉𝙏: {sent}**\n"
                    f"**⏭ 𝙎𝙆𝙄𝙋𝙋𝙀𝘿: {skipped}**\n"
                    f"**🚀 𝙏𝙊𝙏𝘼𝙇: {processed}**"
                )
                break

            success = await process_media(client, message, ubot, chat, msg_id, target_chat)
            processed += 1
            if success:
                await increment_usage(user_id, 1)
                sent += 1
            else:
                skipped += 1

            now = time.time()
            if now - last_edit >= EDIT_EVERY:
                await safe_edit(progress_text())
                last_edit = now

            await asyncio.sleep(PROCESS_DELAY)

        if active_tasks.get(user_id) != "stopped":
            await safe_edit(
                "**✅ 𝘾𝙊𝙈𝙋𝙇𝙀𝙏𝙀𝘿 𝙎𝙐𝘾𝘾𝙀𝙎𝙎𝙁𝙐𝙇𝙇𝙔**\n\n"
                f"**📩 𝙎𝙀𝙉𝙏: {sent}**\n"
                f"**⏭ 𝙎𝙆𝙄𝙋𝙋𝙀𝘿: {skipped}**\n"
                f"**🚀 𝙏𝙊𝙏𝘼𝙇: {processed}**"
            )

    finally:
        if user_id in active_tasks:
            del active_tasks[user_id]
        if temp_ubot:
            await temp_ubot.stop()


async def main():
    try:
        Config.validate()
    except ValueError as e:
        print(e)
        return

    if not await validate_connection():
        return

    if default_userbot:
        print("Starting Default Owner Userbot...")
        await default_userbot.start()
    else:
        print("⚠️ No SESSION_STRING in .env. Relying on user /login.")

    print("Starting Bot...")
    await app.start()

    try:
        await app.get_chat(Config.LOG_CHANNEL)
        print("ℹ️ LOG_CHANNEL accessible. Ensure bot is admin there.")
    except Exception:
        print("⚠️ CRITICAL WARNING: Bot cannot access LOG_CHANNEL! Files will fail.")

    print("✅ Bot is running successfully!")

    try:
        await asyncio.Event().wait()
    finally:
        print("Shutting down gracefully...")
        await app.stop()
        if default_userbot:
            await default_userbot.stop()
        client.close()


if __name__ == "__main__":
    threading.Thread(target=run_health_server, daemon=True).start()
    loop = asyncio.get_event_loop()
    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        print("Bot stopped by user.")
