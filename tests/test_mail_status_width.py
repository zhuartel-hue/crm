"""Status maila po prawej nie rozpycha listy poczty poza okno (1024, 1100, 1280, 1440 px i telefon 390 px),
takze przy najwiekszych literach.

Wlasciciel 2.12 na produkcji: przy 1024 px lista byla o 36 px szersza niz okno, temat znikal, godzina ucieta.
Dane jak u wlasciciela: dwie skrzynki (etykieta skrzynki w wierszu), faktura i kontrahent w znacznikach, status
"Doreczony" + "Otwarto" (najszerszy) oraz dlugi temat.
"""
import json
import os
import subprocess
import sys

import pytest

from test_list_width import ROOT, _node_playwright, live_app  # noqa: F401

SEED = r'''
import datetime as dt, sys
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company, Contractor, Invoice, MailAccount, MailMessage, PayLinkVisit
from app.mail.dsn import now_local
from app.online_pay import service as pay
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    c = db.scalar(select(Contractor).where(Contractor.name.like("PRZEDSI%")))
    inv = db.scalar(select(Invoice).order_by(Invoice.id))
    accs = []
    for e in ("info@ipkam.pl", "info@margotsystem.com"):
        a = MailAccount(company_id=co.id, email=e, display_name=e, imap_host="imap.test", smtp_host="smtp.test")
        db.add(a); db.flush(); accs.append(a)
    now = now_local().replace(microsecond=0)
    for i in range(6):
        db.add(MailMessage(account_id=accs[i % 2].id, direction="out", subject=f"Faktura {inv.number} – zaległa płatność za usługi serwisowe {i}",
               from_addr=accs[i % 2].email, to_addrs="ksiegowosc.przedsiebiorstwo.hydraulik@example.com", date=now - dt.timedelta(hours=i + 1),
               body_text="Dzień dobry, w załączeniu faktura. Możesz zapłacić online.", seen=True, contractor_id=c.id,
               invoice_id=inv.id, dsn_track=True, dsn_state="bounced" if i == 3 else ""))
        # Odebrane: kontrahent przypisany i nieprzypisany (kolumna Kontrahent pusta).
        db.add(MailMessage(account_id=accs[i % 2].id, direction="in", subject=f"Pytanie o fakturę {i} i termin płatności",
               from_addr="ksiegowosc@hydraulik.pl", from_name="Księgowość Hydraulik", date=now - dt.timedelta(hours=i + 1),
               body_text="Dzień dobry", seen=i % 2 == 0, contractor_id=c.id if i != 2 else None))
    link = pay.ensure_link(db, invoice=inv)
    db.add(PayLinkVisit(company_id=co.id, link_id=link.id, at=now - dt.timedelta(minutes=10), device="telefon"))
    db.commit()
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_mail_list_with_status_fits_window(live_app, tmp_path):
    base, c = live_app
    r = c.post("/faktury/nowa", data={
        "kind": "vat", "issue_date": "2026-11-02", "sale_date": "2026-11-02", "issue_place": "X", "payment_method": "transfer",
        "due_date": "2026-11-20", "paid": "", "buyer_name": "PRZEDSIĘBIORSTWO HANDLOWO-USŁUGOWE \"HYDRAULIK\" SPÓŁKA JAWNA",
        "buyer_nip": "", "buyer_address": "ul. Prosta 1", "save_contractor": "1", "contractor_id": "", "car_id": "",
        "notes": "", "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["123,00"],
        "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": "issue"})
    assert r.status_code in (200, 303)
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}")
    seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True,
                          timeout=120)
    assert seed.returncode == 0, seed.stderr
    res = subprocess.run(["node", str(ROOT / "tests" / "js" / "mail_status_width.js"), base, "test-haslo",
                          "1024,1100,1280,1440,390"], cwd=ROOT / "tests" / "js", capture_output=True, text=True,
                         timeout=180)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert len(out) == 25   # 5 szerokosci x (wyslane: skrzynka, wszystkie, najwieksze litery; odebrane: skrzynka, wszystkie)
    for m in out:
        assert not m["errors"], m
        assert m["page"] <= m["vw"], m                     # strona bez przewijania w bok
        assert m["card"] <= m["vw"], m                     # lista miesci sie w oknie
        if "wyslane" in m["path"]:
            assert " st" in m["cls"], m                    # lista ze statusami
        assert m["rows"], m
        for row in m["rows"]:
            # Kolumna Kontrahent (3.12.2026): przy przypisanym mailu widoczna, w oknie, z pelna nazwa po najechaniu,
            # obok nadawcy/odbiorcy, nie na nim; przy nieprzypisanym pusta.
            if "Pytanie o fakturę 2 " in row["subj"]:
                assert not row["kt"] or (row["kt"]["text"] == "" and not row["kt"]["full"]), (m["w"], row)
                if m["w"] > 700:
                    # bez kontrahenta nadawca zajmuje tez miejsce kolumny: bez pustej dziury przed tematem
                    assert row["kt"] is None, (m["w"], row)
                    assert row["sub"]["l"] - row["who"]["r"] <= 12, (m["w"], m["path"], row)
            elif row["kt"] and row["kt"]["text"]:
                assert row["kt"]["full"].startswith("PRZEDSIĘBIORSTWO"), (m["w"], row)
                assert row["kt"]["w"] >= 60 and row["kt"]["r"] <= m["card"], (m["w"], m["path"], row)
                assert row["kt"]["l"] >= row["who"]["r"], (m["w"], m["path"], row)
            elif m["w"] > 700:
                assert False, ("brak kolumny Kontrahent", m["w"], m["path"], row)
            assert row["rowR"] <= m["card"] + 1, (m["w"], row)
            assert row["date"] and row["date"]["r"] <= m["card"], (m["w"], row)    # godzina cala
            assert row["sub"] and row["sub"]["w"] >= 60, (m["w"], row)            # temat widoczny
            # jedna skrzynka, mail z faktura i dlugim nabywca (jak info@ipkam.pl): temat czytelny
            if not m["font"] and "konto=0" not in m["path"]:
                need = {1024: 120, 1100: 120, 1280: 200, 1440: 200}.get(m["w"], 0)
                assert row["sub"]["w"] >= need, (m["w"], row)
            if row["st"]:
                assert row["st"]["r"] <= m["card"], (m["w"], row)
                assert row["st"]["w"] <= row["st"]["cw"] + 1, (m["w"], row)       # status nie uciety
