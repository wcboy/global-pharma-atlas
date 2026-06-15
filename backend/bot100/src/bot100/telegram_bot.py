"""
BOT100 Telegram Conversation Engine

Long-polling listener that receives user messages, parses intent,
routes to HarnessRuntime, and replies with results.

This is the missing 'ear' — BOT100 could only push (sendMessage) before.
Now it can listen, think, and respond.

Usage:
    python run_telegram.py
    # or
    from bot100.telegram_bot import TelegramBot
    bot = TelegramBot()
    bot.run()
"""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import sys
import time
from typing import Any

import requests

# Ensure src/ is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot100.harness.integration import build_runtime_with_context_router
from bot100.intent_router import IntentRouter

logger = logging.getLogger("BOT100_TelegramBot")


# ---------------------------------------------------------------------------
#  Command Parser — Slash commands + natural language fallback
# ---------------------------------------------------------------------------

# Map of /command → (action_name, param_extractor_description)
COMMAND_MAP: dict[str, dict[str, Any]] = {
    "/start": {
        "action": "_welcome",
        "description": "Show welcome message and capabilities",
    },
    "/help": {
        "action": "_welcome",
        "description": "Show help information",
    },
    "/status": {
        "action": "_status",
        "description": "Session info: token count, model, provider",
        "params": {},
    },
    "/health": {
        "action": "self_check",
        "description": "System health check (pipeline/imports)",
        "params": {},
    },
    "/new": {
        "action": "_new_session",
        "description": "Start a new context/session",
        "params": {},
    },
    "/skills": {
        "action": "_list_skills",
        "description": "List all available skills & tools",
        "params": {},
    },
    "/tools": {
        "action": "_list_skills",
        "description": "List all available skills & tools",
        "params": {},
    },
    "/scrape": {
        "action": "scrape_policy",
        "description": "Scrape a policy document from URL",
        "param_key": "url",
    },
    "/parse": {
        "action": "parse_pdf",
        "description": "Parse a PDF file",
        "param_key": "file_path",
    },
    "/its": {
        "action": "run_its_analysis",
        "description": "Run ITS regression analysis",
        "param_key": "csv_path",
    },
    "/broadcast": {
        "action": "broadcast_findings",
        "description": "Broadcast findings to configured channels",
        "param_key": "text",
    },
    "/prospec": {
        "action": "prospec_status",
        "description": "Show ProSpec project status",
        "params": {},
    },
    "/kairos": {
        "action": "trigger_kairos_dream",
        "description": "Trigger memory consolidation",
        "params": {},
    },
}

# Natural language intent patterns (regex → action)
NL_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"(爬取|抓取|scrape|crawl)\s*(.+)", re.IGNORECASE), "scrape_policy", "url"),
    (re.compile(r"(解析|parse|读取)\s*(pdf|文件|file)\s*(.+)", re.IGNORECASE), "parse_pdf", "file_path"),
    (re.compile(r"(分析|analysis|its|回归)\s*(.+)", re.IGNORECASE), "run_its_analysis", "csv_path"),
    (re.compile(r"(状态|status|健康|health)", re.IGNORECASE), "_status", None),
    (re.compile(r"(广播|broadcast|发送|推送)\s*(.+)", re.IGNORECASE), "broadcast_findings", "text"),
    (re.compile(r"(prospec|进度|项目状态)", re.IGNORECASE), "prospec_status", None),
]


def parse_command(text: str) -> tuple[str | None, dict[str, Any]]:
    """
    Parse user message into (action, params).

    Priority:
    1. Slash commands (/scrape, /its, etc.)
    2. Natural language regex patterns
    3. None (unrecognized — will go to LLM intent classification)

    Returns:
        (action_name, params_dict) or (None, {}) for unrecognized
    """
    text = text.strip()

    # 1. Slash commands
    if text.startswith("/"):
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower().split("@")[0]  # Strip @botname suffix
        arg = parts[1].strip() if len(parts) > 1 else ""

        cmd_def = COMMAND_MAP.get(cmd)
        if cmd_def:
            action = cmd_def["action"]
            if "params" in cmd_def:
                return action, cmd_def["params"]
            elif "param_key" in cmd_def and arg:
                return action, {cmd_def["param_key"]: arg}
            elif "param_key" in cmd_def and not arg:
                return action, {"_missing_param": cmd_def["param_key"]}
            return action, {}

    # 2. Natural language patterns
    for pattern, action, param_key in NL_PATTERNS:
        m = pattern.search(text)
        if m:
            # Use the last capture group as param value
            groups = [g for g in m.groups() if g]
            param_val = groups[-1].strip() if groups else ""
            if param_key and param_val:
                return action, {param_key: param_val}
            return action, {}

    # 3. Unrecognized
    return None, {"raw_message": text}


# ---------------------------------------------------------------------------
#  Welcome Message Builder
# ---------------------------------------------------------------------------

def build_welcome_message() -> str:
    """Build the /start welcome message listing all capabilities (HTML)."""
    lines = [
        "🤖 <b>BOT100 — 医药政策研究自主代理</b>",
        "",
        "我是 Policy Expert Bot，专门为科研政策分析服务。",
        "我可以帮你：",
        "",
        "📋 <b>可用命令：</b>",
    ]
    for cmd, info in COMMAND_MAP.items():
        if cmd in ("_welcome", "/help"):
            continue
        lines.append(f"  <code>{cmd}</code> — {info['description']}")

    lines.extend([
        "",
        "💡 你也可以用自然语言告诉我需求，例如：",
        '  "爬取 https://example.gov/policy"',
        '  "分析 data/vbp_prices.csv"',
        '  "查看系统状态"',
        "",
        "📊 <b>支持的分析能力：</b>",
        "  • 政策文献自动爬取 (Playwright/Scrapling)",
        "  • PDF/Word 结构化提取 (pdfplumber)",
        "  • ITS 间断时间序列分析 (statsmodels)",
        "  • 全渠道结果推送 (Telegram/飞书/小红书)",
    ])
    return "\n".join(lines)


def build_skills_message(runtime) -> str:
    """Build message listing all registered tools/skills (HTML)."""
    tools = runtime.registry.get_all_schemas()
    lines = ["🧰 <b>可用技能 (Tools):</b>", ""]
    for t_def in tools:
        name_esc = t_def['name'].replace('&', '&amp;').replace('<', '&lt;')
        desc_esc = t_def['description'].replace('&', '&amp;').replace('<', '&lt;')
        lines.append(f"• <code>{name_esc}</code>: {desc_esc}")
    return "\n".join(lines)



# ---------------------------------------------------------------------------
#  Telegram Bot — Long Polling Engine
# ---------------------------------------------------------------------------

class TelegramBot:
    """
    Long-polling Telegram bot that bridges user messages to HarnessRuntime.

    Lifecycle:
        1. getUpdates (long poll, 30s timeout)
        2. Parse each message → (action, params)
        3. Route to HarnessRuntime.execute()
        4. Format result → sendMessage reply
        5. Loop
    """

    API_BASE = "https://api.telegram.org/bot{token}/{method}"
    POLL_TIMEOUT = 30  # Telegram long-polling timeout in seconds

    def __init__(
        self,
        token: str = "",
        bot_root: str = "",
        allowed_chat_ids: list[int] | None = None,
    ):
        self.token = token or os.getenv("TG_BOT100_TOKEN", "")
        if not self.token:
            raise ValueError("No Telegram token. Set TG_BOT100_TOKEN in .env")

        self.bot_root = bot_root or os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )

        # Security: only respond to authorized chat IDs
        if allowed_chat_ids:
            self._allowed = set(allowed_chat_ids)
        else:
            chat_id_str = os.getenv("TG_BOT100_CHAT_ID", "")
            self._allowed = {int(chat_id_str)} if chat_id_str else set()

        self._offset = 0  # Telegram update_id offset
        self._running = True
        self._history: dict[int, list[dict[str, Any]]] = {}

        # Build HarnessRuntime
        logger.info("Building HarnessRuntime...")
        self.runtime = build_runtime_with_context_router(bot_root=self.bot_root)
        logger.info("HarnessRuntime ready")

        # Build IntentRouter for natural language Expert matching
        logger.info("Building IntentRouter...")
        self.intent_router = IntentRouter(bot_root=self.bot_root)
        logger.info("IntentRouter ready")

        # Graceful shutdown
        signal.signal(signal.SIGTERM, self._handle_shutdown)
        signal.signal(signal.SIGINT, self._handle_shutdown)

    def _handle_shutdown(self, signum, frame):
        sig_name = signal.Signals(signum).name
        logger.info(f"Received {sig_name}, shutting down...")
        self._running = False

    # ------------------------------------------------------------------
    #  Telegram API Helpers
    # ------------------------------------------------------------------

    def _api(self, method: str, payload: dict = None, timeout: int = 35) -> dict:
        """Call Telegram Bot API."""
        url = self.API_BASE.format(token=self.token, method=method)
        try:
            resp = requests.post(url, json=payload or {}, timeout=timeout)
            return resp.json()
        except requests.Timeout:
            # Expected on long-polling from time to time
            return {"ok": False, "description": "Timeout"}
        except requests.RequestException as e:
            # Common proxy dropouts or SSLErrors in China: just debug log them so console isn't spammed
            logger.debug(f"Telegram API network hiccup ({method}): {e}")
            return {"ok": False, "description": str(e)}

    def _get_updates(self) -> list[dict]:
        """Long-poll for new messages."""
        result = self._api("getUpdates", {
            "offset": self._offset,
            "timeout": self.POLL_TIMEOUT,
            "allowed_updates": ["message"],
        }, timeout=self.POLL_TIMEOUT + 5)

        if not result.get("ok"):
            # Avoid rapid loop if network drops
            time.sleep(1)
            logger.debug(f"getUpdates failed: {result}")
            return []

        updates = result.get("result", [])
        if updates:
            # Advance offset past the last received update
            self._offset = updates[-1]["update_id"] + 1
        return updates

    @staticmethod
    def _sanitize_for_telegram(text: str) -> str:
        """
        Convert GitHub-flavored Markdown into Telegram-compatible format.

        Telegram Markdown (v1) only supports:
          *bold*, _italic_, `inline code`, ```pre-formatted```
        Everything else (tables, headings, horizontal rules, ASCII art,
        language-tagged code fences) must be converted or stripped.
        """
        lines = text.split("\n")
        out: list[str] = []
        in_code_block = False
        table_rows: list[list[str]] = []

        def _flush_table():
            """Convert accumulated table rows → readable bullet list."""
            nonlocal table_rows
            if not table_rows:
                return
            headers = table_rows[0] if table_rows else []
            data_rows = table_rows[1:]  # skip separator row if present
            # Filter out separator rows (all dashes/colons)
            data_rows = [r for r in data_rows if not all(
                set(cell.strip()).issubset({'-', ':', ' ', '|'}) for cell in r
            )]
            for row in data_rows:
                parts = []
                for i, cell in enumerate(row):
                    cell = cell.strip()
                    if not cell:
                        continue
                    if i < len(headers) and headers[i].strip():
                        parts.append(f"{headers[i].strip()}: {cell}")
                    else:
                        parts.append(cell)
                if parts:
                    out.append("  • " + " | ".join(parts))
            table_rows = []

        for line in lines:
            stripped = line.strip()

            # --- Code fences: strip language tag, keep ``` ---
            if stripped.startswith("```"):
                _flush_table()
                if in_code_block:
                    out.append("```")
                    in_code_block = False
                else:
                    out.append("```")
                    in_code_block = True
                continue

            if in_code_block:
                out.append(line)
                continue

            # --- Horizontal rules (---, ***, ___) → blank line ---
            if re.match(r'^\s*[-*_]{3,}\s*$', stripped):
                _flush_table()
                out.append("")
                continue

            # --- Heading markers (## Heading) → bold text ---
            heading_match = re.match(r'^(#{1,6})\s+(.*)', stripped)
            if heading_match:
                _flush_table()
                heading_text = heading_match.group(2).strip()
                out.append(f"**{heading_text}**")
                continue

            # --- Markdown table row ---
            if stripped.startswith("|") and stripped.endswith("|"):
                cells = [c.strip() for c in stripped.split("|")[1:-1]]
                # Check if it's a separator row (|---|---|)
                if all(set(c).issubset({'-', ':', ' '}) for c in cells):
                    # Skip separator but keep accumulating
                    continue
                if not table_rows:
                    # First row = header
                    table_rows.append(cells)
                else:
                    table_rows.append(cells)
                continue

            # --- ASCII box-drawing (┌─┐│└─┘╔═╗║╚═╝▼▲) → code block ---
            if any(ch in stripped for ch in '┌┐└┘│─╔╗╚╝║═├┤┼▼▲'):
                _flush_table()
                out.append(f"  {stripped}")
                continue

            # Flush any pending table before regular text
            _flush_table()
            out.append(line)

        _flush_table()
        result = "\n".join(out)

        # Final cleanup: collapse excessive blank lines
        result = re.sub(r'\n{4,}', '\n\n\n', result)
        return result

    @staticmethod
    def _md_to_telegram_html(text: str) -> str:
        """
        Convert Markdown text to Telegram-compatible HTML.

        Telegram HTML supports: <b>, <i>, <u>, <s>, <code>, <pre>, <a>.
        All other content is HTML-entity-escaped.
        This is far more robust than Markdown v1, which silently fails
        on any unmatched * or _ and doesn't support ** at all.
        """
        import re as _re

        # --- 1. Extract code blocks / inline code (protect from escaping) ---
        code_blocks: list[str] = []
        def _save_block(m):
            code_blocks.append(m.group(1) or "")
            return f"\x00CB{len(code_blocks)-1}\x00"
        text = _re.sub(r'```(?:\w*)\n?(.*?)```', _save_block, text, flags=_re.DOTALL)

        inline_codes: list[str] = []
        def _save_inline(m):
            inline_codes.append(m.group(1))
            return f"\x00IC{len(inline_codes)-1}\x00"
        text = _re.sub(r'`([^`\n]+)`', _save_inline, text)

        # --- 2. Escape HTML entities in remaining text ---
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        # --- 3. Convert Markdown → HTML ----
        # Headings (## Heading) → bold (already converted to **Heading** by sanitizer)
        text = _re.sub(r'^#{1,6}\s+(.+)$', r'<b>\1</b>', text, flags=_re.MULTILINE)

        # **bold** → <b> (must come before single *)
        text = _re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
        # *text* → <b> (Telegram convention: single * = bold)
        text = _re.sub(r'\*(.+?)\*', r'<b>\1</b>', text)
        # _italic_ → <i> (only when not inside a word like some_var_name)
        text = _re.sub(r'(?<![a-zA-Z0-9])_(.+?)_(?![a-zA-Z0-9])', r'<i>\1</i>', text)

        # --- 4. Restore code blocks and inline code ---
        for i, code in enumerate(inline_codes):
            esc = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            text = text.replace(f"\x00IC{i}\x00", f"<code>{esc}</code>")

        for i, code in enumerate(code_blocks):
            esc = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            text = text.replace(f"\x00CB{i}\x00", f"<pre>{esc}</pre>")

        return text

    def _reply(self, chat_id: int, text: str, is_html: bool = False) -> dict:
        """
        Send a reply message using HTML parse mode.
        Falls back to plain text on parse errors.
        """
        if not is_html:
            text = self._md_to_telegram_html(self._sanitize_for_telegram(text))

        # Truncate very long replies
        if len(text) > 4000:
            text = text[:3900] + "\n\n...[结果过长，已截断]"

        result = self._api("sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
        })
        # Fallback: if HTML parse fails, retry as plain text
        if not result.get("ok"):
            # Strip all HTML tags for fallback
            import re as _re
            plain = _re.sub(r'<[^>]+>', '', text)
            result = self._api("sendMessage", {
                "chat_id": chat_id,
                "text": plain[:4000],
            })
        return result

    def _send_typing(self, chat_id: int) -> None:
        """Show typing indicator."""
        self._api("sendChatAction", {
            "chat_id": chat_id,
            "action": "typing",
        })

    def _stream_reply(self, chat_id: int, stream_gen) -> tuple[int | None, Any, str]:
        """
        Stream LLM output by progressively editing a Telegram message.

        Thinking display strategy:
          - During thinking: show a compact 1-line status with rotating emoji
            and extracted milestone keywords (not raw thinking text).
          - Once text output begins: replace thinking status with answer text.
          - Final message contains ONLY the answer, no thinking residue.

        Paginates into multiple messages if the 4000 char limit is reached.
        Returns (final_message_id, HarnessResponse, buffer_text).
        """
        import re as _re

        msg = self._api("sendMessage", {
            "chat_id": chat_id,
            "text": "💭 思考中...",
        })
        msg_id = msg.get("result", {}).get("message_id")
        if not msg_id:
            return None, None, ""

        active_msg_id = msg_id
        msg_ids = [msg_id]

        buffer = ""            # Final answer text only (LLM text_delta)
        thinking_buffer = ""   # Full thinking text (never shown raw)
        thinking_milestones: list[str] = []  # Extracted key phrases
        tool_log: list[str] = []  # Transient tool execution log (shown during streaming only)
        last_edit_time = 0.0
        EDIT_INTERVAL = 3.0
        THINKING_UPDATE_INTERVAL = 4.0  # Update thinking status less often
        last_thinking_update = 0.0
        text_started = False   # True once first text_delta arrives

        THINKING_PHASES = ["💭", "🧠", "🔍", "⚡"]
        emoji_ticks = 0
        start_offset = 0

        # --- Milestone extraction -----------------------------------------
        def _extract_milestone(thinking_text: str) -> str | None:
            """
            Extract a short milestone phrase from the latest thinking chunk.
            Returns None if no meaningful milestone found.
            """
            # Take only the last ~500 chars to find recent topic shifts
            tail = thinking_text[-500:]

            # Look for Chinese or English sentence-like boundaries
            # Priority: lines starting with key analytical phrases
            patterns = [
                r'(?:需要|应该|关键|核心|首先|然后|接下来|总结|分析|考虑|判断|比较|评估|结论)[^。\n]{4,25}',
                r'(?:let me|I should|key point|first|next|finally|the main|considering|analyzing)[^.\n]{4,40}',
            ]
            for pat in patterns:
                matches = _re.findall(pat, tail, _re.IGNORECASE)
                if matches:
                    raw = matches[-1].strip()
                    # Clean markdown artifacts
                    clean = raw.replace("*", "").replace("_", "").replace("`", "")
                    if len(clean) > 30:
                        clean = clean[:28] + "…"
                    return clean
            return None

        # --- Display builders ---------------------------------------------
        def _build_thinking_display() -> str:
            """Build the compact thinking status message."""
            emoji = THINKING_PHASES[emoji_ticks % len(THINKING_PHASES)]
            elapsed = int(time.time() - stream_start)

            lines = [f"{emoji} 深度思考中... ({elapsed}s)"]
            # Show last 3 milestones as a compact breadcrumb trail
            if thinking_milestones:
                trail = thinking_milestones[-3:]
                lines.append("  → " + " → ".join(trail))

            return "\n".join(lines)

        def _build_streaming_display() -> str:
            """Build display during streaming: tool status header + answer text."""
            parts = []
            # Show compact tool status header if tools have been called
            if tool_log:
                parts.append("\n".join(tool_log[-5:]))  # Show last 5 tool events max
                if buffer[start_offset:].strip():
                    parts.append("")  # blank line separator
            # Append actual answer text
            answer = buffer[start_offset:]
            if answer:
                parts.append(answer)
            return "\n".join(parts)

        def _build_final_display() -> str:
            """Build final display: ONLY the answer, no tool traces."""
            return buffer[start_offset:]

        # --- Safe edit with rate-limit handling ---------------------------
        def _safe_edit(text: str, force: bool = False, parse_mode: str | None = None):
            """Edit the active message. Optional parse_mode for final edits."""
            nonlocal last_edit_time, emoji_ticks
            if not text.strip():
                text = "💭 思考中..."

            now = time.time()
            if not force and (now - last_edit_time < EDIT_INTERVAL):
                return

            display = text[:4000]
            params = {
                "chat_id": chat_id,
                "message_id": active_msg_id,
                "text": display,
            }
            if parse_mode:
                params["parse_mode"] = parse_mode

            res = self._api("editMessageText", params)
            if not res.get("ok"):
                desc = res.get("description", "")
                if "Too Many Requests" in desc:
                    m = _re.search(r"retry after (\d+)", desc)
                    last_edit_time = now + (int(m.group(1)) if m else 5.0)
                elif parse_mode:
                    # Parse failed → retry without formatting
                    params.pop("parse_mode", None)
                    plain = _re.sub(r'<[^>]+>', '', display)
                    params["text"] = plain
                    self._api("editMessageText", params)
                    last_edit_time = now
                else:
                    last_edit_time = now
            else:
                last_edit_time = now
            emoji_ticks += 1

        # --- Pagination ---------------------------------------------------
        def _maybe_paginate():
            nonlocal active_msg_id, start_offset
            current_text = buffer[start_offset:]
            if len(current_text) > 3800:
                # Freeze current message with content up to limit
                freeze_len = 3800
                self._api("editMessageText", {
                    "chat_id": chat_id,
                    "message_id": active_msg_id,
                    "text": current_text[:freeze_len],
                })
                start_offset += freeze_len

                new_msg = self._api("sendMessage", {
                    "chat_id": chat_id,
                    "text": "⏳ 继续输出...",
                })
                new_id = new_msg.get("result", {}).get("message_id")
                if new_id:
                    active_msg_id = new_id
                    msg_ids.append(new_id)

        # --- Main stream loop --------------------------------------------
        stream_start = time.time()

        for chunk in stream_gen:
            chunk_type = chunk.get("type", "")

            if chunk_type == "text_delta":
                if not text_started:
                    text_started = True
                buffer += chunk["text"]
                _maybe_paginate()
                # During streaming: plain text (no parse_mode)
                plain = TelegramBot._sanitize_for_telegram(_build_streaming_display())
                _safe_edit(plain)

            elif chunk_type == "thinking_delta":
                thinking_buffer += chunk["text"]
                now = time.time()
                if now - last_thinking_update > THINKING_UPDATE_INTERVAL:
                    milestone = _extract_milestone(thinking_buffer)
                    if milestone and (not thinking_milestones or milestone != thinking_milestones[-1]):
                        thinking_milestones.append(milestone)
                    last_thinking_update = now
                    # Only show thinking status if no text output has started
                    if not text_started:
                        _safe_edit(_build_thinking_display(), force=True)

            elif chunk_type == "tool_execution_start":
                tool_name = chunk.get("name", "unknown")
                tool_log.append(f"🔧 {tool_name}...")
                # Show tool status during execution (transient, plain text)
                _safe_edit(_build_streaming_display() or f"🔧 调用 {tool_name}...", force=True)

            elif chunk_type == "tool_execution_end":
                result = chunk.get("result")
                if result:
                    tool_name = result.tool_name
                    # Update the last matching log entry with result
                    for i in range(len(tool_log) - 1, -1, -1):
                        if tool_name in tool_log[i]:
                            if result.status == "failed":
                                err_snip = str(result.error)[:40].replace('\n', ' ')
                                tool_log[i] = f"❌ {tool_name}: {err_snip}"
                            else:
                                tool_log[i] = f"✅ {tool_name}"
                            break
                _safe_edit(_build_streaming_display(), force=True)

            elif chunk_type == "done":
                break

            elif chunk_type == "harness_response":
                # Final: convert to HTML and show formatted answer
                final_display = _build_final_display()
                if final_display.strip():
                    html = TelegramBot._md_to_telegram_html(
                        TelegramBot._sanitize_for_telegram(final_display)
                    )
                    _safe_edit(html, force=True, parse_mode="HTML")
                return msg_ids[-1], chunk.get("response"), buffer

        # Final edit: clean answer, formatted as HTML
        final_display = _build_final_display()
        if final_display.strip():
            html = TelegramBot._md_to_telegram_html(
                TelegramBot._sanitize_for_telegram(final_display)
            )
            _safe_edit(html, force=True, parse_mode="HTML")
        return msg_ids[-1], None, buffer

    # ------------------------------------------------------------------
    #  Message Processing
    # ------------------------------------------------------------------

    def _process_message(self, message: dict) -> None:
        """Process a single incoming message."""
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        text = message.get("text", "").strip()
        user = message.get("from", {})
        username = user.get("first_name", "User")

        if not text or not chat_id:
            return

        # Security gate: check if chat_id is allowed
        if self._allowed and chat_id not in self._allowed:
            logger.warning(f"Unauthorized chat_id: {chat_id} ({username})")
            self._reply(chat_id, "⛔ 未授权访问。请联系管理员。")
            return

        # Auto-register chat_id if allowed list is empty (first-message trust)
        if not self._allowed:
            logger.info(f"Auto-registering chat_id {chat_id} ({username})")
            self._allowed.add(chat_id)

        logger.info(f"[{chat_id}] {username}: {text[:100]}")

        # Parse intent
        action, params = parse_command(text)

        # Handle welcome
        if action == "_welcome":
            self._reply(chat_id, build_welcome_message(), is_html=True)
            return

        # Handle status
        if action == "_status":
            self._reply(chat_id, self._build_status_message(chat_id), is_html=True)
            return

        # Handle new session
        if action == "_new_session":
            self._history[chat_id] = []
            self._reply(
                chat_id,
                "🔄 BOT100 会话记忆已重置，开启新连贯对话。\n\n"
                "如需查看系统状态，请使用 `/status`。"
            )
            return

        # Handle skills listing
        if action == "_list_skills":
            self._reply(chat_id, build_skills_message(self.runtime), is_html=True)
            return

        # Handle missing parameter
        if "_missing_param" in params:
            missing = params["_missing_param"]
            self._reply(chat_id, f"⚠️ 缺少参数：`{missing}`\n\n请提供，例如：\n`/scrape https://example.gov/policy`")
            return

        # Handle unrecognized commands — try LLM-based intent classification
        if action is None:
            self._handle_natural_language(chat_id, text)
            return

        # Execute via HarnessRuntime
        self._execute_and_reply(chat_id, action, params, text)

    def _handle_natural_language(self, chat_id: int, text: str) -> None:
        """
        Handle unrecognized input via IntentRouter + LLM-based intent classification.

        Priority:
        1. IntentRouter: Check if input matches any Expert (IEVBP, HE_EVAL, etc.)
        2. LLM: General conversation if no Expert matched
        """
        # Step 1: Try IntentRouter for Expert matching
        intent_match = self.intent_router.match(text)

        if intent_match.expert_id != "UNKNOWN":
            # Matched an Expert!
            expert_id = intent_match.expert_id
            confidence = intent_match.confidence
            requires_pre_create = intent_match.requires_pre_create

            logger.info(
                f"[{chat_id}] IntentRouter matched Expert: {expert_id} "
                f"(confidence: {confidence:.2f}, pre_create: {requires_pre_create})"
            )

            if requires_pre_create:
                # Expert has pre-create dialogue (e.g., E1 for IEVBP)
                self._reply(
                    chat_id,
                    f"🎯 已识别研究需求：<b>{expert_id}</b>\n"
                    f"置信度：{confidence:.0%}\n\n"
                    f"正在启动需求分析对话...\n"
                    f"请稍候，我将引导您完成详细需求确认。",
                    is_html=True
                )
                # TODO: Trigger E1 pre-create dialogue
                # For now, inform user that this feature is being implemented
                self._reply(
                    chat_id,
                    f"📋 <b>需求分析对话 (E1 策略师)</b>\n\n"
                    f"您的需求已被识别为：<b>{intent_match.expert_description}</b>\n\n"
                    f"匹配关键词：{', '.join(intent_match.matched_keywords[:5]) or '语义匹配'}\n\n"
                    f"⚠️ E1 多轮对话功能正在开发中，敬请期待！\n"
                    f"目前您可以使用 <code>/prospec</code> 命令手动启动研究项目。",
                    is_html=True
                )
            else:
                # Expert without pre-create: offer to start ProSpec directly
                self._reply(
                    chat_id,
                    f"🎯 已识别研究需求：<b>{expert_id}</b>\n"
                    f"置信度：{confidence:.0%}\n\n"
                    f"<b>{intent_match.expert_description}</b>\n\n"
                    f"匹配关键词：{', '.join(intent_match.matched_keywords[:5]) or '语义匹配'}\n\n"
                    f"是否启动 ProSpec 研究项目？\n"
                    f"• 回复 <b>是</b> 或 <b>启动</b> 开始\n"
                    f"• 回复 <b>取消</b> 放弃",
                    is_html=True
                )
                # Store intent for next turn
                if chat_id not in self._history:
                    self._history[chat_id] = []
                self._history[chat_id].append({
                    "role": "system",
                    "content": f"[PENDING_PROSPEC_EXPERT:{expert_id}]"
                })
            return

        # Step 2: Check for pending ProSpec confirmation
        history = self._history.get(chat_id, [])
        if history:
            last_system = None
            for msg in reversed(history):
                if msg.get("role") == "system" and "[PENDING_PROSPEC_EXPERT:" in msg.get("content", ""):
                    last_system = msg["content"]
                    break

            if last_system:
                expert_id = last_system.replace("[PENDING_PROSPEC_EXPERT:", "").replace("]", "")
                if text.lower() in ("是", "启动", "yes", "start", "开始"):
                    self._reply(
                        chat_id,
                        f"🚀 正在启动 <b>{expert_id}</b> 研究项目...\n\n"
                        f"请使用 <code>/prospec</code> 命令查看项目状态。",
                        is_html=True
                    )
                    # Clear pending state
                    self._history[chat_id] = [m for m in history if "[PENDING_PROSPEC_EXPERT:" not in m.get("content", "")]
                    # TODO: Actually trigger prospec create
                    return
                elif text.lower() in ("取消", "cancel", "no", "否"):
                    self._reply(chat_id, "已取消 ProSpec 项目启动。")
                    self._history[chat_id] = [m for m in history if "[PENDING_PROSPEC_EXPERT:" not in m.get("content", "")]
                    return

        # Step 3: Fallback to LLM-based general conversation
        if not self.runtime.llm_executor:
            self._reply(
                chat_id,
                "🤔 我没有理解你的意思。请使用命令格式，例如：\n"
                "`/scrape <url>` — 爬取政策\n"
                "`/status` — 系统状态\n"
                "`/help` — 查看所有命令\n\n"
                "或者尝试描述您的研究需求，例如：\n"
                "• \"我要分析集采政策效果\"\n"
                "• \"帮我做一个博弈论分析\""
            )
            return

        # Use LLM to classify intent
        self._send_typing(chat_id)

        # Maintain history
        if len(history) > 20:  # keep last 20 turns
            history = history[-20:]

        # Build a lightweight classification prompt
        list(COMMAND_MAP.keys())
        sys_directive = (
            "你是 BOT100，医药政策研究自主代理。请用中文自然地回答。\n\n"
            "如果你需要执行长期或复杂的操作，请直接调用可用的工具（Function Calling）。\n"
            "除非用户询问底层原理，否则不要输出你的 JSON 工具调用逻辑，保持专业和简洁的高级AI形象。\n\n"
            "以下操作建议通过工具调用来完成（而非单纯口头回答）:\n"
        )
        for cmd, info in COMMAND_MAP.items():
            if cmd in ("/start", "/help", "/new", "/skills", "/tools"):
                continue
            sys_directive += f"  - {info['description']} (若需执行请使用对应工具)\n"

        messages = list(history)
        messages.append({"role": "user", "content": text})

        # Call LLM via HarnessRuntime with chat_query action
        # This will route to LLMDrivenExecutor with all tools attached!
        self._execute_and_reply(
            chat_id,
            action="chat_query",
            params={"messages": messages},
            original_text=text,
            sys_directive_override=sys_directive
        )

    def _execute_and_reply(
        self,
        chat_id: int,
        action: str,
        params: dict[str, Any],
        original_text: str = "",
        sys_directive_override: str | None = None,
    ) -> None:
        """Execute an action via HarnessRuntime and reply with the result."""
        self._send_typing(chat_id)

        # Add metadata
        params["_ticket_id"] = f"tg_{chat_id}_{int(time.time())}"
        params["_source"] = "telegram"
        params["_chat_id"] = str(chat_id)

        ticket_id = params["_ticket_id"]

        try:
            # Resolve context
            ctx = self.runtime.context_router.resolve(action, params)
            injected_context = ctx["payload"]
            context_trace = ctx["trace"]

            logger.info(
                f"[{ticket_id}] Executing action={action}, "
                f"context={ctx['loaded_chars']} chars"
            )

            # Execute via Stream
            stream_gen = self.runtime.execute_stream(
                ticket_id=ticket_id,
                action=action,
                payload=params,
                injected_context=sys_directive_override or injected_context,
                context_trace=context_trace,
            )

            # Let _stream_reply render intermediate thoughts & tool states
            stream_msg_id, response, reply_buffer = self._stream_reply(chat_id, stream_gen)

            # If it's a chat_query, skip formatting the final strict harness response
            if action == "chat_query":
                if original_text and reply_buffer:
                    self._history.setdefault(chat_id, []).extend([
                        {"role": "user", "content": original_text},
                        {"role": "assistant", "content": reply_buffer.strip()}
                    ])
                return

            # Merge final status into the same streaming message (no double-message)
            if hasattr(response, "final_status"):
                reply_html = self._format_harness_response(action, response)
                if stream_msg_id:
                    # Edit the streaming message in-place with final result (HTML)
                    edit_result = self._api("editMessageText", {
                        "chat_id": chat_id,
                        "message_id": stream_msg_id,
                        "text": reply_html[:4000],
                        "parse_mode": "HTML",
                    })
                    # Fallback: if HTML parse fails, retry plain text
                    if not edit_result.get("ok"):
                        import re as _re
                        plain = _re.sub(r'<[^>]+>', '', reply_html)
                        self._api("editMessageText", {
                            "chat_id": chat_id,
                            "message_id": stream_msg_id,
                            "text": plain[:4000],
                        })
                else:
                    self._reply(chat_id, reply_html, is_html=True)
            else:
                if not stream_msg_id:
                    self._reply(chat_id, "⚠️ Pipeline ended without returning a final Harness Response.")

            # Add execution to history so LLM knows what happened
            if original_text:
                self._history.setdefault(chat_id, []).extend([
                    {"role": "user", "content": original_text},
                    {"role": "assistant", "content": f"[系统日志] 已执行操作 {action}。最终状态: {getattr(response, 'final_status', 'unknown')}"}
                ])

        except Exception as e:
            logger.error(f"[{ticket_id}] Execution error: {e}", exc_info=True)
            self._reply(chat_id, f"❌ 执行失败：`{action}`\n\n错误：{str(e)[:500]}")

    def _build_status_message(self, chat_id: int) -> str:
        """
        Build /status response: session token count, active model, provider chain.

        Token estimation uses ~1.5 tokens/char for mixed CJK+English text,
        which is a reasonable middle ground between tiktoken's precise tokenization
        (not available without the package) and a simple char count.
        """
        lines = ["📊 <b>BOT100 Status</b>", ""]

        # --- 1. Current chat session info ---
        history = self._history.get(chat_id, [])
        turn_count = len(history)
        total_chars = sum(len(m.get("content", "")) for m in history)
        # Rough token estimate: CJK ≈ 1.5~2 tokens/char, English ≈ 0.25 tokens/word
        # Simplified: ~1.5 tokens per character for mixed content
        estimated_tokens = int(total_chars * 1.5)

        lines.append("💬 <b>当前会话:</b>")
        lines.append(f"  消息轮数: <code>{turn_count}</code> 条")
        lines.append(f"  总字符数: <code>{total_chars:,}</code>")
        lines.append(f"  估算 Tokens: <code>~{estimated_tokens:,}</code>")
        lines.append("")

        # --- 2. Active LLM model + provider ---
        lines.append("🧠 <b>LLM 配置:</b>")
        if self.runtime.provider_registry and self.runtime.provider_registry.has_providers:
            primary = self.runtime.provider_registry.primary
            if primary:
                model_esc = primary.model.replace("&", "&amp;").replace("<", "&lt;")
                lines.append(f"  模型: <code>{model_esc}</code>")
                lines.append(f"  供应商: <code>{primary.tag}</code>")
                lines.append(f"  API 类型: <code>{primary.api_type}</code>")
                flags = []
                if primary.stream:
                    flags.append("streaming")
                if primary.thinking_enabled:
                    flags.append(f"thinking:{primary.thinking_budget_tokens}")
                if flags:
                    lines.append(f"  特性: <code>{', '.join(flags)}</code>")
                lines.append(f"  温度: <code>{primary.temperature}</code>")
            lines.append("")

            # --- 3. Provider chain health ---
            providers = self.runtime.provider_registry.list_providers()
            if len(providers) > 1:
                lines.append("🔗 <b>Provider Chain:</b>")
                for i, p in enumerate(providers):
                    health = "✅" if p["healthy"] else "❌"
                    prefix = "▶" if i == 0 else " "
                    tag = p["tag"]
                    model = p["model"].replace("&", "&amp;").replace("<", "&lt;")
                    calls = p["calls"]
                    failures = p["failures"]
                    lines.append(
                        f"  {prefix} {health} <code>{tag}</code> "
                        f"({model}) — {calls} calls, {failures} fails"
                    )
                lines.append("")
        else:
            lines.append("  ⚠️ LLM 未配置")
            lines.append("")

        # --- 4. Harness session stats ---
        lines.append("📁 <b>Harness Sessions:</b>")
        active_count = len(self.runtime.session_store._active)
        lines.append(f"  活跃: <code>{active_count}</code>")
        recent = self.runtime.session_store.list_recent(5)
        if recent:
            lines.append("  最近:")
            for s in recent:
                status_emoji = {"success": "✅", "partial": "⚠️", "failed": "❌"}.get(
                    s.get("final_status", ""), "❓"
                )
                action_esc = s.get("action", "?").replace("&", "&amp;").replace("<", "&lt;")
                lines.append(
                    f"    {status_emoji} <code>{s['session_id']}</code> "
                    f"{action_esc} ({s.get('step_count', 0)} steps)"
                )
        lines.append("")

        # --- 5. Tools count ---
        tool_count = len(self.runtime.registry)
        lines.append(f"🔧 注册工具: <code>{tool_count}</code>")
        lines.append("")
        lines.append("💡 <i>使用 /health 执行完整系统健康检查</i>")

        return "\n".join(lines)

    def _format_harness_response(self, action: str, response) -> str:
        """Format HarnessResponse into HTML for Telegram."""
        status_emoji = {
            "success": "✅",
            "partial": "⚠️",
            "failed": "❌",
            "blocked": "🚫",
        }
        emoji = status_emoji.get(response.final_status, "❓")

        # Escape action name for HTML
        action_esc = action.replace("&", "&amp;").replace("<", "&lt;")

        lines = [
            f"{emoji} <b>{action_esc}</b> — {response.final_status}",
            f"执行器: <code>{response.executor_used}</code>",
            f"Session: <code>{response.session_id}</code>",
        ]

        if response.system_error:
            err_esc = str(response.system_error).replace("&", "&amp;").replace("<", "&lt;")
            lines.append(f"\n⚠️ 系统错误: {err_esc}")

        if response.results:
            lines.append("\n📊 <b>结果:</b>")
            for r in response.results:
                if r.status == "success" and r.output:
                    # Pretty print output (truncated)
                    output_str = json.dumps(r.output, ensure_ascii=False, indent=2)
                    if len(output_str) > 1500:
                        output_str = output_str[:1500] + "\n..."
                    output_esc = output_str.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    lines.append(f"<pre>{output_esc}</pre>")
                elif r.error:
                    err_esc = str(r.error).replace("&", "&amp;").replace("<", "&lt;")
                    tool_esc = str(r.tool_name).replace("&", "&amp;").replace("<", "&lt;")
                    lines.append(f"  ❌ {tool_esc}: {err_esc}")

                if r.duration_ms:
                    lines.append(f"  ⏱ {r.duration_ms}ms")

        return "\n".join(lines)

    @staticmethod
    def _extract_text_from_response(response: dict) -> str:
        """Extract plain text from LLM API response (Anthropic format)."""
        content = response.get("content", [])
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(block["text"])
            elif isinstance(block, str):
                texts.append(block)
        return "\n".join(texts) if texts else str(response)

    # ------------------------------------------------------------------
    #  Main Loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Start the long-polling loop."""
        # Verify bot identity
        me = self._api("getMe")
        if not me.get("ok"):
            raise RuntimeError(f"Failed to connect to Telegram: {me}")

        bot_info = me["result"]
        bot_name = bot_info.get("username", "unknown")

        # Print status
        runtime_status = self.runtime.status()
        print("\n" + "=" * 60)
        print(f"  🤖 BOT100 Telegram Engine — @{bot_name}")
        print(f"  📊 Tools: {runtime_status['tools_registered']} registered")
        llm_status = f"ON ({runtime_status['llm_model']})" if runtime_status['llm_enabled'] else "OFF"
        print(f"  🧠 LLM:   {llm_status}")
        if runtime_status.get("providers"):
            chain = " → ".join(p["tag"] for p in runtime_status["providers"])
            print(f"  🔗 Chain: {chain}")
        auth_str = ", ".join(str(c) for c in self._allowed) if self._allowed else "ANY (open)"
        print(f"  🔐 Auth:  {auth_str}")
        print("=" * 60)
        print("  Listening for messages... (Ctrl+C to stop)\n")

        # (Pending updates are left in the queue so the user's commands while the bot
        # was restarting are processed immediately instead of being swallowed)

        while self._running:
            try:
                updates = self._get_updates()
                for update in updates:
                    message = update.get("message")
                    if message:
                        try:
                            self._process_message(message)
                        except Exception as e:
                            logger.error(
                                f"Error processing message: {e}",
                                exc_info=True,
                            )
                            # Try to notify user of error
                            chat_id = message.get("chat", {}).get("id")
                            if chat_id:
                                self._reply(
                                    chat_id,
                                    f"❌ 内部错误：{str(e)[:200]}"
                                )
            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Poll loop error: {e}", exc_info=True)
                time.sleep(5)  # Back off on errors

        print("\n🛑 BOT100 Telegram Engine stopped.")
