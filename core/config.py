import os

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on", "ja"}


TOKEN = os.getenv("DISCORD_TOKEN", "")
OWNER_IDS = {int(x) for x in os.getenv("OWNER_IDS", "").replace(" ", "").split(",") if x.isdigit()}
DEFAULT_PREFIX = os.getenv("DEFAULT_PREFIX", ".")
BOT_NAME = os.getenv("BOT_NAME", "SECURE")  # naam die de bot zelf laat zien (paneel, logs, kaartjes)
# Extra prefix(en) alleen voor spellen, bv. "wcf all" of "w cf all". Hoofdletters maken niet uit.
GAME_PREFIXES = [p.strip() for p in os.getenv("GAME_PREFIX", "w").split(",") if p.strip()]
# Animaties in de spellen (draaiende munt, rollende slots, uitdraaiend roulettewiel). Uit = direct de uitslag.
GAME_ANIMATIONS = _bool("GAME_ANIMATIONS", True)

DASHBOARD_ENABLED = _bool("DASHBOARD_ENABLED", True)
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "8080"))
DASHBOARD_URL = os.getenv("DASHBOARD_URL", f"http://localhost:{DASHBOARD_PORT}").rstrip("/")
CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
DASHBOARD_SECRET = os.getenv("DASHBOARD_SECRET", "change-me")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
# Gratis key van last.fm/api voor de .fm commands
LASTFM_API_KEY = os.getenv("LASTFM_API_KEY", "")
# Gratis key van developers.giphy.com voor het .gif command
GIPHY_API_KEY = os.getenv("GIPHY_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "claude-opus-5-5")  # goedkoper: claude-sonnet-5-5 of claude-haiku-5-5
AI_MAX_PER_HOUR = int(os.getenv("AI_MAX_PER_HOUR", "60"))  # max AI-antwoorden per server per uur (bespaart tokens)
WHISPER_LOCAL_MODEL = os.getenv("WHISPER_LOCAL_MODEL", "base")
YTDLP_COOKIES = os.getenv("YTDLP_COOKIES", "")
# Icoon voor cash (de stapel biljetten). Leeg = de bot maakt zelf de app-emoji "sensa_cash".
CASH_EMOJI = os.getenv("CASH_EMOJI", "").strip()

DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "bot.db"))

MODERN_UI = _bool("MODERN_UI", False)  # true = elk embed-bericht wordt een Components V2-kaart (core/ui.py)

COLOR = 0x2B2D31
COLOR_OK = 0x57F287
COLOR_ERR = 0xED4245
COLOR_WARN = 0xFEE75C
