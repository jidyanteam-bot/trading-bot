"""Console + optional Telegram notifications."""
from __future__ import annotations

import logging
import os

log = logging.getLogger("bot")


class Notifier:
    def __init__(self, cfg: dict):
        self.token = os.getenv("TELEGRAM_BOT_TOKEN") or cfg.get("telegram_token")
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id")

    def send(self, text: str):
        log.info(text.replace("\n", " | "))
        if not (self.token and self.chat_id):
            return
        try:
            import requests
            requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                          json={"chat_id": self.chat_id, "text": text}, timeout=10)
        except Exception as e:  # never let notifications crash the bot
            log.warning("telegram failed: %s", e)
