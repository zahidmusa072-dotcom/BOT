"""Start de Sensa-bot.

Gebruikt dezelfde code als de hoofdbot (cogs, dashboard), maar met de
instellingen uit sensa/.env en een eigen database (data/sensa.db).

Starten vanuit de hoofdmap van de repo:
    python sensa/bot.py
"""
import asyncio
import os
import sys

from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# Eerst sensa/.env laden, dan pas de config importeren: core.config roept zelf
# load_dotenv() aan, maar die overschrijft geen waarden die al gezet zijn.
if not load_dotenv(os.path.join(HERE, ".env"), override=True):
    print("sensa/.env ontbreekt. Kopieer sensa/.env.example naar sensa/.env en vul je token in.")
    sys.exit(1)
db_path = os.environ.get("DB_PATH") or os.path.join("data", "sensa.db")
if not os.path.isabs(db_path):
    db_path = os.path.join(ROOT, db_path)
os.environ["DB_PATH"] = db_path
os.makedirs(os.path.dirname(db_path), exist_ok=True)

# De map sensa/ uit het zoekpad halen, anders laadt "import bot" dit bestand zelf.
sys.path = [p for p in sys.path if os.path.abspath(p or ".") != HERE]
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import bot  # noqa: E402  (pas na het laden van sensa/.env)

if __name__ == "__main__":
    try:
        asyncio.run(bot.main())
    except KeyboardInterrupt:
        pass
