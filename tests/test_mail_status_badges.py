"""Znaczniki statusu wyslanego maila maja jeden rozmiar (wlasciciel 3.12.2026: "przycisk ikona wyslany ma inny
rozmiar niz doreczony, trzeba to unormalizowac").

Wszystkie statusy doreczenia (Wyslany, Doreczony, Odrzucony, Opozniony) maja te sama szerokosc i wysokosc, ikona
i tekst zaczynaja sie w tym samym miejscu, na kazdym ekranie z lista maili: Poczta -> Wyslane, karta kontrahenta,
Cala historia maili kontrahenta. Sprawdzane na komputerze, w ciemnym motywie, przy najwiekszych literach, przy
1100 px i na iPhonie. Znacznik nie ucina tekstu, nie wychodzi poza okno i nie spycha godziny.
Zrzuty do obejrzenia: MAIL_BADGE_SHOTS=<katalog> pytest tests/test_mail_status_badges.py
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from test_list_width import ROOT, _node_playwright, live_app  # noqa: F401

CSS = (ROOT / "app" / "static" / "app.css").read_text(encoding="utf-8")
DSN = ("sent", "delivered", "bounced", "delayed")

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
    a = MailAccount(company_id=co.id, email="info@ipkam.pl", display_name="ipkam", imap_host="imap.test", smtp_host="smtp.test")
    db.add(a); db.flush()
    now = now_local().replace(microsecond=0)
    # (minut temu, dsn_state, z faktura): wyslany (< 30 min), doreczony, odrzucony, opozniony, doreczony + otwarto
    for i, (mins, state, with_inv) in enumerate([(4, "", False), (9, "", False), (50, "", False), (70, "bounced", False),
                                                 (90, "delayed", False), (120, "", True), (200, "", False)]):
        db.add(MailMessage(account_id=a.id, direction="out", subject=f"Wiadomość testowa {i} w sprawie zamówienia",
               from_addr=a.email, to_addrs="biuro@hydraulik.pl", date=now - dt.timedelta(minutes=mins),
               body_text="Dzień dobry", seen=True, contractor_id=c.id, invoice_id=inv.id if with_inv else None,
               dsn_track=True, dsn_state=state, dsn_reason="550 5.1.1 user unknown" if state == "bounced" else ""))
    link = pay.ensure_link(db, invoice=inv)
    db.add(PayLinkVisit(company_id=co.id, link_id=link.id, at=now - dt.timedelta(minutes=30), device="telefon"))
    db.commit()
    print(c.id)
'''


def test_badge_css_one_size():
    """Kod: znacznik ma stala minimalna szerokosc i stala wysokosc liczona od wielkosci liter, tekst od lewej."""
    rule = re.search(r"\n\.mst\{([^}]*)\}", CSS).group(1)
    assert re.search(r"min-width:calc\(\d+(\.\d+)?px\*var\(--fs,1\)\)", rule), rule
    assert re.search(r"height:calc\(\d+(\.\d+)?px\*var\(--fs,1\)\)", rule), rule
    assert "justify-content:flex-start" in rule, rule
    assert re.search(r"\.badge\.stb\{[^}]*min-width:calc\(\d+px\*var\(--fs,1\)\)", CSS)
    rows = (ROOT / "app" / "templates" / "_invoice_rows.html").read_text(encoding="utf-8")
    assert rows.count('class="badge stb ') == 3


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_mail_status_badges_same_size(live_app, tmp_path):
    base, c = live_app
    r = c.post("/faktury/nowa", data={
        "kind": "vat", "issue_date": "2026-11-02", "sale_date": "2026-11-02", "issue_place": "X", "payment_method": "transfer",
        "due_date": "2026-11-20", "paid": "", "buyer_name": "PRZEDSIĘBIORSTWO HANDLOWO-USŁUGOWE \"HYDRAULIK\" SPÓŁKA JAWNA",
        "buyer_nip": "", "buyer_address": "ul. Prosta 1", "save_contractor": "1", "contractor_id": "", "car_id": "",
        "notes": "", "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["123,00"],
        "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": "issue"})
    assert r.status_code in (200, 303)
    # do listy faktur: zaplacona i szkic (trzy rozne statusy w kolumnie Status)
    for action, paid in (("issue", "123,00"), ("draft", "")):
        r = c.post("/faktury/nowa", data={
            "kind": "vat", "issue_date": "2026-11-03", "sale_date": "2026-11-03", "issue_place": "X",
            "payment_method": "transfer", "due_date": "2026-11-20", "paid": paid, "buyer_name": "Jan Kowalski",
            "buyer_nip": "", "buyer_address": "ul. Krzywa 2", "save_contractor": "", "contractor_id": "", "car_id": "",
            "notes": "", "item_name": ["Usługa"], "item_qty": ["1"], "item_unit": ["szt."], "item_price": ["123,00"],
            "item_rate": ["23"], "item_purchase": [""], "prices_gross": "1", "action": action})
        assert r.status_code in (200, 303)
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}")
    seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True,
                          timeout=120)
    assert seed.returncode == 0, seed.stderr
    cid = seed.stdout.strip().splitlines()[-1]
    args = ["node", str(ROOT / "tests" / "js" / "mail_status_badges.js"), base, "test-haslo", cid]
    if os.environ.get("MAIL_BADGE_SHOTS"):
        Path(os.environ["MAIL_BADGE_SHOTS"]).mkdir(parents=True, exist_ok=True)
        args.append(os.environ["MAIL_BADGE_SHOTS"])
    res = subprocess.run(args, cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert len(out) == 24   # 6 widokow x 4 ekrany
    for m in out:
        where = (m["view"], m["page"])
        assert not m["errors"], (where, m["errors"])
        assert m["sw"] <= m["vw"], where                                  # bez przewijania w bok
        if m["page"] == "faktury":
            # status faktury: szkic, zaplacona, do zaplaty - jeden rozmiar, rowno od lewej, tekst caly
            inv = m["inv"]
            assert {b["text"] for b in inv} == {"szkic", "zapłacona", "do zapłaty"}, (where, inv)
            for k in ("w", "h", "l"):
                vals = {b[k] for b in inv}
                assert max(vals) - min(vals) <= 1, (where, k, inv)
            assert not any(b["cut"] for b in inv), (where, inv)
            continue
        dsn = [b for b in m["badges"] if b["key"] in DSN]
        assert {b["key"] for b in dsn} == set(DSN), (where, dsn)            # wszystkie cztery statusy widoczne
        for b in m["badges"]:
            assert not b["cut"], (where, b)                                 # tekst caly
            if m["page"] != "maile":   # Cala historia to tabela przewijana w bok na telefonie (tak bylo wczesniej)
                assert b["r"] <= m["vw"], (where, b)
            if b["dateR"] is not None:
                assert b["r"] <= b["dateR"], (where, b)
        # jeden rozmiar: ta sama szerokosc i wysokosc, ikona i tekst w tym samym miejscu
        for k in ("w", "h", "iconL", "textL"):
            vals = {b[k] for b in dsn}
            assert max(vals) - min(vals) <= 0.6, (where, k, sorted(vals), dsn)
        # statusy doreczenia w jednej linii pionowej: rowno od lewej (kolumna w Poczcie) albo od prawej (karta, telefon)
        ls, rs = [b["l"] for b in dsn], [b["r"] for b in dsn]
        assert max(ls) - min(ls) <= 1 or max(rs) - min(rs) <= 1, (where, ls, rs)
        # znacznik "Otwarto ..." (strona platnosci) nie jest nizszy ani wezszy niz statusy doreczenia
        for b in m["badges"]:
            if b["key"] not in DSN:
                assert abs(b["h"] - dsn[0]["h"]) <= 0.6 and b["w"] >= dsn[0]["w"] - 0.6, (where, b, dsn[0])
        # kolory zostaja rozne: wyslany szary, doreczony zielony, odrzucony czerwony, opozniony pomaranczowy
        assert len({b["bg"] for b in dsn}) == 4, (where, dsn)
