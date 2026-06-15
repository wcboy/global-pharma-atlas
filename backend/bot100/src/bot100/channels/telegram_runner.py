#!/usr/bin/env python3
"""
BOT100 Telegram Bot — Entry Point

Starts the long-polling Telegram conversation engine.
All configuration loaded from .env via harness/integration.py.

Usage:
    python run_telegram.py
    # or with explicit token:
    TG_BOT100_TOKEN=xxx python run_telegram.py
"""
import logging
import os
import sys

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)

# Ensure src/ is importable
BOT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(BOT_ROOT, "src"))

# Note: .env is loaded inside harness/integration.py's build_runtime().
# Pre-load here only for TG_BOT100_TOKEN check before runtime init.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BOT_ROOT, ".env"), override=False)
except ImportError:
    env_path = os.path.join(BOT_ROOT, ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    k, v = k.strip(), v.strip()
                    if k and k not in os.environ:
                        os.environ[k] = v

from bot100.telegram_bot import TelegramBot


def main():
    print(r"""
    ╔══════════════════════════════════════════════╗
    ║   BOT100 — Policy Expert Telegram Engine     ║
    ║   医药政策研究自主代理                          ║
    ╚══════════════════════════════════════════════╝
    """)

    try:
        bot = TelegramBot(bot_root=BOT_ROOT)
        bot.run()
    except ValueError as e:
        print(f"\n❌ Configuration Error: {e}")
        print("   Make sure TG_BOT100_TOKEN is set in .env")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n👋 Bye!")
    except Exception as e:
        logging.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
