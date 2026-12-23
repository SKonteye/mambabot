"""Local one-way catalog. No keys, filenames, or workflow bodies are exported."""
import json
import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path


def main():
    rows = []
    for name, mount in [("SSD", "/"), ("HDD", "/mnt/acer-1")]:
        if os.path.ismount(mount):
            s = shutil.disk_usage(mount)
            rows.append(f"{name} {s.free/2**30:.1f} / {s.total/2**30:.1f} GiB free")
        else:
            rows.append(name + " unmounted")
    info = {"timestamp": time.time(), "storage": "\n".join(rows)}
    try:
        db = sqlite3.connect("file:/srv/sidy-tools/automation/database.sqlite?mode=ro", uri=True)
        names = db.execute("SELECT name, active FROM workflow_entity ORDER BY name LIMIT 40")
        info["workflows"] = "\n".join(f"{name[:80]} • {'published' if active else 'inactive'}"
                                       for name, active in names) or "No workflows."
        db.close()
    except sqlite3.Error:
        info["workflows"] = "Inventory unavailable."
    out = subprocess.check_output(["/usr/bin/docker", "ps", "-a", "--format",
                                   "{{.Names}} {{.State}}"], text=True, timeout=10)
    info["services"] = "\n".join(line for line in out.splitlines()
                                  if line.startswith(("sidy-tools-", "sidy-cloud-"))) or "None found."
    info["projects"] = "No project selected. No repositories connected."
    directory = Path("/run/mambabot-info")
    staged = directory / "catalog.new"
    staged.write_text(json.dumps(info))
    staged.replace(directory / "catalog.json")


if __name__ == "__main__":
    main()
