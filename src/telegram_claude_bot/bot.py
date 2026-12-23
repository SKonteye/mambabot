"""MambaBot 2.0. A fixed, owner-only Telegram command surface."""
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

COMMANDS = {
    "status": "Check Acer load, RAM and backup status",
    "storage": "Check free space on both drives",
    "services": "Check Nextcloud, n8n and the coding bridge",
    "workflows": "List n8n workflows",
    "projects": "Show monitored GitHub projects",
    "report": "Latest server and GitHub summary",
    "alerts": "Current server and GitHub checks",
    "coding": "Ask DeepSeek via OpenCode Go and n8n",
    "claude": "Optional Claude coding question",
    "backup": "Request a backup with confirmation",
    "cancel": "Cancel a pending backup",
    "help": "List commands",
}
HELP = "MambaBot 2.0\n" + "\n".join(f"/{k} — {v}" for k, v in COMMANDS.items()) + (
    "\n\nUse /coding followed by a coding question. Only explicit questions are sent "
    "to providers. Keep passwords and private data out of chat.")
STATE = Path("/var/lib/mambabot")
CATALOG = Path("/run/mambabot-info/catalog.json")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, data, headers=None, timeout=40):
    req = urllib.request.Request(url, json.dumps(data).encode(),
                                {"Content-Type": "application/json", **(headers or {})})
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with client.open(req, timeout=timeout) as response:
        return json.load(response)


def unit(name, field="ActiveState"):
    return subprocess.check_output(
        ["systemctl", "show", name, "-p", field, "--value"], timeout=5, text=True
    ).strip()


def request_backup():
    if unit("sidy-backup.service") in ("active", "activating"):
        return "A backup is already running."
    (STATE / "request").touch()
    return "Backup requested. Check /status in a few minutes."


def describe(cmd):
    if cmd == "status":
        mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        ram = int(mem["MemAvailable"].split()[0]) / 1048576
        job = "sidy-backup.service"
        last = unit(job, "ExecMainExitTimestamp") or "No completed run this boot"
        result = unit(job, "Result") if unit(job) != "activating" else "running"
        return f"Acer • load {os.getloadavg()[0]:.2f} • {ram:.1f} GiB RAM available\nBackup {result}\n{last}"
    if cmd in ("report", "projects", "alerts"):
        try:
            state = json.loads(Path("/var/lib/mambabot-reports/state.json").read_text())
            if time.time() - state["updated"] > 900:
                return "Reports are stale. Check the reporting timer."
            return state[cmd]
        except (OSError, ValueError, KeyError):
            return "Reporting snapshot unavailable."
    data = json.loads(CATALOG.read_text())
    if time.time() - data["timestamp"] > 300:
        return "Server inventory is stale. Check the inventory timer."
    return data[cmd]


class Bot:
    def __init__(self, cfg, hook_key, claude=None):
        self.owner = cfg["owner"]
        if type(self.owner) is not int or self.owner < 1 or not cfg["token"] or not hook_key:
            raise ValueError("Pairing required")
        self.token = cfg["token"]
        self.name = cfg["name"].lower()
        self.hook_key = hook_key
        self.claude = claude
        self.since = cfg["since"]
        self.pending = None

    def api(self, method, **payload):
        return post(f"https://api.telegram.org/bot{self.token}/{method}", payload)["result"]

    def send(self, text, **extra):
        for i in range(0, min(len(text), 12000), 3000):
            self.api("sendMessage", chat_id=self.owner, text=text[i:i+3000],
                     link_preview_options={"is_disabled": True}, **extra)

    def handle(self, update):
        cb = update.get("callback_query")
        msg = (cb or update).get("message") or {}
        actor = (cb or msg).get("from") or {}
        chat = msg.get("chat") or {}
        if (actor.get("id") != self.owner or actor.get("is_bot", True)
                or chat.get("type") != "private" or chat.get("id") != self.owner):
            return
        if cb:
            return self.confirm(cb, msg)
        if (msg.get("date", 0) < max(self.since, time.time() - 600)
                or msg.get("forward_origin") or msg.get("via_bot") or msg.get("sender_chat")):
            return
        text = msg.get("text", "").strip()
        if not text:
            return
        parts = text.split(maxsplit=1)
        command, _, target = parts[0].lower().partition("@")
        if target and target != self.name:
            return
        cmd = command.removeprefix("/")
        if not command.startswith("/") or cmd not in COMMANDS:
            if command != "/pair":
                self.send(HELP)
            return
        if cmd == "help":
            return self.send(HELP)
        if cmd == "cancel":
            self.pending = None
            return self.send("Cancelled.")
        if cmd == "backup":
            self.pending = None
            key = secrets.token_hex(16)
            buttons = [[{"text": label, "callback_data": action + key}
                        for action, label in (("yes:", "Run backup"), ("no:", "Cancel"))]]
            result = self.api("sendMessage", chat_id=self.owner,
                              text="Start an encrypted home and Nextcloud backup? Nextcloud will briefly enter maintenance. Valid for 90 seconds.",
                              reply_markup={"inline_keyboard": buttons})
            self.pending = (key, result["message_id"], time.monotonic()+90)
            return
        if cmd in ("coding", "claude"):
            if len(parts) != 2:
                return self.send(f"Use /{cmd} followed by a coding question.")
            task = parts[1]
            if cmd == "claude":
                if not self.claude:
                    return self.send("Claude is not configured. Use /coding for DeepSeek.")
                result = post("https://api.anthropic.com/v1/messages",
                              {"model": self.claude["model"], "max_tokens": 1200,
                               "messages": [{"role": "user", "content": task}]},
                              {"x-api-key": self.claude["key"], "anthropic-version": "2023-06-01"}, 180)
                return self.send("\n".join(b["text"] for b in result["content"] if b["type"] == "text"))
            result = post("http://127.0.0.1:15678/webhook/mambabot-coding-v2",
                          {"task": task}, {"X-Mamba-Key": self.hook_key}, 215)
            return self.send(result["answer"])
        self.send(describe(cmd))

    def confirm(self, cb, msg):
        data = cb.get("data", "")
        if not self.pending:
            return self.api("answerCallbackQuery", callback_query_id=cb["id"], text="No pending request")
        key, mid, deadline = self.pending
        if (msg.get("message_id") != mid or time.monotonic() > deadline
                or data not in ("yes:"+key, "no:"+key)):
            return self.api("answerCallbackQuery", callback_query_id=cb["id"], text="Expired or invalid")
        self.pending = None
        self.api("answerCallbackQuery", callback_query_id=cb["id"])
        self.send(request_backup() if data == "yes:"+key else "Cancelled.")


def main():
    cred = Path(os.environ["CREDENTIALS_DIRECTORY"])
    cfg = json.loads((cred / "telegram").read_text())
    claude = cred / "claude"
    bot = Bot(cfg, (cred / "hook").read_text().strip(),
              json.loads(claude.read_text()) if claude.is_file() else None)
    cursor = STATE / "cursor"
    offset = int(cursor.read_text()) if cursor.exists() else 0
    if bot.api("getMe")["username"].lower() != bot.name or bot.api("getWebhookInfo")["url"]:
        raise RuntimeError("Bot identity or webhook conflict")
    print("Verified Telegram bot. Owner-only polling started.", flush=True)
    while True:
        try:
            updates = bot.api("getUpdates", offset=offset, timeout=25,
                              allowed_updates=["message", "callback_query"])
        except Exception as exc:
            print("Polling error", type(exc).__name__, getattr(exc, "code", ""), flush=True)
            time.sleep(10)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            tmp = STATE / "cursor.tmp"
            tmp.write_text(str(offset))
            tmp.replace(cursor)
            try:
                bot.handle(update)
            except Exception as exc:
                print("Command error", type(exc).__name__, getattr(exc, "code", ""), flush=True)
                try:
                    bot.send("The request failed. Check service status. No automatic retry.")
                except Exception:
                    pass


def start():
    try:
        main()
    except Exception as exc:
        print("Startup failed", type(exc).__name__, getattr(exc, "code", ""), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    start()
