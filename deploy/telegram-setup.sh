#!/usr/bin/env bash
# One-time Telegram bot setup for Casa Sole Palermo (run it in Google Cloud Shell,
# after gcp-setup.sh and after the first successful deploy).
#
#   PROJECT_ID=<your-project-id> bash telegram-setup.sh
#
# 1. Asks for the bot token from @BotFather (hidden input) and checks it.
# 2. Stores the token and a random webhook secret in Secret Manager.
# 3. Turns Telegram on in the Cloud Run service (TELEGRAM_DRY_RUN=false).
# 4. Registers the webhook and sets the bot's commands and descriptions (IT/EN).
# Safe to run again: existing secrets are kept.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID, e.g. PROJECT_ID=casa-sole-123456 bash telegram-setup.sh}"
REGION="europe-west1"
SERVICE="casa-sole-palermo"
TOKEN_SECRET="telegram-bot-token"
HOOK_SECRET="telegram-webhook-secret"
RUNTIME_EMAIL="casa-sole-runtime@${PROJECT_ID}.iam.gserviceaccount.com"

step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
has_version() {
  [ -n "$(gcloud secrets versions list "$1" --filter='state=enabled' --format='value(name)' --limit=1 2>/dev/null)" ]
}
# The token is part of the Bot API URL: curl never prints it, and we never echo it.
tg() { curl -sS --fail-with-body "https://api.telegram.org/bot${BOT_TOKEN}/$1" -H 'Content-Type: application/json' -d "$2"; }
json() { python3 -c "import json,sys; print(json.load(sys.stdin)$1)"; }

gcloud config set project "$PROJECT_ID" >/dev/null

step "Bot token"
gcloud secrets describe "$TOKEN_SECRET" >/dev/null 2>&1 ||
  gcloud secrets create "$TOKEN_SECRET" --replication-policy=automatic >/dev/null
if has_version "$TOKEN_SECRET"; then
  echo "Token already stored in Secret Manager."
  BOT_TOKEN="$(gcloud secrets versions access latest --secret="$TOKEN_SECRET")"
else
  read -rsp "Paste the bot token from @BotFather and press Enter (input is hidden): " BOT_TOKEN; echo
  BOT_TOKEN="$(printf '%s' "$BOT_TOKEN" | tr -d '[:space:]')"
fi
BOT_USERNAME="$(curl -sS "https://api.telegram.org/bot${BOT_TOKEN}/getMe" | json "['result']['username']" 2>/dev/null)" || {
  echo "Telegram did not accept this token. Check it in @BotFather (/mybots -> API Token)." >&2
  exit 1
}
echo "Token is valid: @${BOT_USERNAME}"
has_version "$TOKEN_SECRET" ||
  printf '%s' "$BOT_TOKEN" | gcloud secrets versions add "$TOKEN_SECRET" --data-file=- >/dev/null

step "Webhook secret (random, Telegram sends it back on every call)"
gcloud secrets describe "$HOOK_SECRET" >/dev/null 2>&1 ||
  gcloud secrets create "$HOOK_SECRET" --replication-policy=automatic >/dev/null
has_version "$HOOK_SECRET" ||
  openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add "$HOOK_SECRET" --data-file=- >/dev/null
WEBHOOK_SECRET="$(gcloud secrets versions access latest --secret="$HOOK_SECRET")"

step "Only the running service may read the two secrets"
for s in "$TOKEN_SECRET" "$HOOK_SECRET"; do
  gcloud secrets add-iam-policy-binding "$s" --member="serviceAccount:${RUNTIME_EMAIL}" \
    --role=roles/secretmanager.secretAccessor >/dev/null
done

step "Turning Telegram on in Cloud Run (new revision, ~1 minute)"
gcloud run services update "$SERVICE" --region "$REGION" --quiet \
  --update-env-vars "TELEGRAM_DRY_RUN=false" \
  --update-secrets "TELEGRAM_BOT_TOKEN=${TOKEN_SECRET}:latest,TELEGRAM_WEBHOOK_SECRET=${HOOK_SECRET}:latest"
URL="$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')"

step "Registering the webhook: ${URL}/webhooks/telegram"
tg setWebhook "$(python3 - "$URL" "$WEBHOOK_SECRET" <<'PY'
import json, sys
print(json.dumps({
    "url": f"{sys.argv[1]}/webhooks/telegram",
    "secret_token": sys.argv[2],
    "allowed_updates": ["message"],
    "drop_pending_updates": True,
    "max_connections": 5,
}))
PY
)" | json "['description']"

step "Bot commands and descriptions (Italian, English, default)"
tg setMyCommands '{"commands":[{"command":"start","description":"Welcome and example questions"},{"command":"help","description":"How to use the assistant"}]}' >/dev/null
tg setMyCommands '{"language_code":"it","commands":[{"command":"start","description":"Benvenuto ed esempi di domande"},{"command":"help","description":"Come usare l’assistente"}]}' >/dev/null
tg setMyDescription '{"description":"Virtual assistant of Casa Sole Palermo, a B&B in the historic centre of Palermo. Ask about breakfast, check-in, getting here and more, in English or Italian. Demo project: the B&B is fictional."}' >/dev/null
tg setMyDescription '{"language_code":"it","description":"Assistente virtuale di Casa Sole Palermo, un B&B nel centro storico di Palermo. Chiedi della colazione, del check-in, di come arrivare e altro, in italiano o in inglese. Progetto dimostrativo: il B&B è immaginario."}' >/dev/null
tg setMyShortDescription '{"short_description":"B&B assistant in Palermo (demo project). English and Italian."}' >/dev/null
tg setMyShortDescription '{"language_code":"it","short_description":"Assistente del B&B a Palermo (progetto demo). Italiano e inglese."}' >/dev/null

step "Done"
echo "Bot: https://t.me/${BOT_USERNAME}"
echo "Last step: in GitHub set the repository variable TELEGRAM_ENABLED=true,"
echo "so that future automatic deploys keep Telegram on."
