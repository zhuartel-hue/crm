"""Faktury cykliczne w umowie: nowy wyglad sekcji (kroki 1-4, zdanie w naglowku) bez zmiany danych.

Wlasciciel (01.12.2026): sekcja ma byc ladniej i czytelniej ulozona, ale to tylko grafika i uklad.
Faktury cykliczne dzialaja na produkcji w trybie pelnym (wystawienie + KSeF + mail), wiec test pilnuje, zeby:
- otwarcie zapisanej umowy i klikniecie Zapisz bez zmian niczego nie zmienialo w umowie ani w szablonie maila,
  w kazdym z trzech trybow, na komputerze i na iPhonie (ciemny motyw),
- pola maila (adres, temat, tresc) byly widoczne tylko przy "wystawia i wysyla mailem", a szablon zawsze,
- pole "Wyslij fakture na e-mail" mialo cala szerokosc karty (wczesniej ucinalo dlugi adres),
- nazwy pol wysylanych do serwera zostaly te same.
"""
import json
import subprocess

import pytest
from sqlalchemy import create_engine, text

from test_list_width import ROOT, _node_playwright, live_app  # noqa: F401 (wspolny serwer testowy)

# konto do przelewu i skrzynka pokazuja sie dopiero, gdy firma ma ich wiecej / jakas (sprawdza test w przegladarce)
FIELDS = ["invoicing", "interval_months", "day_of_month", "next_date", "due_days", "payment_method", "mode",
          "template_id", "email_to", "mail_subject", "mail_body", "tpl_save",
          "tpl_name"]


def test_form_keeps_every_field_name(client):
    page = client.get("/umowy/nowa").text
    for name in FIELDS:
        assert f'name="{name}"' in page, name
    assert page.count('name="mode"') == 3
    for k in ("1", "2", "3", "4"):
        assert f'<span class="rec-no">{k}</span>' in page
    sec = page.split('id="rec-card"', 1)[1].split('<h2 style="margin:0">Pozycje</h2>', 1)[0]
    style, html = sec.split("</style>", 1)
    # nowe rozmiary liter rosna z ustawieniem "Wielkosc liter" (var(--fs,1)); w sekcji nie ma stalych px
    assert "font-size:" in style and "px*var(--fs,1)" in style
    assert "font-size:12px" not in html and "font-size:13px" not in html


def _snapshot(dburl: str) -> dict:
    eng = create_engine(dburl)
    with eng.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(text("SELECT * FROM recurring_invoices ORDER BY id"))]
        tpls = [dict(r._mapping) for r in conn.execute(text("SELECT id, name, subject, body, account_id, is_default "
                                                            "FROM email_templates ORDER BY id"))]
    eng.dispose()
    for r in rows:
        r.pop("created_at", None)
    return {"umowy": rows, "szablony": tpls}


def _seed(dburl: str):
    eng = create_engine(dburl)
    with eng.begin() as conn:
        cid = conn.execute(text("SELECT id FROM companies ORDER BY id LIMIT 1")).scalar()
        for email, name in (("info@firma-testowa.pl", "Firma Testowa"), ("biuro@marka-dwa.pl", "Marka Dwa")):
            conn.execute(text("INSERT INTO mail_accounts (company_id, email, display_name, imap_host, imap_port, smtp_host,"
                              " smtp_port, smtp_security, username, password_enc, signature, active, sync_state,"
                              " last_error) VALUES (:c, :e, :n, '', 993, '', 465, 'ssl', '', '', '', 1, '{}', '')"),
                         {"c": cid, "e": email, "n": name})
        for label, acc, d in (("PLN", "12 1020 1234 0000 1234 5678 9012", 1), ("Allegro", "98 1140 2004 0000 3502 1234 5678", 0)):
            conn.execute(text("INSERT INTO company_bank_accounts (company_id, label, bank_name, account, is_default, position)"
                              " VALUES (:c, :l, 'Bank', :a, :d, 0)"), {"c": cid, "l": label, "a": acc, "d": d})
        second = conn.execute(text("SELECT id FROM company_bank_accounts WHERE label='Allegro'")).scalar()
        mbox = conn.execute(text("SELECT id FROM mail_accounts WHERE email='biuro@marka-dwa.pl'")).scalar()
    eng.dispose()
    return second, mbox


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_open_and_save_changes_nothing_in_all_modes(live_app, tmp_path):
    base, c = live_app
    dburl = f"sqlite:///{tmp_path / 'w.db'}"
    c.get("/umowy/nowa")  # szablony domyslne firmy
    second_bank, mbox = _seed(dburl)
    common = {"contractor_id": "", "buyer_nip": "", "recipient_name": "Przedsiębiorstwo Testowe Sp. z o.o.",
              "recipient_address": "ul. Długa 15\n89-600 Chojnice", "interval_months": "1", "day_of_month": "20",
              "next_date": "2026-12-20", "start_date": "2026-01-01", "end_date": "", "due_days": "14",
              "payment_method": "transfer", "invoicing": "1", "prices_gross": "", "item_name": ["Abonament za {miesiac}"],
              "item_qty": ["1"], "item_unit": ["mc"], "item_price": ["145,63"], "item_rate": ["23"], "item_product": [""],
              "notes": "Okres {okres}"}
    ids = []
    for mode, extra in (("draft", {"interval_months": "3", "day_of_month": "0"}),
                        ("issue", {"bank_account_id": str(second_bank)}),
                        ("send", {"email_to": "barbara.jazdzewska-kowalska@przedsiebiorstwo-testowo.pl",
                                  "mail_account_id": str(mbox), "mail_subject": "Faktura {numer}",
                                  # przegladarka wysyla tekst z \r\n, wiec szablon zapisany z formularza ma \r\n
                                  "mail_body": "Dzień dobry,\r\nw załączniku faktura {numer}.", "tpl_save": "new",
                                  "tpl_name": "Umowy testowe"})):
        r = c.post("/umowy/nowa", data=dict(common, name=f"Umowa {mode}", mode=mode, **extra), follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(r.headers["location"].rsplit("/", 1)[1])

    def run():
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "recurring_form.js"), base, "test-haslo", ",".join(ids)],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=180)
        assert res.returncode == 0, res.stderr
        return json.loads(res.stdout)

    before = _snapshot(dburl)
    out = run()
    after = _snapshot(dburl)
    # Jedyna zmiana pierwszego zapisu (jak przed zmiana wygladu): umowa bez wybranego szablonu dostaje domyslny
    # szablon swojej skrzynki. Wszystko inne bez zmian.
    for b, a in zip(before["umowy"], after["umowy"]):
        diff = {k for k in b if b[k] != a[k]}
        assert diff <= {"template_id"}, (b["name"], {k: (b[k], a[k]) for k in diff})
        assert b["template_id"] is None or "template_id" not in diff
    assert before["szablony"] == after["szablony"]
    # drugi i kolejne zapisy: zero zmian
    run()
    assert _snapshot(dburl) == after

    pages = [x for x in out if "id" in x]
    assert all(x["url"].endswith("/umowy/" + x["id"]) for x in pages), pages
    assert not [x for x in out if x.get("errors")], out
    by = {(x["id"], x["view"]): x for x in pages}
    draft, issue, send = ids
    for view in ("komputer", "iphone"):
        assert by[(draft, view)]["summary"] == "Najbliższa faktura: 31.12.2026, potem co kwartał, ostatniego dnia miesiąca"
        assert by[(send, view)]["summary"] == "Najbliższa faktura: 20.12.2026, potem co miesiąc, 20. dnia"
        assert not by[(draft, view)]["sendVisible"] and not by[(issue, view)]["sendVisible"]
        assert by[(send, view)]["sendVisible"] and all(by[(i, view)]["tplVisible"] for i in ids)
        assert by[(send, view)]["mailRatio"] > 0.9, by[(send, view)]  # adres e-mail na cala szerokosc
        assert all(by[(i, view)]["overflow"] <= 0 for i in ids), view
        # podglad faktury pokazuje sam tryb, bez opisu pod nim
        assert by[(send, view)]["rule"] == "co miesiąc · Wystawia i wysyła mailem"
