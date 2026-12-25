"""Connects your Telegram bot: finds your chat, saves it in .env and sends a test message.

Run it with `make telegram`, after you wrote any message to your bot. It never prints the token.
"""

import re
import sys
from pathlib import Path
from typing import Any

import httpx

ENV = Path(".env")


def ask(token: str, method: str, **values: str) -> Any:  # noqa: ANN401
    """Call Telegram. Errors must not show the address, because it contains the token."""
    try:
        response = httpx.post(f"https://api.telegram.org/bot{token}/{method}", json=values)
    except httpx.HTTPError as error:
        sys.exit(f"Telegram could not be reached ({type(error).__name__}).")
    if response.status_code in (401, 404):
        sys.exit("Telegram does not accept the token. Copy it again from @BotFather to .env.")
    if response.status_code != 200:
        sys.exit(f"Telegram answered with status {response.status_code}.")
    return response.json()["result"]


def main() -> None:
    text = ENV.read_text(encoding="utf-8")
    found = re.search(r"^TELEGRAM_BOT_TOKEN=[ \t]*(\S+)", text, re.MULTILINE)
    if found is None:
        sys.exit("TELEGRAM_BOT_TOKEN is empty in .env. Paste the token from @BotFather there.")
    token = found.group(1).strip("\"'")

    messages = [update["message"] for update in ask(token, "getUpdates") if "message" in update]
    chats = {message["chat"]["id"] for message in messages if message["chat"]["type"] == "private"}
    if not chats:
        sys.exit("No message found. Open your bot in Telegram, write anything, and try again.")
    if len(chats) > 1:
        sys.exit("More than one person wrote to the bot. Set TELEGRAM_CHAT_ID in .env yourself.")

    chat = str(chats.pop())
    line = f"TELEGRAM_CHAT_ID={chat}"
    pattern = re.compile(r"^TELEGRAM_CHAT_ID=.*$", re.MULTILINE)
    text = pattern.sub(line, text) if pattern.search(text) else f"{text.rstrip()}\n{line}\n"
    ENV.write_text(text, encoding="utf-8")
    ask(token, "sendMessage", chat_id=chat, text="✅ GridCast can send you alerts now.")
    sys.stdout.write("Your chat is saved in .env, and a test message is on its way.\n")


if __name__ == "__main__":
    main()
