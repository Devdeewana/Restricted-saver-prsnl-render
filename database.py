import time
from motor.motor_asyncio import AsyncIOMotorClient
from config import Config

client = AsyncIOMotorClient(Config.MONGO_URI, serverSelectionTimeoutMS=5000)
db = client['restricted_saver_bot']
users_col = db['users']
settings_col = db['settings']

async def validate_connection():
    try:
        await client.admin.command("ping")
        return True
    except Exception as e:
        print(f"❌ MongoDB Connection Failed: {e}")
        return False

async def add_user(user_id):
    user_id = int(user_id)
    await users_col.update_one(
        {"user_id": user_id},
        {"$setOnInsert": {
            "premium": False,
            "premium_expiry": 0,
            "daily_usage": 0,
            "last_reset": int(time.time()),
            "session_string": None
        }},
        upsert=True
    )

async def get_user(user_id):
    user_id = int(user_id)
    user = await users_col.find_one({"user_id": user_id})
    if not user:
        return {"premium": False, "premium_expiry": 0, "daily_usage": 0, "last_reset": int(time.time())}

    if user.get("premium") and user.get("premium_expiry", 0) < int(time.time()):
        await users_col.update_one({"user_id": user_id}, {"$set": {"premium": False}})
        user["premium"] = False
    return user

async def check_limit_only(user_id, amount):
    user = await get_user(user_id)
    if user.get("premium"):
        return True, 0

    current_time = int(time.time())

    if current_time - user.get("last_reset", 0) > 86400:
        await users_col.update_one(
            {"user_id": int(user_id)},
            {"$set": {"daily_usage": 0, "last_reset": current_time}},
            upsert=True
        )
        user["daily_usage"] = 0

    if user.get("daily_usage", 0) + amount > Config.FREE_DAILY_LIMIT:
        return False, max(0, Config.FREE_DAILY_LIMIT - user.get("daily_usage", 0))
    return True, Config.FREE_DAILY_LIMIT - (user.get("daily_usage", 0) + amount)

async def increment_usage(user_id, amount=1):
    user_id = int(user_id)
    current_time = int(time.time())

    user = await get_user(user_id)
    if user.get("premium"):
        return

    await users_col.update_one(
        {"user_id": user_id},
        {
            "$inc": {"daily_usage": amount},
            "$setOnInsert": {
                "premium": False,
                "premium_expiry": 0,
                "last_reset": current_time,
                "session_string": None
            }
        },
        upsert=True
    )

async def set_premium(user_id, days):
    user_id = int(user_id)
    expiry = int(time.time()) + (days * 86400)
    await users_col.update_one(
        {"user_id": user_id},
        {"$set": {"premium": True, "premium_expiry": expiry}},
        upsert=True
    )

async def set_user_session(user_id, session_string):
    user_id = int(user_id)
    await users_col.update_one({"user_id": user_id}, {"$set": {"session_string": session_string}}, upsert=True)

async def get_user_session(user_id):
    user_id = int(user_id)
    user = await users_col.find_one({"user_id": user_id})
    return user.get("session_string") if user else None

async def remove_user_session(user_id):
    user_id = int(user_id)
    await users_col.update_one({"user_id": user_id}, {"$set": {"session_string": None}})

async def get_setting(user_id, key):
    user_id = int(user_id)
    doc = await settings_col.find_one({"user_id": user_id})
    return doc.get(key) if doc else None

async def set_setting(user_id, key, value):
    user_id = int(user_id)
    await settings_col.update_one({"user_id": user_id}, {"$set": {key: value}}, upsert=True)

async def remove_setting(user_id, key):
    user_id = int(user_id)
    await settings_col.update_one({"user_id": user_id}, {"$unset": {key: ""}})
