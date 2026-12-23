"""Local desktop enrollment. Never print a token, message or contact details."""
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

os.umask(0o077)
target = Path.home() / ".config/mambabot-v2"
target.mkdir(mode=0o700, exist_ok=True)
if (target / "telegram").exists():
    sys.exit("Already paired. No changes made.")
form = subprocess.run(["zenity", "--password", "--title=MambaBot 2.0 | Paste the BotFather token"], capture_output=True, text=True)
token = form.stdout.strip()
if not re.fullmatch(r"[0-9]{5,16}:[\w-]{25,100}", token, re.ASCII):
    sys.exit("Token missing or invalid format.")

def telegram(method, **args):
    try:
        req = urllib.request.Request("https://api.telegram.org/bot" + token + "/" + method,
                                     json.dumps(args).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=22) as response:
            return json.load(response)["result"]
    except Exception:
        sys.exit("Telegram request failed. Check token, network and competing pollers.")

name = telegram("getMe")["username"]
if telegram("getWebhookInfo")["url"]:
    sys.exit("Existing Telegram webhook detected. Left unchanged.")
code = "/pair " + secrets.token_hex(6)
start = int(time.time())
print("Token verified. Waiting for private pairing with @" + name, flush=True)
popup = subprocess.Popen(["zenity", "--info", "--title=MambaBot pairing", "--no-markup",
                          "--text=Send this exact message to @" + name + " in a private Telegram chat within 8 minutes.\n\n" + code +
                          "\n\nThis window closes after pairing. Never send your bot token."], stderr=subprocess.DEVNULL)
try:
    while time.time() - start < 480:
        updates = telegram("getUpdates", timeout=10, limit=100)
        for u in updates:
            m = u.get("message", {})
            if m.get("text") != code or m.get("date", 0) < start or m.get("chat", {}).get("type") != "private":
                continue
            user = m.get("from", {})
            if user.get("is_bot", True) or user.get("id") != m["chat"]["id"] or m.get("forward_origin"):
                continue
            with (target / "telegram").open("x") as f:
                json.dump(dict(token=token, owner=user["id"], name=name, since=int(time.time())), f)
            print("Owner paired successfully.", flush=True)
            sys.exit(0)
        if len(updates) >= 100:
            sys.exit("Update backlog too large. No updates acknowledged.")
        if updates:
            time.sleep(3)
    sys.exit("Pairing timed out.")
finally:
    if popup.poll() is None:
        popup.terminate()
