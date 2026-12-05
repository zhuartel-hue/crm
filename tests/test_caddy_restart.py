"""Przy wgrywaniu wersji klient nie moze zobaczyc golego 502 (wlasciciel 5.12.2026)."""
from pathlib import Path

CADDY = Path(__file__).resolve().parent.parent / "deploy" / "serwer" / "Caddyfile"


def _app_block() -> str:
    s = CADDY.read_text(encoding="utf-8")
    start = s.index("{$APP_DOMAIN}{$APP_ALIASES} {")
    return s[start:s.index("\n}\n", start)]


def test_app_proxy_waits_for_restart():
    b = _app_block()
    assert "reverse_proxy app:8000 {" in b
    assert "lb_try_duration" in b and "lb_try_interval" in b


def test_app_has_maintenance_page_instead_of_502():
    b = _app_block()
    assert "handle_errors 502 503 504" in b
    assert "trwa aktualizacja" in b and 'http-equiv="refresh"' in b
