#!/usr/bin/env bash
# Awaryjny dostep do konta (zgubione haslo, telefon i kody zapasowe). Tylko przez SSH na serwerze.
#   ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh lista'
#   ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh haslo <e-mail>'
#   ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh wylacz-2fa <e-mail>'
#   ssh sygnavo-1 'bash /opt/sygnavo-serwer/konto-awaryjne.sh odblokuj <e-mail>'
# Opis: docs/wiedza/faq/awaryjny-dostep-wlasciciela.md
source "$(dirname "${BASH_SOURCE[0]}")/wspolne.sh"
dc exec -T app python -m app.konto_awaryjne "$@"
