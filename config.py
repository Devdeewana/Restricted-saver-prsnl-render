import os
from dotenv import load_dotenv

load_dotenv()

def get_int(env_var, default=0):
    try:
        val = os.getenv(env_var, str(default))
        return int(val)
    except ValueError:
        return default

class Config:
    API_ID = get_int("API_ID", 0)
    API_HASH = os.getenv("API_HASH", "")
    BOT_TOKEN = os.getenv("BOT_TOKEN", "")
    SESSION_STRING = os.getenv("SESSION_STRING", "")
    MONGO_URI = os.getenv("MONGO_URI", "")
    OWNER_ID = get_int("OWNER_ID", 0)
    LOG_CHANNEL = get_int("LOG_CHANNEL", 0)
    FREE_DAILY_LIMIT = 50

    @classmethod
    def validate(cls):
        missing = []
        if not cls.API_ID: missing.append("API_ID")
        if not cls.API_HASH: missing.append("API_HASH")
        if not cls.BOT_TOKEN: missing.append("BOT_TOKEN")
        if not cls.MONGO_URI: missing.append("MONGO_URI")
        if not cls.OWNER_ID: missing.append("OWNER_ID")
        if not cls.LOG_CHANNEL: missing.append("LOG_CHANNEL")

        if missing:
            raise ValueError(f"❌ Missing required environment variables: {', '.join(missing)}")
