#!/bin/bash
# First install for an Acer with the sidy-tools stack and sidy-backup.service.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
test "$(id -u)" = 0
source_dir=$(cd "$(dirname "$0")/.." && pwd)
cd /srv/sidy-tools
test ! -e /opt/mambabot-v2
test ! -e /etc/mambabot
test ! -e /var/lib/mambabot
if getent passwd mambabot >/dev/null; then exit 3; fi
for f in "$source_dir"/deploy/mambabot*.{service,timer,path}; do
    test ! -e "/etc/systemd/system/${f##*/}"
done
test -s automation/database.sqlite
python3 - <<'PY'
import sqlite3
db = sqlite3.connect("file:automation/database.sqlite?mode=ro", uri=True)
assert not db.execute("SELECT 1 FROM workflow_entity WHERE id='MambaBotCoding02'").fetchone()
assert not db.execute("SELECT 1 FROM credentials_entity WHERE id='MambaBotHeader02'").fetchone()
assert not db.execute("SELECT 1 FROM webhook_entity WHERE webhookPath='mambabot-coding-v2'").fetchone()
PY
systemctl start sidy-tools-backup.service
useradd --system --user-group --home-dir /var/lib/mambabot --no-create-home --shell /usr/sbin/nologin mambabot
install -d -m 755 /opt/mambabot-v2
install -d -m 700 /etc/mambabot
install -d -m 700 -o mambabot -g mambabot /var/lib/mambabot
install -m 644 "$source_dir/src/telegram_claude_bot/bot.py" "$source_dir/deploy/inventory.py" /opt/mambabot-v2/
install -m 644 "$source_dir"/deploy/mambabot*.{service,timer,path} /etc/systemd/system/
openssl rand -hex 32 > /etc/mambabot/hook
systemctl daemon-reload
systemctl enable --now mambabot-inventory.timer mambabot-backup.path
systemctl start mambabot-inventory.service
systemctl enable mambabot.service
python3 - <<'PY' | docker compose run --rm -T --no-deps --entrypoint sh n8n -ec 'umask 077; cat >/dev/shm/cred.json; n8n import:credentials --input=/dev/shm/cred.json'
import json
from pathlib import Path
print(json.dumps([dict(id="MambaBotHeader02", name="MambaBot private header",
    type="httpHeaderAuth", data={"name":"X-Mamba-Key","value":Path("/etc/mambabot/hook").read_text().strip()})]))
PY
docker compose run --rm -T --no-deps --entrypoint sh n8n -ec 'cat >/dev/shm/workflow.json; n8n import:workflow --input=/dev/shm/workflow.json' < "$source_dir/deploy/workflow.json"
docker compose run --rm -T --no-deps n8n publish:workflow --id=MambaBotCoding02
systemctl start sidy-tools-backup.service
echo "Installed. Run deploy/activate.sh after local pairing."
