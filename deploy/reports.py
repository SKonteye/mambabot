"""Read-only probes and private owner notifications. One run per systemd tick."""
import json
import os
import subprocess
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/var/lib/mambabot-reports")
PROJECTS = ("mambabot", "yoone", "modelgate-sdk", "baati-wolof")
ZONE = ZoneInfo("Africa/Dakar")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, body=None):
    client = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, json.dumps(body).encode() if body else None,
                                 {"Content-Type": "application/json", "User-Agent": "MambaBot-report"})
    with client.open(req, timeout=7) as response:
        return json.load(response)


def send(text):
    cfg = json.loads((Path(os.environ["CREDENTIALS_DIRECTORY"]) / "telegram").read_text())
    if type(cfg["owner"]) is not int or cfg["owner"] < 1:
        raise ValueError("Invalid owner")
    reply = fetch("https://api.telegram.org/bot" + cfg["token"] + "/sendMessage",
                  dict(chat_id=cfg["owner"], text=text, protect_content=True,
                       link_preview_options={"is_disabled": True}))
    if not reply["ok"] or reply["result"]["chat"]["id"] != cfg["owner"]:
        raise RuntimeError("Delivery failed")
    print("Owner delivery confirmed", flush=True)


def save(s):
    temp = ROOT / "state.new"
    temp.write_text(json.dumps(s))
    temp.replace(ROOT / "state.json")


def unit(name, prop="ActiveState"):
    return subprocess.check_output(["systemctl", "show", name, "-p", prop, "--value"],
                                   text=True, timeout=4).strip()


def server(s, now):
    faults, lines = set(), []
    for name in ("tailscaled", "docker", "sidy-go", "mambabot", "sidy-backup.timer",
                 "sidy-tools-backup.timer", "mambabot-inventory.timer", "sidy-cron.timer"):
        if unit(name) != "active":
            faults.add(name + " inactive")
    for label, mount in (("SSD", "/"), ("HDD", "/mnt/acer-1")):
        if not os.path.ismount(mount):
            faults.add(label + " unmounted")
            continue
        fs = os.statvfs(mount)
        free = fs.f_bavail * fs.f_frsize / 2**30
        lines.append(f"{label} {free:.1f} GiB free")
        if free < 15 or fs.f_bavail < fs.f_blocks * .10:
            faults.add(label + " low space")
    mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    if int(mem["MemAvailable"].split()[0]) < 524288:
        faults.add("RAM under 512 MiB available")
    try:
        info = json.loads(Path("/run/mambabot-info/catalog.json").read_text())
        if now.timestamp() - info["timestamp"] > 360 or "None found" in info["services"]:
            faults.add("Service inventory stale or empty")
        for line in info["services"].splitlines():
            if line.startswith("sidy-tools-ollama-"):
                continue  # Intentionally disabled on the Acer.
            if not line.endswith(" running"):
                faults.add(line.split()[0] + " stopped")
    except Exception:
        faults.add("Inventory unavailable")
    running = False
    for name, label in (("sidy-backup", "Home/cloud"), ("sidy-tools-backup", "Tools")):
        job = name + ".service"
        active = unit(job) in ("active", "activating")
        running |= active and name == "sidy-backup"
        stamp = unit(job, "ExecMainExitTimestamp")
        key = name + "_last"
        if active:
            status = "running"
        elif unit(job, "Result") != "success":
            status = "failed"
            faults.add(label + " backup failed")
        else:
            if stamp:
                s[key] = stamp
            status = "last success " + s[key] if key in s else "no recorded run"
        if key in s:
            last = datetime.strptime(s[key][4:23], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZONE)
        else:
            last = datetime.fromtimestamp(s["start"], ZONE)
        if now - last > timedelta(hours=30):
            faults.add(label + " backup overdue")
        lines.append(label + " backup • " + status)
    for name, path in (("Nextcloud", "18084/status.php"), ("n8n", "15678/healthz/readiness")):
        try:
            data = fetch("http://127.0.0.1:" + path)
            ok = (data["installed"] and not data["maintenance"]) if name == "Nextcloud" else data["status"] == "ok"
        except Exception:
            ok = False
        if not ok and not (running and name == "Nextcloud"):
            faults.add(name + " unavailable")
        lines.append(name + (" online" if ok else " maintenance" if running and name == "Nextcloud" else " unavailable"))
    return faults, lines


def github(s, now):
    t = now.timestamp()
    if t - s.get("checked", 0) >= 1800:
        s["checked"] = t
        for repo in PROJECTS:
            try:
                url = "https://api.github.com/repos/SKonteye/" + repo
                meta = fetch(url)
                prs = len(fetch(url + "/pulls?state=open&per_page=100"))
                s[repo] = [meta["pushed_at"], meta["open_issues_count"], prs, t]
            except Exception:
                print("GitHub refresh failed", repo)
    rows, stale = [], set()
    for repo in PROJECTS:
        if repo not in s:
            stale.add("GitHub unavailable • " + repo)
            rows.append(repo + " • unavailable")
            continue
        pushed, total, prs, stamp = s[repo]
        age = t - stamp
        if age > 3900:
            stale.add("GitHub stale • " + repo)
        counts = f"{prs} PRs, {max(0,total-prs)} issues" if prs < 100 else f"100+ PRs, {total} total open"
        rows.append(f"{repo} • {counts} • push {pushed[:16].replace('T',' ')}" + (" (cached)" if stamp < s["checked"] else ""))
    return stale, "GitHub • SKonteye • Dakar\n" + "\n".join(rows)


def changes(s, faults):
    old = set(s.get("alerted", []))
    previous = set(s.get("previous", []))
    current = (faults & previous) | (old & (faults | previous))
    s["previous"] = sorted(faults)
    return current, (["Alert • " + x for x in sorted(current-old)] +
                     ["Recovered • " + x for x in sorted(old-current)])


def tick(now):
    path = ROOT / "state.json"
    s = json.loads(path.read_text()) if path.exists() else {"start": now.timestamp()}
    try:
        faults, lines = server(s, now)
    except Exception as exc:
        print("Probe failed", type(exc).__name__)
        faults, lines = {"Server checks incomplete"} | set(s.get("alerted", [])), []
    stale, projects = github(s, now)
    faults |= stale
    if now.timestamp() - s.get("sample", 0) >= 240:
        current, alerts = changes(s, faults)
        s["sample"] = now.timestamp()
    else:
        current, alerts = set(s.get("alerted", [])), []
    updates = []
    seen = dict(s.get("seen", {}))
    for repo in PROJECTS:
        if repo not in s:
            continue
        values = s[repo][:3]
        if repo in seen and values != seen[repo]:
            updates.append(next(row for row in projects.splitlines() if row.startswith(repo + " •")))
        seen[repo] = values
    day = now.date().isoformat()
    weekly = now.weekday() == 4 and now.hour >= 18 and s.get("weekly") != day
    daily = now.hour >= 7 and s.get("daily") != day
    initial = not s.get("installed")
    title = now.strftime("%a %d %b • %H:%M Dakar")
    health = "\n".join(sorted(faults)) or "All monitored checks passed"
    report = title + "\n" + health + "\n" + "\n".join(lines) + "\n\n" + projects
    s.update(report=report, projects=projects, alerts=title+"\n"+health, updated=now.timestamp())
    save(s)
    if daily or initial or weekly:
        heading = "Monitoring started" if initial else "Weekly report" if weekly else "Good morning, Sidy"
        if weekly:
            recent = [r for r in PROJECTS if r in s and datetime.fromisoformat(s[r][0]) >= now-timedelta(days=7)]
            heading += "\nPushed in last 7 days • " + (", ".join(recent) or "none recorded")
            heading += f"\nConfirmed alerts since last weekly report • {s.get('events',0)}"
        send(heading + "\n" + report + ("\n" + "\n".join(alerts) if alerts else ""))
        s["installed"] = True
        if weekly:
            s.update(weekly=day, events=0)
        if daily:
            s["daily"] = day
    elif alerts or updates:
        if updates:
            alerts += ["GitHub changes"] + updates
        send("Acer • " + title + "\n" + "\n".join(alerts))
    s["seen"] = seen
    s["events"] = s.get("events", 0) + len(current-set(s.get("alerted", [])))
    s["alerted"] = sorted(current)
    save(s)


if __name__ == "__main__":
    try:
        tick(datetime.now(ZONE))
    except Exception as exc:
        print("Report run failed", type(exc).__name__, getattr(exc, "code", ""))
        raise SystemExit(1)
