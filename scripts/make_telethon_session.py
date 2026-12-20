"""Run once on your own PC to log in the (secondary) Telegram account and print TG_SESSION.

  python scripts/make_telethon_session.py

Telegram sends a login code to that account. Type it here (it stays on your PC).
Copy the printed string into the GitHub secret TG_SESSION. Treat it like a password:
anyone holding it can use that Telegram account. To revoke it: Telegram → Settings → Devices.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telethon.sessions import StringSession  # noqa: E402
from telethon.sync import TelegramClient  # noqa: E402

from common import config  # noqa: E402

with TelegramClient(StringSession(), int(config.require("TG_API_ID")), config.require("TG_API_HASH")) as c:
    print("\nTG_SESSION=" + c.session.save())
