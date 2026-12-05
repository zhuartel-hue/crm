"""Nowa wiadomosc bez aktywnej skrzynki (5.12.2026): na panelu testowym skrzynki sa celowo wylaczone
(kopia bazy, zero wysylki), wiec ekran mowi "Panel testowy..." zamiast mylacego "Brak aktywnej skrzynki
... Dodaj skrzynke". W programie (nie testowym) zostaje dawny komunikat, a z aktywna skrzynka formularz."""
from test_mail import _account, fake_mail  # noqa: F401


def _deactivate_all():
    from app.db import SessionLocal
    from app.models import MailAccount

    with SessionLocal() as db:
        for a in db.query(MailAccount).all():
            a.active = False
        db.commit()


def test_compose_with_inactive_boxes_on_test_panel_says_test_panel(client, fake_mail, monkeypatch):  # noqa: F811
    from app.main import templates

    _account(client)
    # Aktywna skrzynka: formularz wysylki, bez zadnego komunikatu (regresja).
    page = client.get("/poczta/nowa").text
    assert 'action="/poczta/nowa"' in page and "Brak aktywnej skrzynki" not in page and "c-test-panel" not in page
    _deactivate_all()
    # Program (nie panel testowy): dawny komunikat z linkiem do dodania skrzynki.
    monkeypatch.setitem(templates.env.globals, "TEST_PANEL", False)
    page = client.get("/poczta/nowa").text
    assert "Brak aktywnej skrzynki" in page and "c-test-panel" not in page
    # Panel testowy: jasna informacja, gdzie wyslac, bez "Dodaj skrzynke" (oferta i faktura tak samo, ten sam ekran).
    monkeypatch.setitem(templates.env.globals, "TEST_PANEL", True)
    for url in ("/poczta/nowa", "/poczta/nowa?oferta=0", "/poczta/nowa?faktura=0"):
        page = client.get(url).text
        assert 'id="c-test-panel"' in page and "Panel testowy: tu maile się nie wysyłają" in page, url
        assert "https://app.sygnavo.com/" in page and "Brak aktywnej skrzynki" not in page, url
        assert 'action="/poczta/nowa"' not in page, url
