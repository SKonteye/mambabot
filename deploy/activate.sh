#!/bin/bash
set -euo pipefail
umask 077
test "$(id -u)" = 0
test -d /etc/mambabot
test ! -e /etc/mambabot/telegram
runuser -u "${1:?supply paired Linux username}" -- python3 -I - <<'PY' | python3 -I -c '
import sys,json,os,re
cfg=json.load(sys.stdin)
assert type(cfg["owner"]) is int and cfg["owner"]>0
assert re.fullmatch(r"[0-9]+:[\w-]+",cfg["token"])
with open("/etc/mambabot/telegram","x") as f:json.dump(cfg,f)
'
from pathlib import Path
print((Path.home()/".config/mambabot-v2/telegram").read_text())
PY
systemctl start mambabot.service
sleep 4
systemctl is-active mambabot.service
journalctl -u mambabot -n 4 --no-pager
