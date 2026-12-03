"""Jeden system przyciskow (wlasciciel 2.12.2026 18:55: "trzeba ujednolicic wielkosci ... aby web byl bardziej przejrzysty,
i analogicznie wszedzie"). Na ekranie kosztu przyciski mialy 24, 25 i 29 px, rozne litery, a "PDF" byl golym linkiem.
Teraz kazdy .btn ma te sama wysokosc i litery (standard), a tylko w wierszach tabel i w linii tekstu (.btn.xs) kompakt."""
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests.test_list_width import ROOT, _node_playwright, live_app  # noqa: F401

PATHS = ["/", "/koszty", "/koszty/3", "/faktury", "/faktury/1", "/faktury/nowa", "/kontrahenci", "/kontrahenci/1",
         "/poczta", "/oferty", "/oferty/nowa", "/ustawienia", "/konto", "/bank", "/naleznosci", "/produkty", "/wz",
         "/zamowienia", "/umowy", "/zadania", "/raporty", "/kontakty", "/szablony", "/operator", "/polaczenia",
         "/kontrahenci/1#maile", "/kontrahenci/1#rozmowy"]


def _seed(c):
    c.post("/kontrahenci/nowy", data={"name": "Muzeum Historyczne", "nip": "5551739548", "city": "Chojnice", "is_company": "1"})
    for b in ("Muzeum Historyczne", "Jan Kowalski"):
        c.post("/faktury/nowa", data={
            "kind": "vat", "issue_date": "2026-11-02", "sale_date": "2026-11-02", "issue_place": "X", "payment_method": "transfer",
            "due_date": "2026-11-20", "paid": "", "buyer_name": b, "buyer_nip": "", "buyer_address": "ul. Prosta 1",
            "save_contractor": "", "contractor_id": "", "car_id": "", "notes": "", "item_name": ["Usługa"], "item_qty": ["1"],
            "item_unit": ["szt."], "item_price": ["123,00"], "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1",
            "action": "issue"})
    for n in ("FV 1/2026", "FV 2/2026"):
        c.post("/koszty/nowa", data={"invoice_number": n, "seller_name": "Dostawca", "issue_date": "2026-11-25",
                                     "gross": "123,00", "currency": "PLN"})


def _mailbox(db_path):
    """Skrzynka firmy: dopiero z nia karta kontrahenta ma rozwijany przycisk "Napisz e-mail" (<summary class="btn">)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.models import Contractor, MailAccount

    with Session(create_engine(f"sqlite:///{db_path}")) as db:
        db.add(MailAccount(company_id=db.get(Contractor, 1).company_id, email="info@example.com", display_name="Test"))
        db.commit()


def _ksef_cost(db_path):
    """Koszt z podgladem z KSeF (ramka z Drukuj i PDF), jak na zrzucie wlasciciela: dostaje id 3."""
    import datetime as dt
    from decimal import Decimal

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.ksef import service
    from app.models import Invoice, PurchaseInvoice

    with Session(create_engine(f"sqlite:///{db_path}")) as db:
        inv = db.query(Invoice).order_by(Invoice.id).first()
        db.add(PurchaseInvoice(company_id=inv.company_id, ksef_env="prod", ksef_number="5551859956-20261201-AAA110-01",
                               invoice_number="00094247/PL/N/PLN/2026/11", invoice_type="Vat", issue_date=dt.date(2026, 12, 1),
                               seller_nip="5551859956", seller_name="Dostawca", net=Decimal("100"), vat=Decimal("23"),
                               gross=Decimal("123"), xml=service.preview_xml(inv), status="new"))
        db.commit()


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
@pytest.mark.parametrize("mode,std,xs", [("1440", 30, 24), ("phone", 32, 28)])
def test_every_button_has_one_of_two_sizes(live_app, tmp_path, mode, std, xs):  # noqa: F811
    base, c = live_app
    _seed(c)
    _ksef_cost(tmp_path / "w.db")
    _mailbox(tmp_path / "w.db")
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "button_sizes.js"), base, "test-haslo", mode, *PATHS],
                         cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert not out["errors"], out["errors"]
    frame = out["pages"]["/koszty/3"]["frames"]
    assert sorted(b["t"] for f in frame.values() for b in f) == ["Drukuj", "PDF"], frame
    bad = []
    for path, pg in out["pages"].items():
        for where, btns in [("main", pg["main"]), *pg["frames"].items()]:
            for b in btns:
                want = xs if (b["inTd"] or b["xs"]) else std
                # telefon: glowny przycisk formularza celowo wiekszy (pod kciukiem), wyjatek opisany w app.css
                if mode == "phone" and b["h"] == 38:
                    continue
                if b["h"] != want or b["fs"] != "13px" or b["deco"] not in ("none", ""):
                    bad.append((path, where, b))
                # 3.12.2026 (wlasciciel: "dziwny ten przycisk, taki nie rowny"): "Napisz e-mail" mial napis przy gornej
                # krawedzi i trojkat, bo style="display:inline-block" zbijal inline-flex. Napis zawsze na srodku, bez trojkata.
                if b["disp"] not in ("inline-flex", "flex") or abs(b["gap"]) > 2 or b["marker"] not in ("", "none", '""'):
                    bad.append((path, where, "nierowny", b))
    assert not bad, bad[:20]
    summaries = {(path, b["t"]) for path, pg in out["pages"].items() for b in pg["main"] if b["tag"] == "SUMMARY"}
    assert {("/kontrahenci/1#maile", "Napisz e-mail"), ("/kontrahenci/1#rozmowy", "+ Zapisz rozmowę"),
            ("/polaczenia", "+ Zapisz rozmowę")} <= summaries, summaries


def test_cost_preview_print_and_pdf_are_buttons():
    """Podglad kosztu z KSeF: "Drukuj" i "PDF" to dwa takie same przyciski (PDF nie jest juz golym linkiem)."""
    t = (ROOT / "app" / "templates" / "purchase_preview.html").read_text()
    assert '<button type="button" class="btn" onclick="window.print()">Drukuj</button>' in t
    assert re.search(r'<a class="btn" href="/koszty/\{\{ pi\.id \}\}/podglad\.pdf"', t)


def test_no_per_button_size_overrides_in_screens():
    """Rozmiar przycisku tylko ze wspolnego app.css: zadnych padding/font-size/height w style= przy .btn na ekranach
    programu (wyjatek: publiczna strona platnosci dla klienta z duzym przyciskiem Zaplac)."""
    bad = []
    for f in sorted((ROOT / "app" / "templates").glob("*.html")):
        if f.name in ("pay_page.html",):
            continue
        for m in re.finditer(r'<(?:a|button|summary)[^>]*class="btn[^"]*"[^>]*style="([^"]*)"', f.read_text()):
            if re.search(r"padding|font-size|height|display:inline-block", m.group(1)):
                bad.append((f.name, m.group(0)[:120]))
    assert not bad, bad
