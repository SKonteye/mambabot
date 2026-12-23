# MambaBot 2.0

A private Telegram assistant for one owner on a Linux server. The default coding route sends an explicit question to a local n8n workflow, then to DeepSeek through the host's signed-in OpenCode Go runner. No automatic daily reports are enabled.

**Use a dedicated Telegram bot.** Create one with [BotFather](https://t.me/BotFather). Reusing a trading bot's token can interrupt its update stream. Never put tokens, one-time pairing codes, OpenCode credentials or private configuration in Git.

## Commands

| Command | Action |
|---|---|
| /start or /help | Show commands |
| /status | Show load, free RAM and last main backup result |
| /storage | Show free space on the SSD and backup disk |
| /services | Show the cloud and automation container states |
| /workflows | List n8n workflow names and publication states |
| /projects | Report project selection status. No project is connected by default |
| /coding followed by a question | Ask DeepSeek via OpenCode Go |
| /claude followed by a question | Ask Claude if separately configured |
| /backup | Request a home and cloud backup with a 90-second confirmation |
| /cancel | Invalidate a pending confirmation |

Only the paired Telegram user in their own private chat can issue commands or confirm a backup. A confirmation is bound to the message and a single-use random value. Stale commands, forwarded messages, groups and attachments are ignored. A backup briefly puts Nextcloud into maintenance mode. Check /status for completion.

## Installation on the existing Acer stack

This branch targets Python 3.11+, systemd, Docker Compose and n8n 3.x. The Telegram worker needs no pip packages. Run the tests with `python3 -m unittest discover -s tests -v`.

The installer assumes the existing sidy-tools stack in /srv/sidy-tools, n8n on loopback port 15678, SQLite in automation/database.sqlite, a Docker-only OpenCode relay at `http://sidy-go:8090/review`, and the sidy-backup and sidy-tools-backup services. The relay accepts a JSON task and returns an answer. The host controls model selection and denies agent tools. Configure this upstream before installation.

1. Review deploy/install.sh and the systemd units. From the repository root run `sudo bash deploy/install.sh` once. It backs up the tools, creates a dedicated system account, imports a credential and the protected workflow, and enables the service. The bot will wait for pairing.
2. From the Ubuntu desktop run `python3 deploy/pair.py` as the regular user. Enter only the dedicated token in the masked dialog. Send the displayed one-time command to the named bot in a private chat. The helper refuses an active webhook. It cannot guarantee another poller is absent.
3. Run `sudo bash deploy/activate.sh "$USER"` once to install the paired identity as a systemd credential and start polling. Send /start and /status in the private chat. Check `systemctl status mambabot.service` if needed.

Enrollment writes a private file under ~/.config/mambabot-v2. System credentials are under /etc/mambabot and must be protected separately during recovery. The n8n credential and the hook file must match. A root-owned inventory task refreshes service and workflow summaries every two minutes. The Telegram process has no Docker socket, shell command interface, screenshot access or access to home folders. A path unit can start only the named backup service.

## Optional Claude

Create a root-only file /etc/mambabot/claude with JSON fields `key` and `model` for the Anthropic Messages API. Add `LoadCredential=claude:/etc/mambabot/claude` under [Service] in a mambabot.service override. Reload systemd and restart the bot. Only /claude uses this separate account and its billing. There is no automatic fallback.

## Privacy and recovery

Telegram transports messages and responses. Only /coding and /claude prompts go to the respective AI provider. Provider usage limits apply. Keep secrets out of prompts. The n8n workflow disables execution history for this route, but Telegram and the OpenCode runner may retain messages or sessions.

The original release is preserved in [Git history](https://github.com/SKonteye/mambabot/tree/3c6e32ded4ca21b663731e3ebb74c9ecb78b2a76). Historical helper modules under legacy/v1 are inert text references. Do not run them as a bot. The old CLI approval bypass, unrestricted screenshots and file handlers are outside the v2 runtime.
