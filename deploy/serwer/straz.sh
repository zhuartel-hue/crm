#!/usr/bin/env bash
# Straz serwera Sygnavo: co 5 minut sprawdza, czy program, baza, dysk i kopie sa w porzadku.
# - program nie odpowiada na /health 3 razy z rzedu -> restart kontenera programu (dane sa w bazie, nic nie ginie),
# - wynik w /var/lib/sygnavo/stan/straz.json (widoczny w programie i w konektorze Claude: system_status),
# - alarm mailem przez Healthchecks.io, gdy ustawiono HC_STRAZ_URL (brak sygnalu albo /fail = mail).
# Niczego nie usuwa i nie zmienia w danych. Uzycie: bash straz.sh   (sygnavo-straz.timer)
source "$(dirname "$0")/wspolne.sh"
STAN=/var/lib/sygnavo/stan
mkdir -p "$STAN" /var/lib/sygnavo/straz
LICZNIK=/var/lib/sygnavo/straz/nieudane
problemy=()

# 1. Program i baza (endpoint /health sprawdza tez baze).
if dc exec -T app python -c "import urllib.request,sys;r=urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=10);sys.exit(0 if r.status==200 else 1)" >/dev/null 2>&1; then
  echo 0 > "$LICZNIK"
else
  n=$(( $(cat "$LICZNIK" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$LICZNIK"
  problemy+=("program lub baza nie odpowiada (${n}. raz z rzedu)")
  if [ "$n" -ge 3 ]; then
    log "Restart programu po $n nieudanych sprawdzeniach"
    dc restart app >/dev/null 2>&1 || true
    echo 0 > "$LICZNIK"
    problemy+=("wykonano restart programu")
  fi
fi

# 2. Adres publiczny (certyfikat, Caddy).
if [ -n "${APP_DOMAIN:-}" ] && ! curl -fsS -m 15 -o /dev/null "https://$APP_DOMAIN/health"; then
  problemy+=("adres https://$APP_DOMAIN/health nie odpowiada z zewnatrz")
fi

# 3. Miejsce na dyskach (system i baza).
for kat in / "${DB_DATA_DIR:-/}"; do
  zajete=$(df -P "$kat" | awk 'NR==2 {gsub("%","",$5); print $5}')
  [ "${zajete:-0}" -lt 85 ] || problemy+=("dysk $kat zajety w ${zajete}%")
done

# 4. Wiek ostatniej kopii (co godzine; alarm po 3 godzinach bez nowej).
ostatnia=$(ls -1t /var/backups/sygnavo/crm-*.dump 2>/dev/null | head -1 || true)
if [ -z "$ostatnia" ]; then
  problemy+=("brak jakiejkolwiek kopii bazy na serwerze")
elif [ $(( $(date +%s) - $(stat -c %Y "$ostatnia") )) -gt 10800 ]; then
  problemy+=("ostatnia kopia bazy starsza niz 3 godziny")
fi

# 5. Nieoczekiwane bledy programu w ostatnich 5 minutach (wpisy SYGNAVO-BLAD w logu).
bledy=$(docker logs --since 6m crm-app-1 2>&1 | grep -c 'SYGNAVO-BLAD' || true)
[ "${bledy:-0}" -lt 20 ] || problemy+=("duzo bledow programu: $bledy w 5 minut")
dzis=$(docker logs --since "$(date +%Y-%m-%dT00:00:00)" crm-app-1 2>&1 | grep -c 'SYGNAVO-BLAD' || true)

# 6. Pamiec RAM.
wolne=$(free -m | awk '/^Mem:/ {print $7}')
[ "${wolne:-1000}" -gt 150 ] || problemy+=("malo wolnej pamieci RAM: ${wolne} MB")

stan="ok"; [ ${#problemy[@]} -eq 0 ] || stan="problem"
python3 - "$STAN/straz.json" "$stan" "${dzis:-0}" "${problemy[@]}" <<'PY'
import json, sys, datetime
path, stan, dzis, *problemy = sys.argv[1:]
json.dump({"stan": stan, "czas": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "bledy_dzis": int(dzis), "problemy": problemy}, open(path + ".tmp", "w"), ensure_ascii=False)
import os; os.replace(path + ".tmp", path)
PY
if [ "$stan" = ok ]; then
  hc_ping "${HC_STRAZ_URL:-}"
else
  printf '%s\n' "${problemy[@]}"
  hc_ping "${HC_STRAZ_URL:-}" fail
fi
