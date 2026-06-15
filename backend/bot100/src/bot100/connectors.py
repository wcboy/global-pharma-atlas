"""
BOT100 Omni-Channel Connectors
Real HTTP implementations for Telegram, Feishu, Xiaohongshu.
Used by worker_daemon.py and ProSpec Circuit Breaker escalation.
"""

import json
import logging
import os
import time
from typing import Any

import requests

logger = logging.getLogger("BOT100_Connectors")


# ---------------------------------------------------------------------------
#  Telegram Bot API Connector
# ---------------------------------------------------------------------------

class TelegramConnector:
    """
    Sends messages via Telegram Bot API.
    Token loaded from env TG_BOT100_TOKEN or passed directly.
    """

    BASE_URL = "https://api.telegram.org/bot{token}/{method}"
    MAX_MESSAGE_LEN = 4096  # Telegram single-message limit

    # Characters that must be escaped in MarkdownV2
    _MDV2_ESCAPE = r'_*[]()~`>#+-=|{}.!'

    def __init__(self, token: str = ""):
        self.token = token or os.getenv("TG_BOT100_TOKEN", "")
        self._default_chat_id = os.getenv("TG_BOT100_CHAT_ID", "")
        if not self.token:
            logger.warning("TelegramConnector: No token provided. send_message will be a no-op.")

    @classmethod
    def escape_markdown(cls, text: str) -> str:
        """Escape special characters for Telegram MarkdownV2."""
        out = []
        for ch in text:
            if ch in cls._MDV2_ESCAPE:
                out.append("\\" + ch)
            else:
                out.append(ch)
        return "".join(out)

    @staticmethod
    def format_link(text: str, url: str) -> str:
        """Format a clickable link for MarkdownV2: [text](url)."""
        # Display text: escape all MarkdownV2 special chars
        safe_text = TelegramConnector.escape_markdown(text)
        # URL: only escape ) and \ per Telegram V2 spec
        safe_url = url.replace("\\", "\\\\").replace(")", "\\)")
        return f"[{safe_text}]({safe_url})"

    def _api(self, method: str, payload: dict, timeout: int = 15) -> dict:
        """Low-level Telegram API call with retry."""
        if not self.token:
            logger.warning(f"[Telegram] Skipped {method}: no token configured")
            return {"ok": False, "description": "no token"}

        url = self.BASE_URL.format(token=self.token, method=method)
        last_err = None
        for attempt in range(3):
            try:
                resp = requests.post(url, json=payload, timeout=timeout)
                data = resp.json()
                if data.get("ok"):
                    return data
                # Telegram rate limit: retry after 1s
                logger.warning(f"[Telegram] API error (attempt {attempt+1}): {data}")
                time.sleep(1)
                last_err = data
            except requests.RequestException as e:
                logger.error(f"[Telegram] Network error (attempt {attempt+1}): {e}")
                last_err = str(e)
                time.sleep(2)
        return {"ok": False, "description": f"all retries failed: {last_err}"}

    def send_message(
        self,
        text: str,
        chat_id: str = "",
        parse_mode: str = "MarkdownV2",
        auto_escape: bool = True,
    ) -> dict:
        """
        Send a text message. Auto-splits if > 4096 chars.

        parse_mode:
            "MarkdownV2" (default) — full spec, supports links [text](url).
            "Markdown" — legacy v1, fragile with special chars.
            "HTML" — <a href="url">text</a> links.

        auto_escape:
            When True and parse_mode is MarkdownV2, automatically escape
            special characters in plain text. If your text already contains
            properly formatted MarkdownV2 markup, set auto_escape=False.
        """
        target = chat_id or self._default_chat_id
        if not target:
            logger.warning("[Telegram] No chat_id provided and no default set.")
            return {"ok": False, "description": "no chat_id"}

        # Auto-escape for MarkdownV2 to prevent parse errors
        if auto_escape and parse_mode == "MarkdownV2":
            text = self._auto_escape_markdown_v2(text)

        results = []
        # Split long messages
        chunks = [text[i:i + self.MAX_MESSAGE_LEN]
                  for i in range(0, len(text), self.MAX_MESSAGE_LEN)]
        for chunk in chunks:
            result = self._api("sendMessage", {
                "chat_id": target,
                "text": chunk,
                "parse_mode": parse_mode,
            })
            # If V2 fails due to parse error, retry without parse_mode (plain text)
            if not result.get("ok") and parse_mode == "MarkdownV2":
                logger.warning("[Telegram] MarkdownV2 parse failed, retrying as plain text")
                result = self._api("sendMessage", {
                    "chat_id": target,
                    "text": chunk,
                })
            results.append(result)
        return results[-1] if results else {"ok": False}

    @staticmethod
    def _auto_escape_markdown_v2(text: str) -> str:
        """
        Smart-escape MarkdownV2: preserves intentional markup like [text](url),
        **bold**, `code`, while escaping stray special chars in plain text.
        """
        import re
        # Preserve already-formatted links: [display text](url)
        # and bold/italic/code spans
        preserve_re = re.compile(
            r'(\[.*?\]\(.*?\))'       # links [text](url)
            r'|(\*[^\*]+\*)'          # bold *text* (TG V2)
            r'|(__.*?__)'             # underline __text__
            r'|(_[^_]+_)'             # italic _text_
            r'|(~[^~]+~)'             # strikethrough
            r'|(\|\|[^|]+\|\|)'       # spoiler
            r'|(`[^`]+`)'             # inline code
            r'|(```[\s\S]*?```)'      # code blocks
        )

        parts = []
        last = 0
        for m in preserve_re.finditer(text):
            # Escape the text between preserved segments
            before = text[last:m.start()]
            parts.append(TelegramConnector.escape_markdown(before))
            # Keep the preserved segment as-is
            parts.append(m.group(0))
            last = m.end()
        # Escape remaining text
        parts.append(TelegramConnector.escape_markdown(text[last:]))
        return "".join(parts)

    def send_document(
        self,
        file_path: str,
        chat_id: str = "",
        caption: str = "",
    ) -> dict:
        """Send a file as document."""
        target = chat_id or self._default_chat_id
        if not self.token or not target:
            return {"ok": False, "description": "no token or chat_id"}
        url = self.BASE_URL.format(token=self.token, method="sendDocument")
        try:
            with open(file_path, "rb") as f:
                resp = requests.post(url, data={
                    "chat_id": target,
                    "caption": caption[:1024],  # Telegram caption limit
                }, files={"document": f}, timeout=60)
                return resp.json()
        except Exception as e:
            logger.error(f"[Telegram] send_document failed: {e}")
            return {"ok": False, "description": str(e)}


# ---------------------------------------------------------------------------
#  Feishu (Lark) Webhook Connector
# ---------------------------------------------------------------------------

class FeishuConnector:
    """
    Sends notifications via Feishu Incoming Webhook.
    For richer interactions, use Open API with app_id/app_secret.
    """

    def __init__(
        self,
        webhook_url: str = "",
        app_id: str = "",
        app_secret: str = "",
    ):
        self.webhook_url = webhook_url or os.getenv("FEISHU_WEBHOOK", "")
        self.app_id = app_id or os.getenv("FEISHU_APP_ID", "")
        self.app_secret = app_secret or os.getenv("FEISHU_APP_SECRET", "")
        if not self.webhook_url:
            logger.warning("FeishuConnector: No webhook_url. Notifications will be no-ops.")

    def send_notification(self, text: str, title: str = "BOT100 通知") -> dict:
        """Send a rich-text card via webhook."""
        if not self.webhook_url:
            logger.warning("[Feishu] Skipped: no webhook configured")
            return {"ok": False, "description": "no webhook"}

        payload = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": title},
                    "template": "red" if "🚨" in text else "blue",
                },
                "elements": [
                    {
                        "tag": "markdown",
                        "content": text,
                    }
                ],
            },
        }
        try:
            resp = requests.post(self.webhook_url, json=payload, timeout=10)
            data = resp.json()
            if data.get("StatusCode") == 0 or data.get("code") == 0:
                logger.info("[Feishu] Notification sent successfully")
                return {"ok": True}
            logger.warning(f"[Feishu] API response: {data}")
            return {"ok": False, "description": str(data)}
        except requests.RequestException as e:
            logger.error(f"[Feishu] Network error: {e}")
            return {"ok": False, "description": str(e)}


# ---------------------------------------------------------------------------
#  Xiaohongshu (Little Red Book) Connector — Stub with safety warning
# ---------------------------------------------------------------------------

class XiaohongshuConnector:
    """
    XHS publishing requires complex auth (cookie rotation, anti-bot bypass).
    This connector logs intent and writes draft files for manual review.
    Full automation is NOT recommended due to ToS risks.
    """

    def __init__(self, session_cookie: str = ""):
        self.cookie = session_cookie or os.getenv("XHS_COOKIE", "")
        self._draft_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "xhs_drafts"
        )
        os.makedirs(self._draft_dir, exist_ok=True)

    def publish_note(
        self, title: str, content: str, images: list[str] = None
    ) -> dict:
        """
        Does NOT auto-publish. Saves a draft JSON for manual review.
        Auto-publishing would violate XHS ToS and risk account ban.
        """
        draft = {
            "title": title,
            "content": content,
            "images": images or [],
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "status": "draft_pending_manual_review",
        }
        slug = time.strftime("%Y%m%d_%H%M%S")
        draft_path = os.path.join(self._draft_dir, f"draft_{slug}.json")
        with open(draft_path, "w", encoding="utf-8") as f:
            json.dump(draft, f, ensure_ascii=False, indent=2)
        logger.info(f"[XHS] Draft saved to {draft_path} (manual publish required)")
        return {"ok": True, "draft_path": draft_path, "auto_published": False}


# ---------------------------------------------------------------------------
#  Unified Notifier — ProSpec Circuit Breaker escalation entry point
# ---------------------------------------------------------------------------

class OmniNotifier:
    """
    Unified notification dispatcher for ProSpec Circuit Breaker.
    Tries all configured channels; logs failures but doesn't block.
    """

    def __init__(self):
        self.tg = TelegramConnector()
        self.feishu = FeishuConnector()

    def escalate(self, message: str, severity: str = "critical") -> dict[str, Any]:
        """
        Send Circuit Breaker escalation through all available channels.
        Returns which channels succeeded.
        """
        results = {}
        prefix = "🚨" if severity == "critical" else "⚠️"
        full_msg = f"{prefix} *ProSpec Circuit Breaker*\n\n{message}"

        # Telegram
        tg_result = self.tg.send_message(full_msg)
        results["telegram"] = tg_result.get("ok", False)

        # Feishu
        fs_result = self.feishu.send_notification(
            full_msg, title="ProSpec 熔断告警"
        )
        results["feishu"] = fs_result.get("ok", False)

        # Log regardless
        logger.critical(f"[OmniNotifier] Escalation sent: {results}")
        return results
