"""Lista faktur: zakres dat od-do, zakladki zaplaty, zestawienie (druk/PDF/CSV) z biezacego widoku, izolacja firm."""
import datetime as dt

from test_app import _new_invoice


def _inv(client, days_ago, buyer, due_in=7, price="123,00"):
    d = dt.date.today() - dt.timedelta(days=days_ago)
    return _new_invoice(client, "vat", issue_date=d.isoformat(), sale_date=d.isoformat(),
                        due_date=(d + dt.timedelta(days=due_in)).isoformat(), buyer_name=buyer, item_price=[price])


def test_tabs_dates_and_statement(client):
    paid = _inv(client, 40, "Zapłacony Sp. z o.o.")
    late = _inv(client, 30, "Spóźniony SA", price="1230,00")
    fresh = _inv(client, 1, "Świeży Jan", due_in=14)
    client.post(f"/faktury/{paid}/zaplacona")
    proforma = _new_invoice(client, "proforma", buyer_name="Proforma Klient",
                            issue_date=dt.date.today().isoformat(), sale_date=dt.date.today().isoformat())

    page = client.get("/faktury").text
    assert "Niezapłacone <span class=\"cnt\">2</span>" in page and "Zapłacone <span class=\"cnt\">1</span>" in page
    assert "Po terminie <span class=\"cnt\">1</span>" in page
    unpaid = client.get("/faktury?zaplata=nieoplacone").text
    assert "Spóźniony SA" in unpaid and "Świeży Jan" in unpaid and "Zapłacony" not in unpaid and "Proforma Klient" not in unpaid
    late_only = client.get("/faktury?zaplata=po-terminie").text
    assert "Spóźniony SA" in late_only and "Świeży Jan" not in late_only
    paid_only = client.get("/faktury?zaplata=oplacone").text
    assert "Zapłacony Sp. z o.o." in paid_only and "Spóźniony" not in paid_only

    # zakres dat (od > do zamienia sie), stary link ?miesiac= dziala dalej
    od = (dt.date.today() - dt.timedelta(days=35)).isoformat()
    do = (dt.date.today() - dt.timedelta(days=5)).isoformat()
    ranged = client.get(f"/faktury?od={do}&do={od}").text
    assert "Spóźniony SA" in ranged and "Świeży Jan" not in ranged and "Zapłacony" not in ranged
    assert client.get("/faktury?od=zle&do=").status_code == 200
    # pola tekstowe dd.mm.rrrr (bez systemowego kalendarza), takze z przecinkami z klawiatury iPhone'a
    pl = lambda iso: dt.date.fromisoformat(iso).strftime("%d.%m.%Y")  # noqa: E731
    ranged_pl = client.get(f"/faktury?od={pl(od)}&do={pl(do).replace('.', ',')}").text
    assert "Spóźniony SA" in ranged_pl and "Świeży Jan" not in ranged_pl
    assert f'name="od" value="{pl(od)}"' in ranged_pl and 'type="date"' not in ranged_pl
    month = (dt.date.today() - dt.timedelta(days=1)).strftime("%Y-%m")  # miesiac "Swiezego" (wystawiona wczoraj)
    assert "Świeży Jan" in client.get(f"/faktury?miesiac={month}").text
    # linki zakladek zachowuja filtry, zestawienie dostaje komplet
    assert f"od={od}&amp;do={do}&amp;zaplata=nieoplacone" in client.get(f"/faktury?od={od}&do={do}").text

    # zestawienie: te same filtry, sumy do zaplaty
    doc = client.get("/faktury/zestawienie/druk?zaplata=nieoplacone").text
    assert "Zestawienie faktur" in doc and "Niezapłacone" in doc and "Spóźniony SA" in doc and "Zapłacony" not in doc
    assert "1\xa0353,00" in doc  # 1230 + 123 do zaplaty
    full = client.get("/faktury/zestawienie/druk").text
    assert "Proforma Klient" in full and "nie wchodzą do sum" in full
    csv = client.get("/faktury/zestawienie/csv?zaplata=po-terminie")
    assert csv.headers["content-type"].startswith("text/csv")
    body = csv.content.decode("utf-8-sig")
    assert body.startswith("Numer;Rodzaj") and "Spóźniony SA" in body and "Świeży" not in body
    pdf = client.get(f"/faktury/zestawienie/pdf?od={od}&do={do}")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.get("/faktury/zestawienie/xls").status_code == 404
    assert proforma and fresh and late


def test_statement_only_current_company(client):
    _inv(client, 3, "Klient Margot Unikat")
    assert "Klient Margot Unikat" in client.get("/faktury/zestawienie/druk").text
    client.post("/firma/2")
    for url in ("/faktury", "/faktury?zaplata=nieoplacone", "/faktury/zestawienie/druk", "/faktury/zestawienie/csv"):
        assert "Klient Margot Unikat" not in client.get(url).content.decode("utf-8-sig"), url
    client.post("/firma/1")


def test_statement_pdf_size_guard(client, monkeypatch):
    """Zestawienie PDF ponad limit nie uruchamia WeasyPrint (5 tys. faktur = ponad 1 GB pamieci i padniety serwer)."""
    import app.main as m

    monkeypatch.setattr(m, "STATEMENT_PDF_MAX", 2)
    for n in range(3):
        _inv(client, n + 1, f"Klient {n}")

    import weasyprint

    def boom(*a, **k):
        raise AssertionError("WeasyPrint uruchomiony mimo limitu")

    monkeypatch.setattr(weasyprint, "HTML", boom)
    r = client.get("/faktury/zestawienie/pdf")
    assert r.status_code == 200 and "Za dużo faktur do pliku PDF (3)" in r.text
    assert "/faktury/zestawienie/druk?" in r.text and "/faktury/zestawienie/csv?" in r.text
    assert "/static/brand/favicon.ico" in r.text  # bez ikonki przegladarka zglasza 404 w konsoli
    # druk i Excel dzialaja dla wszystkich
    assert "Klient 2" in client.get("/faktury/zestawienie/druk").text
    assert "Klient 2" in client.get("/faktury/zestawienie/csv").content.decode("utf-8-sig")
    # w limicie PDF powstaje normalnie
    monkeypatch.undo()
    monkeypatch.setattr(m, "STATEMENT_PDF_MAX", 500)
    assert client.get("/faktury/zestawienie/pdf").content[:4] == b"%PDF"
    assert m.STATEMENT_PDF_MAX <= 500  # ok. 0,3 MB na wiersz: 500 wierszy miesci sie w 512 MB serwera testowego
