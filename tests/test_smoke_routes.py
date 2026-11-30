"""Kazda strona bez parametrow otwiera sie bez bledu serwera (500) dla zalogowanego wlasciciela."""
from fastapi.routing import APIRoute

SKIP = {"/logout", "/wyloguj"}


def _get_routes():
    from app.main import app
    for r in app.routes:
        if isinstance(r, APIRoute) and "GET" in r.methods and "{" not in r.path and r.path not in SKIP:
            yield r.path


def test_every_simple_page_opens(client):
    bad = []
    for path in _get_routes():
        try:
            resp = client.get(path, follow_redirects=False)
        except Exception as e:  # wyjatek w aplikacji = blad 500
            bad.append(f"{path}: {type(e).__name__}: {e}")
            continue
        if resp.status_code >= 500:
            bad.append(f"{path}: {resp.status_code}")
    assert not bad, "\n".join(bad)
