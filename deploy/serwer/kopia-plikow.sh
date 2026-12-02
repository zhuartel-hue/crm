#!/usr/bin/env bash
# Kopia magazynu plikow (Hetzner Object Storage) na Storage Box, co noc.
# Pliki w magazynie sa juz zaszyfrowane przez aplikacje (PLIKI_KLUCZ), wiec kopiujemy je 1:1.
# Usuniete w magazynie trafiaja do pliki-usuniete/<data> i sa tam 30 dni (mozna je odtworzyc).
# Uzycie: bash kopia-plikow.sh   (sygnavo-kopia-plikow.timer). Bez PLIKI_S3_* w .env aplikacji nic nie robi.
source "$(dirname "$0")/wspolne.sh"
umask 077

# Ustawienia magazynu z .env aplikacji (tylko zmienne PLIKI_*).
set -a
# shellcheck disable=SC1090
. <(grep -E '^PLIKI_(S3_[A-Z_]+|PRZEDROSTEK)=' "$APP_DIR/.env" || true)
set +a
if [ -z "${PLIKI_S3_BUCKET:-}" ]; then
  echo "Magazyn plikow nie jest wlaczony (brak PLIKI_S3_BUCKET), nic do kopiowania."
  exit 0
fi
command -v rclone >/dev/null || blad "Brak rclone (apt-get install -y rclone)."

hc_ping "${HC_KOPIA_PLIKOW_URL:-}" start
trap 'hc_ping "${HC_KOPIA_PLIKOW_URL:-}" fail' ERR

# Zrodlo: bucket S3. Cel: Storage Box po SFTP, z tymi samymi danymi co restic (alias "storagebox" w ~/.ssh/config).
export RCLONE_CONFIG_MAGAZYN_TYPE=s3 RCLONE_CONFIG_MAGAZYN_PROVIDER=Other \
  RCLONE_CONFIG_MAGAZYN_ENDPOINT="$PLIKI_S3_ENDPOINT" RCLONE_CONFIG_MAGAZYN_REGION="${PLIKI_S3_REGION:-nbg1}" \
  RCLONE_CONFIG_MAGAZYN_ACCESS_KEY_ID="$PLIKI_S3_KLUCZ_DOSTEPU" RCLONE_CONFIG_MAGAZYN_SECRET_ACCESS_KEY="$PLIKI_S3_SEKRET"
SB_HOST=$(ssh -G storagebox | awk '$1=="hostname"{print $2}')
SB_USER=$(ssh -G storagebox | awk '$1=="user"{print $2}')
SB_PORT=$(ssh -G storagebox | awk '$1=="port"{print $2}')
SB_KEY=$(ssh -G storagebox | awk '$1=="identityfile"{print $2; exit}')
SB_KEY="${SB_KEY/#\~/$HOME}"
export RCLONE_CONFIG_SBOX_TYPE=sftp RCLONE_CONFIG_SBOX_HOST="$SB_HOST" RCLONE_CONFIG_SBOX_USER="$SB_USER" \
  RCLONE_CONFIG_SBOX_PORT="$SB_PORT" RCLONE_CONFIG_SBOX_KEY_FILE="$SB_KEY" RCLONE_CONFIG_SBOX_SHELL_TYPE=unix

P="${PLIKI_PRZEDROSTEK:-prod}"
DZIS=$(date +%Y%m%d)
log "Kopia plikow: magazyn:$PLIKI_S3_BUCKET/$P -> Storage Box pliki/$P"
rclone sync "magazyn:$PLIKI_S3_BUCKET/$P" "sbox:pliki/$P" --backup-dir "sbox:pliki-usuniete/$DZIS/$P" \
  --transfers 4 --checkers 8 --size-only --stats-one-line --stats 0 -q
# Usuniete pliki trzymamy 30 dni.
rclone delete "sbox:pliki-usuniete" --min-age 30d --rmdirs -q || true
N=$(rclone size "sbox:pliki/$P" --json | jq -r '"\(.count) plikow, \(.bytes) B"')
log "Kopia plikow OK: $N"
mkdir -p /var/lib/sygnavo/stan
printf '{"stan":"ok","czas":"%s","pliki":"%s"}\n' "$(date -Iseconds)" "$N" > /var/lib/sygnavo/stan/kopia-plikow.json
hc_ping "${HC_KOPIA_PLIKOW_URL:-}"
