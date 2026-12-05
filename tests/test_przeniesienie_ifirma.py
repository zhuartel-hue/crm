"""Przeniesienie danych z iFirma (5.12.2026): tylko w jedna strone, bez dubli przy powtorce, klucz nie zostaje."""
import datetime as dt
import hashlib
import hmac
import json

import httpx

from test_app import _new_invoice

KEY = "0A1B2C3D4E5F6071"
KSEF_NR = "5552144076-20260310-ABCDEF-01"


def _rows(start):
    """Odpowiedz listy faktur iFirma: jedna faktura w marcu 2026 (jest w KSeF), jedna w styczniu 2026 (sprzed KSeF)."""
    rows = []
    if start <= "2026-01-15" <= _end(start):
        rows.append({"FakturaId": 501, "PelnyNumer": "1/01/2026", "Rodzaj": "prz_faktura_kraj",
                     "DataWystawienia": "2026-01-15", "Brutto": 246.0, "Zaplacono": 100.0,
                     "TerminPlatnosci": "2026-01-29", "IdentyfikatorKontrahenta": "KOWAL",
                     "NIPKontrahenta": "958-123-13-25", "KontrahentNazwa": "Kowal Sp. z o.o.", "Waluta": "PLN",
                     "CzySzkic": False, "KsefNumer": "", "KsefStatus": ""})
        rows.append({"FakturaId": 502, "PelnyNumer": "2/01/2026", "Rodzaj": "prz_faktura_kraj", "CzySzkic": True,
                     "DataWystawienia": "2026-01-16", "Brutto": 10.0, "Zaplacono": 0})
    if start <= "2026-03-10" <= _end(start):
        rows.append({"FakturaId": 503, "PelnyNumer": "5/03/2026", "Rodzaj": "prz_faktura_kraj",
                     "DataWystawienia": "2026-03-10", "Brutto": 123.0, "Zaplacono": 123.0,
                     "TerminPlatnosci": "2026-03-24", "IdentyfikatorKontrahenta": "KOWAL",
                     "NIPKontrahenta": "9581231325", "KontrahentNazwa": "Kowal Sp. z o.o.", "CzySzkic": False,
                     "KsefNumer": KSEF_NR})
    return rows


_ENDS = {}


def _end(start):
    return _ENDS.get(start, start)


def _transport(calls):
    def handler(request: httpx.Request):
        calls.append(request)
        path = request.url.path
        if path.endswith("/faktury.json"):
            p = request.url.params
            _ENDS[p["dataOd"]] = p["dataDo"]
            return httpx.Response(200, json={"response": {"Kod": 0, "Informacja": "", "Wynik": _rows(p["dataOd"])}})
        if "/kontrahenci/id/" in path:
            return httpx.Response(200, json={"response": {"Kod": 0, "Wynik": {
                "Nazwa": "Kowal Sp. z o.o.", "Identyfikator": "KOWAL", "NIP": "9581231325", "Ulica": "Długa 5",
                "KodPocztowy": "89 600", "Miejscowosc": "Chojnice", "Kraj": "Polska", "Email": "biuro@kowal.pl",
                "Telefon": "600100200", "DrugiTelefon": "", "Www": "kowal.pl", "NumerKonta": "12 1020 3040",
                "EmailDlaFaktury": "faktury@kowal.pl", "OsobaFizyczna": False, "JestOdbiorca": True,
                "JestDostawca": False, "Uwagi": "VIP"}}})
        if path.endswith("/fakturakraj/501.json"):
            return httpx.Response(200, json={"response": {"Kod": 0, "Wynik": {"LiczOd": "BRT", "Pozycje": [
                {"NazwaPelna": "Montaż", "Ilosc": 2, "CenaJednostkowa": 123.0, "Jednostka": "szt.",
                 "StawkaVat": 0.23, "TypStawkiVat": "PRC"}]}}})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def _client(calls):
    from app import ifirma
    return ifirma.Client("jan@kowal.pl", KEY, http=httpx.Client(transport=_transport(calls)))


def test_auth_header_hashes_url_without_parameters():
    from app import ifirma
    c = ifirma.Client(" jan@kowal.pl ", KEY.lower())
    url = "https://www.ifirma.pl/iapi/faktury.json"
    expected = hmac.new(bytes.fromhex(KEY), (url + "jan@kowal.pl" + "faktura").encode(), hashlib.sha1).hexdigest()
    assert c.auth(url + "?dataOd=2026-01-01") == f"IAPIS user=jan@kowal.pl, hmac-sha1={expected}"


def test_key_must_be_hex():
    import pytest

    from app import ifirma
    for bad in ("", "xyz", "ABC", "12 34 zz"):
        with pytest.raises(ValueError):
            ifirma.check_key(bad)
    assert ifirma.check_key(" 0a1b 2c3d4e5f6071 ") == "0a1b2c3d4e5f6071"


def _ksef_on(db, company):
    from app import secretbox
    company.ksef_env, company.ksef_auth, company.ksef_token_enc = "test", "token", secretbox.seal("tok")
    db.commit()


def test_full_move_from_ifirma_with_ksef_items_and_no_duplicates(client, monkeypatch):
    from app import ifirma, migracje
    from app.db import SessionLocal
    from app.ksef import service
    from app.models import Company, Contractor, DataMigration, Invoice

    # Faktura z KSeF: prawdziwy XML FA(3) z faktury wystawionej w firmie 1, jako sprzedaz firmy 2.
    inv_id = _new_invoice(client, "vat", buyer_name="Kowal Sp. z o.o.", buyer_nip="9581231325",
                          buyer_address="Długa 5\n89-600 Chojnice", item_name=["Kabel"], item_price=["123,00"])
    with SessionLocal() as db:
        xml = service.preview_xml(db.get(Invoice, inv_id))

    class FakeKsef:
        def __init__(self, env, nip, cred):
            pass

        def query_issued(self, date_from, date_to=None, page_offset=0, page_size=100):
            hit = date_from <= "2026-03-10" <= (date_to or "9")
            return {"hasMore": False, "isTruncated": False,
                    "invoices": [{"ksefNumber": KSEF_NR, "permanentStorageDate": "2026-03-10T10:00:00Z"}] if hit else []}

        def download(self, num):
            return xml

    monkeypatch.setattr(service, "client_factory", FakeKsef)
    calls = []
    with SessionLocal() as db:
        c2 = db.get(Company, 2)
        _ksef_on(db, c2)
        m = migracje.start_ifirma(db, c2, "jan@kowal.pl", KEY, dt.date(2026, 1, 1), "test", check=False)
        assert m.secret and KEY not in m.secret  # zaszyfrowany
        migracje.run_one(db, m, client=_client(calls))
        assert m.status == "done", m.error
        assert m.secret == ""  # klucz nie zostaje po zakonczeniu
        res = json.loads(m.result)
        assert res["ksef"]["added"] == 1
        assert res["ifirma"] == {"added": 1, "updated": 1, "drafts": 1, "no_items": 0, "contractors": 1}

        invs = {i.number: i for i in db.query(Invoice).filter_by(company_id=2)}
        old = invs["1/01/2026"]  # sprzed KSeF: naglowek z iFirma + pozycje z GET faktury
        assert old.status == "issued" and old.ksef_status == "external" and old.source_ref == "ifirma:501"
        assert old.total_gross == 246 and old.paid == 100 and old.due_date == dt.date(2026, 1, 29)
        assert [(i.name, i.quantity, i.gross, i.vat_rate) for i in old.items] == [("Montaż", 2, 246, "23")]
        assert old.total_net == 200 and old.total_vat == 46
        ks = [i for i in invs.values() if i.ksef_number == KSEF_NR]
        assert len(ks) == 1  # faktura z KSeF uzupelniona o platnosc z iFirma, nie zdublowana
        assert ks[0].paid == ks[0].total_gross == 123 and ks[0].due_date == dt.date(2026, 3, 24)
        assert [i.name for i in ks[0].items] == ["Kabel"]
        assert "2/01/2026" not in invs  # szkic pominiety

        kow = db.query(Contractor).filter_by(company_id=2, nip="9581231325").all()
        assert len(kow) == 1
        k = kow[0]
        assert (k.street, k.postal_code, k.city, k.email, k.invoice_email, k.notes) == \
            ("Długa 5", "89-600", "Chojnice", "biuro@kowal.pl", "faktury@kowal.pl", "VIP")
        assert old.contractor_id == k.id and ks[0].contractor_id == k.id
        assert db.query(Invoice).filter_by(company_id=1).count() == 1  # firma 1 bez zmian

        # Tylko odczyt: do iFirma szly wylacznie zapytania GET.
        assert calls and {r.method for r in calls} == {"GET"}

        # Powtorka: nic sie nie dubluje.
        m2 = migracje.start_ifirma(db, c2, "jan@kowal.pl", KEY, dt.date(2026, 1, 1), "test", check=False)
        migracje.run_one(db, m2, client=_client([]))
        assert m2.status == "done"
        assert db.query(Invoice).filter_by(company_id=2).count() == 2
        assert db.query(Contractor).filter_by(company_id=2, nip="9581231325").count() == 1
        assert db.query(DataMigration).filter_by(company_id=2).count() == 2


def test_page_start_errors_and_progress(client, monkeypatch):
    from app import ifirma, migracje
    from app.db import SessionLocal
    from app.models import DataMigration

    real = _client([])  # przed podmiana ifirma.Client
    page = client.get("/ustawienia/import/ifirma").text
    assert "Przenieś dane z iFirma" in page and "W iFirma nic się nie zmienia" in page
    assert "info@sygnavo.com" in page and 'href="/ustawienia/import"' in page

    r = client.post("/ustawienia/import/ifirma", data={"login": "jan", "key": "zly klucz", "date_from": "2025-01-01"})
    assert "ciąg cyfr i liter A–F" in r.text and 'value="jan"' in r.text

    class Bad:
        def __init__(self, login, key, **kw):
            pass

        def invoices(self, *a):
            raise ifirma.IfirmaError("iFirma nie przyjęła loginu albo klucza „faktura”. Sprawdź oba i spróbuj ponownie.")

    monkeypatch.setattr(ifirma, "Client", Bad)
    r = client.post("/ustawienia/import/ifirma", data={"login": "jan", "key": KEY, "date_from": "2025-01-01"})
    assert "nie przyjęła loginu" in r.text
    with SessionLocal() as db:
        assert db.query(DataMigration).count() == 0

    class Ok(Bad):
        def invoices(self, *a):
            return []

    monkeypatch.setattr(ifirma, "Client", Ok)
    r = client.post("/ustawienia/import/ifirma", data={"login": "jan", "key": KEY, "date_from": "2025-01-01"})
    assert "Przenoszę dane" in r.text and "disabled" in r.text
    r = client.post("/ustawienia/import/ifirma", data={"login": "jan", "key": KEY, "date_from": "2025-01-01"})
    assert "już trwa" in r.text
    assert "w trakcie" in client.get("/ustawienia/import").text

    # Druga firma nie widzi przeniesienia pierwszej.
    client.post("/firma/2")
    assert "Przenoszę dane" not in client.get("/ustawienia/import/ifirma").text
    client.post("/firma/1")

    monkeypatch.setattr(ifirma, "Client", lambda login, key, **kw: real)
    with SessionLocal() as db:
        migracje.run_pending(db)
    page = client.get("/ustawienia/import/ifirma").text
    assert "Gotowe" in page and "Kontrahenci: <b>1</b>" in page
    assert "przeniesione" in client.get("/ustawienia/import").text
