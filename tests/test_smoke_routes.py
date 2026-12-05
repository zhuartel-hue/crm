"""Kazda strona bez parametrow otwiera sie bez bledu serwera (500) dla zalogowanego wlasciciela."""

SKIP = {"/logout", "/wyloguj"}


def _get_routes():
    from app.main import app
    from tests.trasy import all_routes

    yield from sorted({t.path for t in all_routes(app) if "GET" in t.methods and "{" not in t.path and t.path not in SKIP})


def test_every_simple_page_opens(client, monkeypatch):
    from app import config

    # Rejestracja jest w testach zamknieta (503 "chwilowo wylaczona"); otwieramy ja, zeby sprawdzic strone.
    monkeypatch.setattr(config, "SIGNUP_OPEN", True)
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
