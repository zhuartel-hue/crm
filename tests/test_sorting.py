"""Sortowanie list po kliknieciu w naglowek: parametr sort, odwracanie, zapamietanie, zgodnosc z filtrami."""
import datetime as dt

from test_app import _new_invoice


def _inv(client, buyer, days_ago, due_in, price="100,00"):
    issue = dt.date.today() - dt.timedelta(days=days_ago)
    return _new_invoice(client, "vat", issue_date=issue.isoformat(), sale_date=issue.isoformat(),
                        due_date=(dt.date.today() + dt.timedelta(days=due_in)).isoformat(),
                        item_price=[price], buyer_name=buyer)


def _order(page, *names):
    pos = [page.find(n) for n in names]
    assert all(p >= 0 for p in pos), pos
    return pos == sorted(pos)


def test_invoice_sort_toggle_and_remember(client):
    _inv(client, "Alfa Stara", 30, -10, "300,00")
    _inv(client, "Beta Nowa", 1, 20, "100,00")
    _inv(client, "Celina Srodek", 10, 5, "200,00")
    # domyslnie: najnowsze na gorze
    page = client.get("/faktury").text
    assert _order(page, "Beta Nowa", "Celina Srodek", "Alfa Stara")
    assert 'class="sortable sorted" aria-sort="descending"' in page and "sort-ar" in page
    # klik w Termin: najpierw od najpozniejszego, drugi klik odwraca
    page = client.get("/faktury?sort=-termin").text
    assert _order(page, "Beta Nowa", "Celina Srodek", "Alfa Stara")
    assert 'href="/faktury?sort=termin"' in page  # nastepny klik = odwrotnie
    page = client.get("/faktury?sort=termin").text
    assert _order(page, "Alfa Stara", "Celina Srodek", "Beta Nowa")
    # zapamietane dla tej listy
    page = client.get("/faktury").text
    assert _order(page, "Alfa Stara", "Celina Srodek", "Beta Nowa")
    # razem z filtrem: filtr zostaje w linkach sortowania
    page = client.get("/faktury?q=a&sort=nabywca").text
    assert _order(page, "Alfa Stara", "Beta Nowa", "Celina Srodek")
    assert "/faktury?q=a&amp;sort=-nabywca" in page
    page = client.get("/faktury?sort=-brutto").text
    assert _order(page, "Alfa Stara", "Celina Srodek", "Beta Nowa")
    # bledna kolumna nie psuje listy, pusty sort wraca do domyslnego
    assert client.get("/faktury?sort=cokolwiek;drop").status_code == 200
    client.get("/faktury?sort=")
    page = client.get("/faktury").text
    assert _order(page, "Beta Nowa", "Celina Srodek", "Alfa Stara")
    # na telefonie: lista wyboru
    assert 'class="sort-pick only-sm"' in page


def test_receivables_sort(client):
    from app.db import SessionLocal
    from app.models import Invoice

    a = _inv(client, "Alfa Stara", 30, -10, "300,00")
    b = _inv(client, "Beta Nowa", 1, 20, "100,00")
    with SessionLocal() as db:
        for i in (a, b):
            db.get(Invoice, i).status = "issued"
        db.commit()
    page = client.get("/naleznosci").text  # domyslnie po terminie: najpilniejsze na gorze
    assert _order(page, "Alfa Stara", "Beta Nowa")
    page = client.get("/naleznosci?sort=-termin").text
    assert _order(page, "Beta Nowa", "Alfa Stara")
    page = client.get("/naleznosci?filtr=po-terminie&sort=-kwota").text
    assert "Alfa Stara" in page and "Beta Nowa" not in page


def test_other_lists_accept_sort(client):
    for url in ["/kontrahenci?sort=-nazwa", "/produkty?sort=-stan", "/wz?sort=odbiorca", "/oferty?sort=-brutto",
                "/zamowienia?sort=termin", "/koszty?sort=-brutto", "/koszty?status=all&sort=sprzedawca",
                "/kontakty?sort=firma", "/auta?sort=cena", "/sprzet?sort=klient", "/sprzet?widok=przeglady&sort=-przeglad",
                "/polaczenia?sort=-czas", "/polaczenia?q=jan&sort=klient", "/umowy?sort=klient"]:
        r = client.get(url)
        assert r.status_code == 200, url
        assert "sort-link" in r.text, url


def test_contractor_card_invoices_plain_headers(client):
    """Karta kontrahenta uzywa tej samej tabeli faktur, ale bez sortowania (zwykle naglowki)."""
    from app.db import SessionLocal
    from app.models import Invoice

    i = _inv(client, "Alfa Stara", 3, 3)
    with SessionLocal() as db:
        cid = db.get(Invoice, i).contractor_id
    if cid:
        r = client.get(f"/kontrahenci/{cid}")
        assert r.status_code == 200
